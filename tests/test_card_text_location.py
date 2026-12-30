"""Card text bundles move after game updates; find them instead of failing."""

import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database import migrations, objects

test_engine = create_engine("sqlite:///:memory:")
objects.base.metadata.create_all(test_engine)
test_session = sessionmaker(bind=test_engine)()
with (
    patch.object(objects, "engine", test_engine),
    patch.object(objects, "session", test_session),
    patch.object(migrations, "run_migrations"),
):
    from database.models import CardMetadataModel
    from services import card_service
    from unity import unity_utils

CONTAINER = "assets/resourcesassetbundle/card/data/52e6/{}/{}"


def bundle_env(language, file_name):
    """A fake bundle holding one card text TextAsset."""
    asset_name = file_name.split(".")[0].upper()
    data = SimpleNamespace(m_Name=asset_name, m_Script="text")
    return SimpleNamespace(
        objects=[
            SimpleNamespace(
                type=SimpleNamespace(name="TextAsset"),
                peek_name=lambda: asset_name,
                read=lambda: data,
            )
        ],
        container={CONTAINER.format(language, file_name): None},
    )


class CardTextLocationTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.game = Path(folder.name, "LocalData", "56b55645")
        self.envs = {}
        # Payload -> fake env, so both path and byte loads resolve.
        self.bundle("0000aaaa", bundle_env("en-us", "card_desc.bytes"), age=0)
        self.bundle("0000bbbb", bundle_env("en-us", "card_name.bytes"), age=1)
        self.bundle("0000cccc", bundle_env("en-us", "card_indx.bytes"), age=2)
        self.bundle("0000dddd", bundle_env("ja-jp", "card_desc.bytes"), age=3)
        self.bundle("0000eeee", bundle_env("en-us", "card_desc.bytes"), age=4)

        self.session = sessionmaker(bind=test_engine, autoflush=False)()
        for table in reversed(objects.base.metadata.sorted_tables):
            self.session.execute(table.delete())
        self.session.add_all(
            [
                CardMetadataModel(name="card_desc.bytes", bundle="ffff0001"),
                CardMetadataModel(name="card_name.bytes", bundle="ffff0002"),
                CardMetadataModel(name="card_indx.bytes", bundle="0000cccc"),
                # A stale row can still hold a bundle a moved file now uses.
                CardMetadataModel(name="card_genre.bytes", bundle="0000bbbb"),
            ]
        )
        self.session.commit()
        self.addCleanup(self.session.close)

        config = SimpleNamespace(game_path=str(self.game))
        for target, name, value in (
            (card_service, "session", self.session),
            (card_service, "APP_CONFIG", config),
            (unity_utils, "APP_CONFIG", config),
            (card_service, "unity_load", self.load),
            (card_service, "load_bundle", self.load),
        ):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.loads = []

    def bundle(self, name, env, age):
        path = self.game / "0000" / name[:2] / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(name.encode().ljust(32 * 1024, b"\0"))
        stamp = 1_800_000_000 - age
        os.utime(path, (stamp, stamp))
        self.envs[name] = env

    def load(self, source):
        if isinstance(source, bytes):
            name = source[:8].decode()
        else:
            name = Path(source).name
        self.loads.append(name)
        return self.envs[name]

    def entry(self, name):
        return (
            self.session.query(CardMetadataModel)
            .filter(CardMetadataModel.name == name)
            .one()
        )

    def test_moved_files_are_found_newest_first_and_recorded(self):
        service = card_service.CardService()
        _, _, data = service._load_text_asset(self.entry("card_desc.bytes"))
        self.assertEqual(data.m_Name, "CARD_DESC")
        self.assertEqual(self.entry("card_desc.bytes").bundle, "0000aaaa")
        self.assertEqual(self.entry("card_name.bytes").bundle, "0000bbbb")
        self.assertEqual(self.entry("card_indx.bytes").bundle, "0000cccc")
        self.assertNotEqual(self.entry("card_genre.bytes").bundle, "0000bbbb")
        # The search stopped once the three files were found.
        self.assertNotIn("0000eeee", self.loads)

        # The other files now load directly, without another search.
        self.loads.clear()
        service._load_text_asset(self.entry("card_name.bytes"))
        self.assertEqual(self.loads, ["0000bbbb"])

    def test_missing_files_fail_after_a_single_search(self):
        for name in ("0000aaaa", "0000eeee"):
            path = self.game / "0000" / name[:2] / name
            path.unlink()
        service = card_service.CardService()
        with self.assertRaisesRegex(RuntimeError, "card_desc.bytes"):
            service._load_text_asset(self.entry("card_desc.bytes"))
        self.loads.clear()
        with self.assertRaises(RuntimeError):
            service._load_text_asset(self.entry("card_desc.bytes"))
        self.assertEqual(self.loads, [])


if __name__ == "__main__":
    unittest.main()
