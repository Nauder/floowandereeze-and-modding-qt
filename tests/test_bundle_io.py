"""Game files are replaced whole, and backups are never overwritten."""

import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from PIL import Image

from pages.config import Config
from pages.sleeve import Sleeve
from services import unity_service
from services.sleeve_service import SleeveService
from unity import bundle_io
from util.constants import APP_CONFIG


class WriteTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name, "bundle")
        self.path.write_bytes(b"original")

    def assert_only_file(self, content):
        self.assertEqual(self.path.read_bytes(), content)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_failed_packing_keeps_the_original(self):
        env = MagicMock()
        env.file.save.side_effect = RuntimeError("pack failed")
        with self.assertRaises(RuntimeError):
            bundle_io.save_bundle(env, self.path)
        self.assert_only_file(b"original")

    def test_locked_file_keeps_the_original(self):
        with (
            patch.object(bundle_io, "replace", side_effect=PermissionError),
            self.assertRaisesRegex(PermissionError, "Close Master Duel"),
        ):
            bundle_io.write_game_file(self.path, b"new")
        self.assert_only_file(b"original")

    def test_handles_of_discarded_environments_are_released(self):
        with patch.object(
            bundle_io, "replace", side_effect=[PermissionError, None]
        ) as replace:
            bundle_io.write_game_file(self.path, b"new")
        self.assertEqual(replace.call_count, 2)

    def test_loading_does_not_lock_the_file(self):
        with patch.object(bundle_io, "unity_load", side_effect=lambda file: file):
            file = bundle_io.load_bundle(self.path)
        self.assertTrue(file.closed)
        bundle_io.write_game_file(self.path, b"new")
        self.assert_only_file(b"new")

    def test_missing_bundle_is_reported(self):
        self.path.unlink()
        with self.assertRaisesRegex(FileNotFoundError, "in-game download"):
            bundle_io.load_bundle(self.path)


class BackupTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(folder.name)
        self.service = SleeveService()
        self.service.bundle = "0123abcd"
        self.backup = Path("backups/sleeves/0123abcd.png")

    def backup_from(self, *environments):
        with (
            patch.object(unity_service, "prepare_environment"),
            patch.object(
                unity_service,
                "unity_load",
                side_effect=[SimpleNamespace(objects=objs) for objs in environments],
            ),
        ):
            self.service.create_backup("0123abcd")

    @staticmethod
    def texture():
        return SimpleNamespace(
            type=SimpleNamespace(name="Texture2D"),
            read=lambda: SimpleNamespace(m_Name="1", image=Image.new("RGB", (4, 4))),
        )

    def test_streaming_asset_backups_are_kept_with_the_others(self):
        self.backup_from([], [self.texture()])
        self.assertTrue(self.backup.is_file())
        self.assertFalse(Path("images").exists())
        self.assertTrue(self.service.has_backup("0123abcd"))

    def test_missing_texture_is_an_error(self):
        with self.assertRaises(FileNotFoundError):
            self.backup_from([], [])
        self.assertFalse(self.service.has_backup("0123abcd"))

    def replace_sleeve(self):
        """Replace as after a restart, when the saved flag was lost."""
        page = MagicMock(service=self.service)
        page.selected = SimpleNamespace(bundle="0123abcd", has_backup=False)
        with (
            patch.object(self.service, "create_backup") as create,
            patch.object(self.service, "replace_bundle") as self.replaced,
            patch.object(APP_CONFIG, "create_backup", True),
            patch("pages.sleeve.session"),
            patch("pages.sleeve.fetch_bundle_thumb"),
            patch("pages.sleeve.show_toast"),
            patch("util.ui_util.show_toast"),
        ):
            create.side_effect = self.backup_error
            Sleeve._replace_sleeve(page)
        return create

    backup_error = None

    def test_existing_backup_is_never_overwritten(self):
        self.replace_sleeve().assert_called_once()
        self.backup.parent.mkdir(parents=True)
        self.backup.write_bytes(b"original")
        self.replace_sleeve().assert_not_called()
        self.replaced.assert_called_once()

    def test_failed_backup_stops_the_replacement(self):
        self.backup_error = OSError("disk full")
        self.replace_sleeve()
        self.replaced.assert_not_called()


class SettingTests(unittest.TestCase):
    def test_mipmap_count_reaches_the_setting_services_use(self):
        page = SimpleNamespace(mipBox=SimpleNamespace(value=lambda: 3))
        with (
            patch("pages.config.APP_CONFIG") as config,
            patch("pages.config.session") as session,
        ):
            Config._set_mip_count(page)
        self.assertEqual(config.mipmap_count, 3)
        session.commit.assert_called_once()


if __name__ == "__main__":
    unittest.main()
