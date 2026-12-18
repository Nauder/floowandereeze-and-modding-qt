"""Database-backed music results, favorites and category filter."""

from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon

from database.models import MusicModel
from pages.models.named_asset_list_model import NamedAssetListModel
from unity.unity_utils import prepare_environment


class MusicListModel(NamedAssetListModel):
    """Show the tracks present in the game data, by label."""

    def __init__(self):
        super().__init__([], MusicModel)
        self.show_favorites = False
        self.category = ""
        self.missing = 0
        self.item_size = QSize()
        self.refresh()

    def refresh(self):
        """Reload rows and notify the result view."""
        query = self.named_query(MusicModel)
        if self.category:
            query = query.filter(MusicModel.category == self.category)
        assets, missing = [], 0
        icon = QIcon(":/ui/images/music.png")
        for asset in query.all():
            # Tracks of other installations or undownloaded data cannot be edited.
            if not Path(prepare_environment(False, asset.bundle)).is_file():
                missing += 1
                continue
            asset.thumb = icon
            assets.append(asset)
        self.beginResetModel()
        self.assets = assets
        self.missing = missing
        self.endResetModel()

    def data(self, index, role):
        """Show the clip name with the label, as searches match labels."""
        if role == Qt.SizeHintRole and self.item_size.isValid():
            return self.item_size
        if role == Qt.ToolTipRole and index.isValid():
            asset = self.assets[index.row()]
            return f"{super().data(index, role)}\n{asset.name}"
        return super().data(index, role)
