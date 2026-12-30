from PySide6.QtGui import Qt
from typing_extensions import override

from database.models import FaceModel
from database.objects import session
from pages.models.asset_list_model import AssetListModel
from services.face_service import FaceService
from unity.unity_utils import pil_to_icon


class FaceListModel(AssetListModel):

    def __init__(self, faces=None):
        super().__init__(faces or [], FaceModel)
        self.refresh()

    @override
    def refresh(self):
        self.assets = session.query(FaceModel).all()

        if self.assets:
            # Faces are found by texture name; keys go stale after game updates.
            images = FaceService().fetch_images(
                {face.name: face.key for face in self.assets}, (128, 181)
            )
            for face in self.assets:
                if face.name in images:
                    face.thumb = pil_to_icon(images[face.name])

    def data(self, index, role):
        if role == Qt.DisplayRole:
            return ""

        if role == Qt.DecorationRole:
            return self.assets[index.row()].thumb
