"""Music replacement: FSB5 banks, decoding, metadata, backups and the editor."""

import os
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from pandas import DataFrame
from requests.exceptions import HTTPError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database import objects

# Importing the models creates their tables. Keep that away from database.db.
with patch.object(objects, "engine", create_engine("sqlite:///:memory:")):
    from database import models
    from services import update_service
with patch("database.migrations.run_migrations"):
    from services import music_service
    from services.backup_service import BackupService, sync_backup_flags

from unity import fsb5
from util import audio_utils
from util.music_names import track_label


def write_wav(path, seconds=1.0, rate=44100, channels=1):
    """A quiet ramp, so resampled output is easy to recognise."""
    frames = int(seconds * rate)
    with wave.open(str(path), "wb") as output:
        output.setnchannels(channels)
        output.setsampwidth(2)
        output.setframerate(rate)
        samples = bytearray()
        for index in range(frames):
            value = (index % 200 - 100) * 50
            samples += value.to_bytes(2, "little", signed=True) * channels
        output.writeframes(bytes(samples))


class Fsb5Tests(unittest.TestCase):
    def test_round_trip_with_loop(self):
        pcm = bytes(range(256)) * 375  # 24000 stereo frames
        bank = fsb5.build_pcm16(pcm, 48000, 2, (100, 23999))
        self.assertEqual(bank[:4], b"FSB5")
        self.assertEqual(len(bank), 0x3C + 8 + 4 + 8 + len(pcm))
        self.assertTrue(bank.endswith(pcm))
        self.assertEqual(
            fsb5.read_header(bank),
            {
                "format": fsb5.FORMAT_PCM16,
                "sample_rate": 48000,
                "channels": 2,
                "samples": 24000,
                "loop": (100, 23999),
            },
        )

    def test_without_loop(self):
        bank = fsb5.build_pcm16(b"\0\0" * 441, 44100, 1)
        info = fsb5.read_header(bank)
        self.assertEqual((info["sample_rate"], info["channels"]), (44100, 1))
        self.assertIsNone(info["loop"])

    def test_reads_the_games_vorbis_header(self):
        # The header of BGM_SOLO_01 as shipped: loop chunk, then Vorbis data.
        header = bytes.fromhex(
            "46534235 01000000 01000000 64020000 00000000 20802700 0f000000"
            "01000000 00000000 e5651246 d4b48756 d2bb7064 fe9dd2e4 3d0390f6"
            "772e3a68 33000000 30face00 11000006 f41d0900 cf4d3300".replace(" ", "")
        ) + bytes(0x264)
        info = fsb5.read_header(header)
        self.assertEqual(info["format"], fsb5.FORMAT_VORBIS)
        self.assertEqual(info["samples"], 3391116)
        self.assertEqual(info["loop"], (597492, 3362255))

    def test_rejects_invalid_input(self):
        for kwargs in (
            {"pcm": b"\0" * 4, "sample_rate": 12345, "channels": 2},
            {"pcm": b"\0" * 4, "sample_rate": 48000, "channels": 3},
            {"pcm": b"\0" * 3, "sample_rate": 48000, "channels": 2},
            {"pcm": b"", "sample_rate": 48000, "channels": 2},
            {"pcm": b"\0" * 40, "sample_rate": 48000, "channels": 2, "loop": (5, 10)},
            {"pcm": b"\0" * 40, "sample_rate": 48000, "channels": 2, "loop": (5, 5)},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                fsb5.build_pcm16(**kwargs)
        with self.assertRaises(ValueError):
            fsb5.read_header(b"OggS" + bytes(40))


class AudioTests(unittest.TestCase):
    def test_decodes_to_48k_stereo(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder, "mono.wav")
            write_wav(source, seconds=1.0, rate=44100, channels=1)
            pcm = audio_utils.decode_audio(str(source))
            self.assertAlmostEqual(audio_utils.audio_duration(str(source)), 1.0, 2)
        frames = len(pcm) // audio_utils.FRAME_SIZE
        self.assertEqual(len(pcm) % audio_utils.FRAME_SIZE, 0)
        self.assertLess(abs(frames - 48000), 100)
        left = int.from_bytes(pcm[4000:4002], "little", signed=True)
        right = int.from_bytes(pcm[4002:4004], "little", signed=True)
        self.assertEqual(left, right)

    def test_rejects_non_audio(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder, "notes.mp3")
            source.write_text("not audio")
            with self.assertRaises(ValueError):
                audio_utils.decode_audio(str(source))

    def test_helpers(self):
        self.assertTrue(audio_utils.is_audio_file("Song.MP3"))
        self.assertFalse(audio_utils.is_audio_file("cover.png"))
        self.assertEqual(audio_utils.format_time(75.25), "1:15.2")
        self.assertEqual(audio_utils.format_time(None), "–")
        self.assertEqual(audio_utils.seconds_to_frames(1.5), 72000)


class LabelTests(unittest.TestCase):
    def test_labels(self):
        for args, expected in (
            (("BGM_DUEL_NORMAL_01", "duel_01", "normal"), "Duel 01 · Normal"),
            (("BGM_DUEL_KEYCARD_01", "duel_01", "keycard"), "Duel 01 · Key Card"),
            (("BGM_DUEL_EX_02_CLIMAX", "duel_ex_02", "climax"), "Duel EX 02 · Climax"),
            (("BGM_DUEL_DC01_NORMAL", "duel_dc01", "normal"), "Duel DC 01 · Normal"),
            (
                ("BGM_DUEL_RATE01_CLIMAX", "duel_rate01", "climax"),
                "Duel Rate 01 · Climax",
            ),
            (("BGM_DUEL_F03_PHASE_C", "duel_f03", "phase_c"), "Duel F03 · Phase C"),
            (("BGM_DUEL_EX_06_ALL", "duel_ex_06", "all"), "Duel EX 06"),
            (("BGM_SOLO_GATE078_01", "solo_gate078_01", None), "Solo Gate 078 01"),
            (("BGM_DICERALLY", "dicerally", None), "Dice Rally"),
            (("BGM_MENU_RETRO",), "Menu Retro"),
        ):
            with self.subTest(args=args):
                self.assertEqual(track_label(*args), expected)


class UpdateMusicTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        objects.base.metadata.create_all(self.engine)
        self.session = sessionmaker(bind=self.engine, autoflush=False)()
        patcher = patch.object(update_service, "session", self.session)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.engine.dispose)
        self.addCleanup(self.session.close)

    @staticmethod
    def remote(**changes):
        row = {
            "bundle": "614a4c0c",
            "name": "BGM_DUEL_EX_02_CLIMAX",
            "category": "duel",
            "stage": "climax",
            "track_set": "duel_ex_02",
            "codec": "vorbis",
            "sample_rate": 48000,
            "channels": 2,
            "samples": 5064000,
            "loop_start": 48000,
            "loop_end": 4799999,
            "duration": 105.5,
        }
        row.update(changes)
        frame = DataFrame([row])
        for column in ("loop_start", "loop_end", "sample_rate", "samples"):
            frame[column] = frame[column].astype("Int64")
        return frame

    def test_adds_tracks_in_seconds_and_keeps_local_state(self):
        self.session.add(
            models.MusicModel(
                bundle="614a4c0c", name="OLD", favorite=True, has_backup=True
            )
        )
        self.session.commit()
        with patch.object(
            update_service, "get_github_parquet_file", return_value=self.remote()
        ) as download:
            self.assertTrue(update_service.update_music())
        download.assert_called_once_with("data/music.parquet")
        self.session.commit()
        track = self.session.query(models.MusicModel).one()
        self.assertEqual(track.name, "BGM_DUEL_EX_02_CLIMAX")
        self.assertEqual(track.display_name, "Duel EX 02 · Climax")
        self.assertEqual((track.category, track.stage), ("duel", "climax"))
        self.assertEqual((track.loop_start, track.loop_end), (1.0, 100.0))
        self.assertEqual(track.duration, 105.5)
        self.assertTrue(track.favorite and track.has_backup)

    def test_tracks_without_loop_points(self):
        remote = self.remote(loop_start=None, loop_end=None, stage=None)
        with patch.object(
            update_service, "get_github_parquet_file", return_value=remote
        ):
            update_service.update_music()
        self.session.commit()
        track = self.session.query(models.MusicModel).one()
        self.assertIsNone(track.loop_start)
        self.assertIsNone(track.stage)

    def test_missing_file_is_not_an_error(self):
        error = HTTPError(response=SimpleNamespace(status_code=404))
        with patch.object(update_service, "get_github_parquet_file", side_effect=error):
            self.assertFalse(update_service.update_music())
        error = HTTPError(response=SimpleNamespace(status_code=500))
        with (
            patch.object(update_service, "get_github_parquet_file", side_effect=error),
            self.assertRaises(HTTPError),
        ):
            update_service.update_music()


class MusicServiceTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        cwd = os.getcwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, cwd)
        self.service = music_service.MusicService()
        self.service.bundle = "614a4c0c"
        self.game_file = self.root / "0000" / "61" / "614a4c0c"
        self.game_file.parent.mkdir(parents=True)
        self.game_file.write_bytes(b"original bundle")
        patcher = patch.object(
            music_service, "prepare_environment", return_value=str(self.game_file)
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def fake_env(self):
        clip = MagicMock()
        clip.m_AudioData = None
        clip.m_Resource.m_Source = "archive:/CAB-1/CAB-1.resource"
        clip.m_Resource.m_Offset = 128
        obj = MagicMock()
        obj.type.name = "AudioClip"
        obj.read.return_value = clip
        bundle = MagicMock()
        bundle.files = {"CAB-1": object(), "CAB-1.resource": SimpleNamespace(flags=4)}
        bundle.save.return_value = b"replaced bundle"
        return SimpleNamespace(objects=[MagicMock(), obj], file=bundle), clip, bundle

    def test_replace_writes_a_looping_pcm_bank(self):
        env, clip, bundle = self.fake_env()
        source = self.root / "song.wav"
        write_wav(source, seconds=2.0, rate=48000, channels=2)
        self.service.audio_path = str(source)
        self.service.loop_start, self.service.loop_end = 0.5, 1.5
        with patch.object(music_service, "unity_load", return_value=env):
            self.service.replace_bundle()
        resource = bundle.files["CAB-1.resource"]
        self.assertEqual(resource.flags, 4)
        info = fsb5.read_header(resource.bytes)
        self.assertEqual(info["format"], fsb5.FORMAT_PCM16)
        self.assertEqual((info["sample_rate"], info["channels"]), (48000, 2))
        self.assertEqual(info["loop"], (24000, 71999))
        self.assertEqual(clip.m_Resource.m_Offset, 0)
        self.assertEqual(clip.m_Resource.m_Size, len(resource.bytes))
        self.assertEqual(clip.m_CompressionFormat, music_service.CLIP_PCM)
        self.assertEqual(clip.m_Frequency, 48000)
        self.assertAlmostEqual(clip.m_Length, info["samples"] / 48000)
        clip.save.assert_called_once()
        self.assertEqual(self.game_file.read_bytes(), b"replaced bundle")

    def test_whole_track_loop_by_default(self):
        self.service.loop_start, self.service.loop_end = 0, None
        self.assertEqual(self.service.loop_frames(96000), (0, 95999))
        self.service.loop_end = 9.0  # past the end of the audio
        self.assertEqual(self.service.loop_frames(96000), (0, 95999))
        self.service.loop_start = 2.0
        with self.assertRaises(ValueError):
            self.service.loop_frames(96000)

    def test_failed_write_keeps_the_original(self):
        env, _, bundle = self.fake_env()
        bundle.save.side_effect = RuntimeError("pack failed")
        source = self.root / "song.wav"
        write_wav(source, seconds=1.0, rate=48000, channels=2)
        self.service.audio_path = str(source)
        with (
            patch.object(music_service, "unity_load", return_value=env),
            self.assertRaises(RuntimeError),
        ):
            self.service.replace_bundle()
        self.assertEqual(self.game_file.read_bytes(), b"original bundle")

    def test_backup_and_restore_the_original_bundle(self):
        self.assertFalse(self.service.restore_asset())
        self.service.ensure_backup()
        backup = Path("backups", "music", "614a4c0c.bundle")
        self.assertEqual(backup.read_bytes(), b"original bundle")
        self.game_file.write_bytes(b"modded")
        self.service.ensure_backup()  # keeps the first original
        self.assertEqual(backup.read_bytes(), b"original bundle")
        # Configuration's bulk restore passes backup filenames.
        self.assertTrue(self.service.restore_asset("614a4c0c.bundle"))
        self.assertEqual(self.game_file.read_bytes(), b"original bundle")

    def test_missing_game_file(self):
        self.game_file.unlink()
        with self.assertRaises(FileNotFoundError):
            self.service.current_info()


class BackupFlagTests(unittest.TestCase):
    def test_flags_follow_bundle_backups(self):
        engine = create_engine("sqlite:///:memory:")
        objects.base.metadata.create_all(engine)
        session = sessionmaker(bind=engine, autoflush=False)()
        self.addCleanup(engine.dispose)
        session.add_all(
            [
                models.MusicModel(bundle="aaaaaaaa", name="A", has_backup=False),
                models.MusicModel(bundle="bbbbbbbb", name="B", has_backup=True),
            ]
        )
        session.commit()
        with tempfile.TemporaryDirectory() as folder:
            service = BackupService(Path(folder, "backups"))
            path = service.root / "music" / "aaaaaaaa.bundle"
            path.parent.mkdir(parents=True)
            path.write_bytes(b"original")
            with patch.object(objects, "session", session):
                sync_backup_flags(service)
        flags = {t.bundle: t.has_backup for t in session.query(models.MusicModel)}
        self.assertEqual(flags, {"aaaaaaaa": True, "bbbbbbbb": False})
        session.close()


class AudioPlayerTests(unittest.TestCase):
    def test_switching_tracks_while_playing_does_not_hang(self):
        """Qt 6.7 deadlocked when a playing player's source was changed."""
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtCore import QCoreApplication, QElapsedTimer, QEvent
        from PySide6.QtWidgets import QApplication

        from widgets.audio_player import AudioPlayer

        app = QApplication.instance() or QApplication([])
        player = AudioPlayer()
        self.addCleanup(player.deleteLater)
        with tempfile.TemporaryDirectory() as folder:
            first, second = Path(folder, "a.wav"), Path(folder, "b.wav")
            write_wav(first, seconds=3.0, rate=48000, channels=2)
            write_wav(second, seconds=3.0, rate=48000, channels=2)
            player.set_source(str(first), (0.5, 2.5))
            player.toggle()
            timer = QElapsedTimer()
            timer.start()
            while timer.elapsed() < 300:
                app.processEvents()
            old = player.player
            # Any hang happens inside this call.
            player.set_source(str(second), (0.5, 2.5))
            self.assertIsNot(player.player, old)
            self.assertIsNone(player._loaded)
            player.toggle()
            QCoreApplication.processEvents()
            self.assertEqual(player._loaded, str(second))
            player.stop()
            # Discarded players close their files only once deleted; Windows
            # cannot remove the folder while they are still open.
            player.set_source(None)
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            QCoreApplication.processEvents()


class MusicPageTests(unittest.TestCase):
    def test_selection_source_and_loop_controls(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance() or QApplication([])
        with (
            patch("pages.models.music_list_model.MusicListModel.refresh"),
            patch(
                "pages.models.music_list_model.MusicListModel.get_names",
                return_value=[],
            ),
            patch("pages.music.QSettings") as settings,
        ):
            settings.return_value.value.return_value = None
            from pages.music import Music

            page = Music()
        self.assertFalse(page.replaceButton.isEnabled())
        self.assertEqual(
            [page.categoryBox.itemData(i) for i in range(page.categoryBox.count())],
            ["", "duel", "menu", "solo", "other"],
        )
        track = SimpleNamespace(
            bundle="614a4c0c",
            name="BGM_DUEL_EX_02_CLIMAX",
            display_name="Duel EX 02 · Climax",
            category="duel",
            stage="climax",
            favorite=False,
        )
        page.model.assets = [track]
        info = {"duration": 105.5, "loop": (1.0, 100.0), "replaced": False}
        with patch.object(page.service, "current_info", return_value=info):
            page._on_track_clicked(page.model.index(0, 0))
        self.assertEqual(page.service.bundle, "614a4c0c")
        self.assertIn("Duel · Climax · 1:45.5", page.trackInfo.text())
        self.assertFalse(page.replaceButton.isEnabled())
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder, "song.wav")
            write_wav(source, seconds=3.0)
            page._set_audio(str(source))
            self.assertTrue(page.replaceButton.isEnabled())
            self.assertEqual(page.service.loop_start, 0)
            self.assertIsNone(page.service.loop_end)
            page.loopEndBox.setValue(2.0)
            page.loopStartBox.setValue(1.9)  # clamped to keep a minimum loop
            self.assertEqual(page.service.loop_end, 2.0)
            self.assertLessEqual(page.service.loop_start, 1.5)
            page.wholeTrackButton.click()
            self.assertIsNone(page.service.loop_end)
            page.preview.set_source(None)
        page.close()
        app.processEvents()


if __name__ == "__main__":
    unittest.main()
