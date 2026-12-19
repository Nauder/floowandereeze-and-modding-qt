"""Replace, extract and restore background music tracks.

Each track is an AudioClip alone in its bundle, with its audio in an FSB5 bank
in the bundle's ``.resource`` file. Replacements are written as 16-bit PCM
banks with loop points, so the game repeats them like its own tracks.
Backups keep the original bundle file, which restores the original audio
exactly, including its compression and loop points.
"""

import shutil
from os import makedirs, replace
from pathlib import Path
from tempfile import NamedTemporaryFile, gettempdir

from typing_extensions import override
from UnityPy import load as unity_load
from UnityPy.export.AudioClipConverter import extract_audioclip_samples
from UnityPy.helpers.ResourceReader import get_resource_data
from UnityPy.streams import EndianBinaryReader

from services.unity_service import UnityService
from unity import fsb5
from unity.unity_utils import prepare_environment
from util.audio_utils import (
    CHANNELS,
    FRAME_SIZE,
    SAMPLE_RATE,
    decode_audio,
    seconds_to_frames,
)
from util.constants import APP_CONFIG
from util.image_utils import slugify

# Unity's AudioClip compression formats.
CLIP_PCM = 0
BACKUP_SUFFIX = ".bundle"


class MusicService(UnityService):
    """Edit the music track in the selected bundle."""

    def __init__(self):
        super().__init__("music")
        self.audio_path: str | None = None
        self.loop_start: float = 0.0
        self.loop_end: float | None = None

    @staticmethod
    def _clip(env):
        for obj in env.objects:
            if obj.type.name == "AudioClip":
                return obj.read()
        raise ValueError("No music track found in this bundle")

    def _load(self):
        path = prepare_environment(False, self.bundle)
        if not Path(path).is_file():
            raise FileNotFoundError(
                "This track is not in your game data. "
                "Complete the in-game download first."
            )
        # Load bytes so UnityPy cannot keep a Windows file handle open during replace.
        return path, unity_load(Path(path).read_bytes())

    def current_info(self) -> dict:
        """Describe the track in the game files: length, loop and if replaced."""
        _, env = self._load()
        clip = self._clip(env)
        resource = clip.m_Resource
        if clip.m_AudioData:
            header = bytes(clip.m_AudioData[:4096])
        else:
            header = bytes(
                get_resource_data(
                    resource.m_Source,
                    clip.object_reader.assets_file,
                    resource.m_Offset,
                    min(resource.m_Size, 4096),
                )
            )
        info = fsb5.read_header(header)
        rate = info["sample_rate"] or clip.m_Frequency
        loop = info["loop"]
        return {
            "duration": info["samples"] / rate,
            "loop": (loop[0] / rate, (loop[1] + 1) / rate) if loop else None,
            "replaced": info["format"] == fsb5.FORMAT_PCM16,
        }

    def export_wav(self, destination: Path) -> Path:
        """Decode the track in the game files into a WAV file."""
        _, env = self._load()
        samples = extract_audioclip_samples(self._clip(env))
        if not samples:
            raise ValueError("The track could not be decoded")
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(next(iter(samples.values())))
        return destination

    def preview_path(self) -> Path:
        """Decode the current track once per file version, for playback."""
        bundle_path = Path(prepare_environment(False, self.bundle))
        stamp = bundle_path.stat().st_mtime_ns if bundle_path.is_file() else 0
        destination = Path(
            gettempdir(), "floowandereeze-music", f"{self.bundle}-{stamp}.wav"
        )
        if not destination.is_file():
            self.export_wav(destination)
        return destination

    def extract_audio(self, name: str) -> Path:
        """Save the current track as a WAV under ``images/music``."""
        return self.export_wav(
            Path("images", self.subfolder, slugify(name or self.bundle) + ".wav")
        )

    @override
    def extract_texture(self, name: str, field=False, miss=False) -> None:
        """Bulk tools call this name; music has no texture."""
        del field, miss
        self.extract_audio(name)

    def backup_path(self, bundle: str | None = None) -> Path:
        """Backups hold the original bundle file itself."""
        return Path("backups", self.subfolder, (bundle or self.bundle) + BACKUP_SUFFIX)

    def has_backup_file(self) -> bool:
        """Whether the selected track's original is saved."""
        return self.backup_path().is_file()

    def ensure_backup(self) -> None:
        """Copy the original bundle once, before its first replacement."""
        backup = self.backup_path()
        if not backup.is_file():
            source, _ = self._load()
            makedirs(backup.parent, exist_ok=True)
            shutil.copyfile(source, backup)

    @override
    def restore_asset(self, backup_name=None) -> bool:
        """Put the original bundle back. Bulk restore passes backup filenames."""
        bundle = Path(backup_name or self.bundle).name.split(".")[0]
        backup = self.backup_path(bundle)
        if not backup.is_file():
            return False
        self._write(Path(prepare_environment(False, bundle)), backup.read_bytes())
        return True

    def loop_frames(self, frames: int) -> tuple:
        """Turn the chosen loop seconds into inclusive sample frames."""
        start = seconds_to_frames(self.loop_start or 0)
        end = frames - 1
        if self.loop_end is not None:
            end = min(end, seconds_to_frames(self.loop_end) - 1)
        if not 0 <= start < end:
            raise ValueError("The loop must start before it ends, inside the track")
        return start, end

    @override
    def replace_bundle(self) -> None:
        """Write the selected audio file, at 48 kHz stereo, into the bundle."""
        if not self.bundle or not self.audio_path:
            return
        pcm = decode_audio(self.audio_path)
        frames = len(pcm) // FRAME_SIZE
        bank = fsb5.build_pcm16(pcm, SAMPLE_RATE, CHANNELS, self.loop_frames(frames))

        path, env = self._load()
        clip = self._clip(env)
        resource_name = clip.m_Resource.m_Source.rsplit("/", 1)[-1]
        bundle = env.file
        if resource_name not in bundle.files:
            raise ValueError("The track's audio is not stored in its bundle")
        reader = EndianBinaryReader(bank)
        reader.flags = getattr(bundle.files[resource_name], "flags", 0)
        bundle.files[resource_name] = reader

        clip.m_Resource.m_Offset = 0
        clip.m_Resource.m_Size = len(bank)
        clip.m_CompressionFormat = CLIP_PCM
        clip.m_BitsPerSample = 16
        clip.m_Channels = CHANNELS
        clip.m_Frequency = SAMPLE_RATE
        clip.m_Length = frames / SAMPLE_RATE
        clip.save()
        self._write(Path(path), bundle.save(packer=APP_CONFIG.packer))

    @staticmethod
    def _write(path: Path, data: bytes) -> None:
        """Never leave a half-written bundle in the game files."""
        with NamedTemporaryFile(dir=path.parent, delete=False) as file:
            file.write(data)
            temporary = Path(file.name)
        try:
            replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
