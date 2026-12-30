import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database import objects

# Importing the models creates their tables. Keep that away from database.db.
with patch.object(objects, "engine", create_engine("sqlite:///:memory:")):
    from database import models
with patch("database.migrations.run_migrations"):
    from services import restore_service

SERVICES = (
    "CardService",
    "SleeveService",
    "FieldService",
    "FaceService",
    "IconService",
    "CardIconService",
    "CoinService",
    "WallpaperService",
    "DeckBoxService",
    "MusicService",
)


class RestoreAllTests(unittest.TestCase):
    """Bulk restore gives every backup folder to the service that owns it."""

    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        objects.base.metadata.create_all(self.engine)
        self.session = sessionmaker(bind=self.engine, autoflush=False)()
        self.addCleanup(self.engine.dispose)
        self.addCleanup(self.session.close)
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)

        patches = [
            patch.object(restore_service, "session", self.session),
            patch.object(
                restore_service,
                "prepare_environment",
                side_effect=lambda _, bundle: str(self.root / "game" / bundle),
            ),
        ]
        self.services = {}
        for name in SERVICES:
            service = MagicMock(name=name)
            service.restore_asset.return_value = True
            self.services[name] = service
            patches.append(patch.object(restore_service, name, return_value=service))
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)

    def backup(self, name):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"backup")

    def test_every_asset_type_is_restored_with_its_selection(self):
        face = models.FaceModel(name="Face Gold", key=42)
        card_icon = models.CardIconModel(
            name="GUI_T_Icon1_Limit00", width=1, height=1, x=0, y=0
        )
        wallpaper = models.WallpaperModel(
            name="Wall",
            bundle_icon="wall0003",
            bundle_foreground="wall0001",
            bundle_background="wall0002",
        )
        self.session.add_all(
            [
                face,
                card_icon,
                wallpaper,
                models.IconModel(
                    name="Icon",
                    bundle_small="icon0003",
                    bundle_medium="icon0002",
                    bundle_big="icon0001",
                ),
                models.CoinModel(
                    name="Coin",
                    bundle_small="coin0003",
                    bundle_medium="coin0002",
                    bundle_big="coin0001",
                ),
            ]
        )
        self.session.commit()
        for name in (
            "cards/card0001.png",
            "sleeves/slee0001.png",
            "fields/fiel0001.png",
            "faces/face-gold.png",
            "icons/icon0001.png",
            "icons/gui_t_icon1_limit00.png",
            "coins/coin0001.png",
            "wallpapers/wall0001.png",
            "deck_boxes/deck0001.png",
            "music/614a4c0c.bundle",
            "cards/full_art/profile/art.bytes",
        ):
            self.backup(name)

        result = restore_service.restore_all(self.root)

        self.assertEqual(result.restored, 10)
        self.assertEqual(result.failed, [])
        self.assertEqual(result.unmatched, [])
        services = self.services
        self.assertEqual(services["CardService"].bundle, "card0001")
        # Not in LocalData, so it is restored in the streaming assets.
        self.assertTrue(services["CardService"].unity_file)
        self.assertEqual(services["SleeveService"].bundle, "slee0001")
        self.assertEqual(services["FieldService"].bundle, "fiel0001")
        self.assertEqual(services["FaceService"].name, "Face Gold")
        services["FaceService"].restore_asset.assert_called_once_with("face-gold")
        self.assertEqual(services["IconService"].bundle, "icon0001")
        self.assertEqual(services["CardIconService"].selected_icon.id, card_icon.id)
        services["CardIconService"].restore_asset.assert_called_once_with(
            "gui_t_icon1_limit00"
        )
        self.assertEqual(services["CoinService"].bundle, "coin0001")
        self.assertEqual(services["WallpaperService"].bundle.id, wallpaper.id)
        services["DeckBoxService"].restore_asset.assert_called_once_with("deck0001")
        self.assertEqual(services["MusicService"].bundle, "614a4c0c")

    def test_failures_and_unknown_files_do_not_stop_the_rest(self):
        self.backup("coins/gone0001.png")
        self.backup("sleeves/bad00001.png")
        self.backup("sleeves/good0001.png")
        self.backup("music/notes.txt")
        sleeves = self.services["SleeveService"]
        sleeves.restore_asset.side_effect = [OSError("locked"), True]

        result = restore_service.restore_all(self.root)

        self.assertEqual(result.restored, 1)
        self.assertEqual(result.failed, ["sleeves/bad00001.png"])
        self.assertEqual(result.unmatched, ["coins/gone0001.png"])
        self.services["CoinService"].restore_asset.assert_not_called()
        self.services["MusicService"].restore_asset.assert_not_called()

    def test_no_backups_folder_restores_nothing(self):
        result = restore_service.restore_all(self.root / "missing")
        self.assertEqual(result.restored, 0)


if __name__ == "__main__":
    unittest.main()
