"""Decode audio files into the PCM format used for music replacements."""

import av

# Every music track in the game is 48 kHz stereo.
SAMPLE_RATE = 48000
CHANNELS = 2
FRAME_SIZE = 2 * CHANNELS
AUDIO_EXTENSIONS = (".mp3", ".ogg", ".wav", ".flac", ".m4a", ".aac", ".opus", ".wma")
AUDIO_FILTER = "Audio (" + " ".join(f"*{ext}" for ext in AUDIO_EXTENSIONS) + ")"


def is_audio_file(path: str) -> bool:
    """Accept the formats offered by the file dialog."""
    return path.lower().endswith(AUDIO_EXTENSIONS)


def decode_audio(path: str) -> bytes:
    """Decode any audio file FFmpeg reads into 48 kHz stereo 16-bit PCM.

    Raises:
        ValueError: When the file holds no audio.
    """
    try:
        container = av.open(path)
    except av.FFmpegError as error:
        raise ValueError(f"Could not open the audio file: {error}") from error
    with container:
        if not container.streams.audio:
            raise ValueError("The file has no audio track")
        stream = container.streams.audio[0]
        resampler = av.AudioResampler(format="s16", layout="stereo", rate=SAMPLE_RATE)
        chunks = []
        try:
            for frame in container.decode(stream):
                for resampled in resampler.resample(frame):
                    chunks.append(_frame_bytes(resampled))
        except av.FFmpegError as error:
            raise ValueError(f"Could not decode the audio file: {error}") from error
        for resampled in resampler.resample(None):
            chunks.append(_frame_bytes(resampled))
    pcm = b"".join(chunks)
    if not pcm:
        raise ValueError("The audio file is empty")
    return pcm


def _frame_bytes(frame) -> bytes:
    """Packed s16 frames keep all channels interleaved in their first plane."""
    return bytes(frame.planes[0])[: frame.samples * FRAME_SIZE]


def audio_duration(path: str) -> float:
    """Length in seconds, read from the container without decoding."""
    with av.open(path) as container:
        if not container.streams.audio:
            raise ValueError("The file has no audio track")
        if container.duration:
            return container.duration / av.time_base
        stream = container.streams.audio[0]
        if stream.duration and stream.time_base:
            return float(stream.duration * stream.time_base)
    return len(decode_audio(path)) / FRAME_SIZE / SAMPLE_RATE


def seconds_to_frames(seconds: float) -> int:
    """Convert a loop position in seconds to a sample frame."""
    return max(0, round(seconds * SAMPLE_RATE))


def format_time(seconds) -> str:
    """Show durations as m:ss.s."""
    if seconds is None:
        return "–"
    minutes, rest = divmod(max(0.0, float(seconds)), 60)
    return f"{int(minutes)}:{rest:04.1f}"
