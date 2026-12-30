"""Restore every asset backup, as the Config page's "restore all" does.

Each editor sets different state on its service before restoring (a bundle
name, a model row, a texture key), and backup files are named after different
fields. This module does the same per backup folder, so no asset type depends
on how service and list-model classes happen to sort.
"""

import logging
from dataclasses import dataclass, field
from pathlib import Path

from database import models
from database.objects import session
from services.card_icon_service import CardIconService
from services.card_service import CardService
from services.coin_service import CoinService
from services.deck_box_service import DeckBoxService
from services.face_service import FaceService
from services.field_service import FieldService
from services.icon_service import IconService
from services.music_service import MusicService
from services.sleeve_service import SleeveService
from services.wallpaper_service import WallpaperService
from unity.unity_utils import prepare_environment
from util.image_utils import slugify

logger = logging.getLogger(__name__)


@dataclass
class RestoreResult:
    """How many backups were restored, and which ones could not be."""

    restored: int = 0
    failed: list[str] = field(default_factory=list)
    unmatched: list[str] = field(default_factory=list)


def _by_slug(model, column, stem):
    """Find the row whose slugified column matches a backup file name."""
    return next(
        (
            row
            for row in session.query(model).all()
            if slugify(str(getattr(row, column))) == stem
        ),
        None,
    )


def _bundle_restorer(service_class):
    """Services whose restore only needs the bundle name."""
    service = service_class()

    def restore(stem):
        service.bundle = stem
        return service.restore_asset()

    return restore


def _card_restorer():
    service = CardService()

    def restore(stem):
        service.bundle = stem
        service.unity_file = not Path(prepare_environment(False, stem)).is_file()
        return service.restore_asset()

    return restore


def _face_restorer():
    service = FaceService()

    def restore(stem):
        face = _by_slug(models.FaceModel, "name", stem)
        if face is None:
            return None
        service.name = face.name
        return service.restore_asset(stem)

    return restore


def _icon_restorer():
    """Player and card icons share a folder; tell them apart by name."""
    icons, card_icons = IconService(), CardIconService()

    def restore(stem):
        icon = (
            session.query(models.IconModel)
            .filter(models.IconModel.bundle_big == stem)
            .first()
        )
        if icon is not None:
            icons.bundle = stem
            return icons.restore_asset()
        card_icon = _by_slug(models.CardIconModel, "name", stem)
        if card_icon is None:
            return None
        card_icons.selected_icon = card_icon
        return card_icons.restore_asset(stem)

    return restore


def _coin_restorer():
    service = CoinService()

    def restore(stem):
        if (
            session.query(models.CoinModel)
            .filter(models.CoinModel.bundle_big == stem)
            .first()
            is None
        ):
            return None
        service.bundle = stem
        return service.restore_asset()

    return restore


def _wallpaper_restorer():
    service = WallpaperService()

    def restore(stem):
        wallpaper = (
            session.query(models.WallpaperModel)
            .filter(models.WallpaperModel.bundle_foreground == stem)
            .first()
        )
        if wallpaper is None:
            return None
        service.bundle = wallpaper
        return service.restore_asset()

    return restore


def _deck_box_restorer():
    service = DeckBoxService()

    def restore(stem):
        service.bundle = stem
        return service.restore_asset(stem)

    return restore


# Backup folder -> (file suffix, factory for a function that restores one stem).
# A restore function returns True/False, or None when no asset matches the file.
RESTORERS = {
    "cards": (".png", _card_restorer),
    "sleeves": (".png", lambda: _bundle_restorer(SleeveService)),
    "fields": (".png", lambda: _bundle_restorer(FieldService)),
    "faces": (".png", _face_restorer),
    "icons": (".png", _icon_restorer),
    "coins": (".png", _coin_restorer),
    "wallpapers": (".png", _wallpaper_restorer),
    "deck_boxes": (".png", _deck_box_restorer),
    "music": (".bundle", lambda: _bundle_restorer(MusicService)),
}


def restore_all(root="backups") -> RestoreResult:
    """Restore every top-level backup file. Nested folders (full art) are skipped."""
    result = RestoreResult()
    for folder, (suffix, factory) in RESTORERS.items():
        directory = Path(root, folder)
        if not directory.is_dir():
            continue
        files = sorted(
            path
            for path in directory.iterdir()
            if path.is_file() and path.suffix.lower() == suffix
        )
        if not files:
            continue
        restore = factory()
        for path in files:
            name = f"{folder}/{path.name}"
            try:
                restored = restore(path.stem)
            except Exception:  # pylint: disable=broad-exception-caught
                logger.exception("Could not restore backup %s", name)
                result.failed.append(name)
                continue
            if restored is None:
                result.unmatched.append(name)
            elif restored:
                result.restored += 1
            else:
                result.failed.append(name)
    return result
