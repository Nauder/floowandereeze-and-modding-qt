"""Regression checks for full-art gate edits, including shared-file isolation."""

import os
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from services.full_art_service import FullArtService
from util.card_art import decode_full_art_entries, set_full_art_entry


def pairs(*entries):
    return b"".join(struct.pack("<HH", *entry) for entry in entries)


class FullArtFormatTests(unittest.TestCase):
    def test_first_pair_is_never_mistaken_for_a_length_header(self):
        data = pairs((1, 0), (22811, 17069))
        self.assertEqual(decode_full_art_entries(data), [(1, 0), (22811, 17069)])

    def test_remove_preserves_order_base_ids_and_unrelated_duplicates(self):
        data = pairs((3105, 0), (22811, 17069), (3105, 0), (22811, 17069))
        self.assertEqual(set_full_art_entry(data, 22811), pairs((3105, 0), (3105, 0)))

    def test_restore_does_not_override_a_new_live_mapping(self):
        data = pairs((22811, 123))
        self.assertEqual(set_full_art_entry(data, 22811, (22811, 17069)), data)

    def test_malformed_data_and_invalid_ids_are_rejected(self):
        for data in (b"x", b"xxx", b"xxxxx"):
            with self.assertRaises(ValueError):
                decode_full_art_entries(data)
        for art_id in (0, -1, 65536):
            with self.assertRaises(ValueError):
                set_full_art_entry(b"", art_id)


class FullArtServiceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        previous = os.getcwd()
        os.chdir(self.temporary.name)
        self.addCleanup(os.chdir, previous)
        self.game_path = str(Path("game").resolve())
        self.path = Path(self.game_path) / "0000" / "22" / "22817d01"
        self.path.parent.mkdir(parents=True)
        self.original = pairs((22811, 17069), (3105, 0))
        self.path.write_bytes(self.original)
        self.service = FullArtService()

        def load(payload):
            asset = SimpleNamespace(
                m_Name="of_card_asset",
                m_Script=payload.decode("utf-8", "surrogateescape"),
                save=lambda: None,
            )
            return SimpleNamespace(
                objects=[
                    SimpleNamespace(
                        type=SimpleNamespace(name="TextAsset"), read=lambda: asset
                    )
                ],
                file=SimpleNamespace(
                    save=lambda **_: asset.m_Script.encode("utf-8", "surrogateescape")
                ),
            )

        # Keep the app database out of these tests; see test_recorded_bundle.
        recorded = patch.object(FullArtService, "recorded_bundle", return_value=None)
        self.recorded = recorded.start()
        self.addCleanup(recorded.stop)
        patcher = patch("services.full_art_service.unity_load", side_effect=load)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_disable_and_restore_after_restart_preserve_other_mods(self):
        self.assertEqual(self.service.status(self.game_path, 22811), (True, True))
        self.service.set_enabled(self.game_path, 22811, False, "LZ4")
        self.assertEqual(self.path.read_bytes(), pairs((3105, 0)))
        self.assertEqual(self.service.status(self.game_path, 22811), (False, True))
        self.path.write_bytes(pairs((3105, 0), (99, 42)))
        restarted = FullArtService()
        restarted.set_enabled(self.game_path, 22811, True, "LZ4")
        self.assertEqual(
            self.path.read_bytes(), pairs((3105, 0), (99, 42), (22811, 17069))
        )

    def test_normal_card_can_be_enabled_disabled_and_reenabled_after_restart(self):
        self.assertEqual(self.service.status(self.game_path, 50), (False, True))
        self.service.set_enabled(self.game_path, 50, True, "LZ4")
        self.assertEqual(self.path.read_bytes(), self.original + pairs((50, 50)))
        self.assertEqual(self.service.status(self.game_path, 50), (True, True))
        self.service.set_enabled(self.game_path, 50, True, "LZ4")
        self.assertEqual(self.path.read_bytes(), self.original + pairs((50, 50)))
        self.service.set_enabled(self.game_path, 50, False, "LZ4")
        self.assertEqual(self.path.read_bytes(), self.original)
        restarted = FullArtService()
        restarted.set_enabled(self.game_path, 50, True, "LZ4")
        self.assertEqual(self.path.read_bytes(), self.original + pairs((50, 50)))

    def test_invalid_texture_ids_cannot_be_enabled(self):
        for art_id in (0, -1, 65536):
            self.assertEqual(
                self.service.status(self.game_path, art_id), (False, False)
            )
            with self.assertRaises(ValueError):
                self.service.set_enabled(self.game_path, art_id, True, "LZ4")
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_reapply_after_update_and_restart_merges_enabled_and_disabled_choices(self):
        self.service.set_enabled(self.game_path, 50, True, "LZ4")
        self.service.set_enabled(self.game_path, 22811, False, "LZ4")
        self.path.write_bytes(self.original + pairs((99, 42)))
        restarted = FullArtService()
        with patch.object(
            restarted, "_write_bundle", wraps=restarted._write_bundle
        ) as write:
            self.assertEqual(restarted.reapply_all(self.game_path, "LZ4"), 2)
            write.assert_called_once()
        self.assertEqual(self.path.read_bytes(), pairs((3105, 0), (99, 42), (50, 50)))
        with patch.object(restarted, "_write_bundle") as write:
            self.assertEqual(restarted.reapply_all(self.game_path, "LZ4"), 2)
            write.assert_not_called()

    def test_latest_choice_wins_and_original_mapping_is_saved(self):
        self.service.set_enabled(self.game_path, 22811, False, "LZ4")
        self.service.set_enabled(self.game_path, 22811, True, "LZ4")
        self.path.write_bytes(pairs((3105, 0)))
        FullArtService().reapply_all(self.game_path, "LZ4")
        self.assertEqual(self.path.read_bytes(), pairs((3105, 0), (22811, 17069)))

    def test_reapply_preserves_new_live_mapping_and_supports_relocated_bundle(self):
        self.service.set_enabled(self.game_path, 22811, True, "LZ4")
        relocated = self.path.with_name("updated_bundle")
        self.path.unlink()
        relocated.write_bytes(pairs((22811, 123), (99, 42)))
        restarted = FullArtService()
        restarted.select_path(relocated, self.game_path)
        self.assertEqual(restarted.reapply_all(self.game_path, "LZ4"), 1)
        self.assertEqual(relocated.read_bytes(), pairs((22811, 123), (99, 42)))

    def test_settings_are_isolated_per_profile(self):
        self.service.set_enabled(self.game_path, 50, True, "LZ4")
        self.assertEqual(self.service.reapply_all("another-profile", "LZ4"), 0)

    def test_choices_survive_moving_the_game(self):
        old = Path("old", "LocalData", "56b55645")
        legacy = Path("local", "full_art", f"{FullArtService._path_key(old)}.json")
        legacy.parent.mkdir(parents=True)
        legacy.write_text('{"50": [50, 50]}', encoding="utf-8")
        # Another account of the new install keeps its own older file.
        other = Path("new", "LocalData", "0badf00d")
        other.mkdir(parents=True)
        other_file = legacy.with_name(f"{FullArtService._path_key(other)}.json")
        other_file.write_text("{}", encoding="utf-8")

        moved = str(Path("new", "LocalData", "56b55645").resolve())
        self.assertEqual(self.service.saved_settings(moved), {"50": [50, 50]})
        self.assertFalse(legacy.exists())
        self.assertTrue(other_file.exists())
        self.assertEqual(
            self.service._settings_path(moved).name, "account-56b55645.json"
        )
        self.assertEqual(self.service.saved_settings(str(other.resolve())), {})

    def test_backups_move_to_the_account_folder(self):
        self.service.set_enabled(self.game_path, 22811, False, "LZ4")
        backups = Path("backups", "cards", "full_art")
        self.assertEqual([p.name for p in backups.iterdir()], ["account-game"])
        # Backups from before this change are adopted too.
        (backups / "account-game").rename(backups / "0123456789abcdef")
        self.service.set_enabled(self.game_path, 22811, True, "LZ4")
        self.assertIn((22811, 17069), decode_full_art_entries(self.path.read_bytes()))

    def test_corrupt_saved_choices_leave_live_bundle_unchanged(self):
        path = self.service._settings_path(self.game_path)
        path.parent.mkdir(parents=True)
        for payload in ("[]", '{"50": [51, 50]}', '{"50": true}', "invalid"):
            path.write_text(payload, encoding="utf-8")
            with self.assertRaises(ValueError):
                self.service.reapply_all(self.game_path, "LZ4")
            self.assertEqual(self.path.read_bytes(), self.original)

    def test_failed_bulk_write_can_be_retried(self):
        self.service.set_enabled(self.game_path, 50, True, "LZ4")
        self.path.write_bytes(self.original)
        with patch(
            "services.full_art_service.os.replace", side_effect=OSError("locked")
        ):
            with self.assertRaises(OSError):
                self.service.reapply_all(self.game_path, "LZ4")
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
        FullArtService().reapply_all(self.game_path, "LZ4")
        self.assertEqual(self.path.read_bytes(), self.original + pairs((50, 50)))

    def test_atomic_replace_failure_leaves_live_bundle_unchanged(self):
        with patch(
            "services.full_art_service.os.replace", side_effect=OSError("locked")
        ):
            with self.assertRaises(OSError):
                self.service.set_enabled(self.game_path, 22811, False, "LZ4")
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_malformed_gate_is_never_written(self):
        self.path.write_bytes(b"invalid")
        with self.assertRaises(RuntimeError):
            self.service.set_enabled(self.game_path, 22811, False, "LZ4")
        self.assertEqual(self.path.read_bytes(), b"invalid")


if __name__ == "__main__":
    unittest.main()


class FullArtLocationTests(unittest.TestCase):
    """Game updates move the gate; it must be found again and remembered."""

    GATE = b"GATE"

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        previous = os.getcwd()
        os.chdir(self.temporary.name)
        self.addCleanup(os.chdir, previous)
        self.game_path = str(Path("game").resolve())
        self.local = Path(self.game_path) / "0000"

        def load(payload):
            if not payload.startswith(self.GATE):
                return SimpleNamespace(objects=[])
            asset = SimpleNamespace(
                m_Name="of_card_asset",
                m_Script=payload[len(self.GATE) :].decode("utf-8", "surrogateescape"),
                save=lambda: None,
            )
            return SimpleNamespace(
                objects=[
                    SimpleNamespace(
                        type=SimpleNamespace(name="TextAsset"), read=lambda: asset
                    )
                ]
            )

        # Keep the app database out of these tests; see test_recorded_bundle.
        recorded = patch.object(FullArtService, "recorded_bundle", return_value=None)
        self.recorded = recorded.start()
        self.addCleanup(recorded.stop)
        patcher = patch("services.full_art_service.unity_load", side_effect=load)
        self.load = patcher.start()
        self.addCleanup(patcher.stop)

    def bundle(self, name, payload, age=0):
        path = self.local / name[:2] / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
        stamp = 1_800_000_000 - age
        os.utime(path, (stamp, stamp))
        return path

    def test_relocated_gate_is_found_newest_first_and_remembered(self):
        for index in range(20):
            self.bundle(f"{index:02x}old0000", b"other", age=1000 + index)
        moved = self.bundle("77f84cce", self.GATE + pairs((1, 0)))
        self.bundle("aa000000", b"x" * (FullArtService.MAX_GATE_BUNDLE_SIZE + 1))
        self.assertEqual(FullArtService().locate(self.game_path), moved)
        # Newest first: the moved gate is checked before the older bundles.
        self.assertEqual(self.load.call_count, 1)

        self.load.reset_mock()
        self.assertEqual(FullArtService().locate(self.game_path), moved)
        self.assertEqual(self.load.call_count, 1)  # remembered, no search

    def test_recorded_bundle_is_used_without_searching(self):
        for index in range(20):
            self.bundle(f"{index:02x}new0000", b"other", age=index)
        gate = self.bundle("12345678", self.GATE + pairs((1, 0)), age=10**6)
        self.recorded.return_value = "12345678"
        self.assertEqual(FullArtService().locate(self.game_path), gate)
        self.assertEqual(self.load.call_count, 1)

    def test_stale_location_falls_back_to_search(self):
        first = self.bundle("11111111", self.GATE + pairs((1, 0)))
        service = FullArtService()
        self.assertEqual(service.locate(self.game_path), first)
        first.write_bytes(b"other")
        second = self.bundle("22222222", self.GATE + pairs((1, 0)))
        self.assertEqual(FullArtService().locate(self.game_path), second)
        self.assertEqual(service.locate(self.game_path), second)

    def test_quick_search_is_bounded_and_runs_once_per_session(self):
        for index in range(FullArtService.QUICK_SEARCH_LIMIT + 5):
            self.bundle(f"{index:08x}", b"other", age=index)
        gate = self.bundle("ffffffff", self.GATE + pairs((1, 0)), age=10**6)
        service = FullArtService()
        with self.assertRaises(RuntimeError):
            service.locate(self.game_path)
        self.load.reset_mock()
        with self.assertRaises(RuntimeError):
            service.locate(self.game_path)
        self.load.assert_not_called()
        # The explicit search covers everything and is then remembered.
        self.assertEqual(service.search(self.game_path), gate)
        self.assertEqual(service.locate(self.game_path), gate)
