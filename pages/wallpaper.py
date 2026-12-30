from PySide6 import QtWidgets
from PySide6.QtCore import QSize
from PySide6.QtGui import QPixmap, QImage, QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import QFileDialog
from pyqttoast import ToastPreset

from pages.models.wallpaper_list_model import WallpaperListModel
from pages.ui.wallpaper import Ui_Wallpaper
from services.wallpaper_service import WallpaperService
from unity.unity_utils import fetch_bundle_thumb
from util.constants import IMAGE_FILTER, APP_CONFIG
from util.ui_util import report_errors, show_toast
from widgets.image_viewer import ImageViewer
from widgets.ux import configure_editor_chrome, hide_selection_helper, set_button_roles
from widgets.image_fit import InlineImageFitController


class Wallpaper(QtWidgets.QWidget, Ui_Wallpaper):
    def __init__(self):
        super(Wallpaper, self).__init__()
        self.setupUi(self)

        self.service = WallpaperService()
        self.model = WallpaperListModel()
        self.wallpaperView.setModel(self.model)
        self.selected = None
        self.image = None
        self.wallpaper_size = None
        self.preview = ImageViewer(
            QPixmap.fromImage(QImage(":ui/images/wallpaper_preview.png"))
        )
        self.main_content.addWidget(self.preview)
        self._configure_asset_layout()
        configure_editor_chrome(
            self,
            current_widget=self.preview,
            current_title="Selected Asset",
            file_edits=(self.wallpaperEdit,),
            list_views=(self.wallpaperView,),
            helper_after=self.bundle,
        )
        self.image_fit = InlineImageFitController(
            self,
            self.preview,
            lambda: (
                (self.wallpaper_size.width(), self.wallpaper_size.height())
                if self.wallpaper_size
                else (0, 0)
            ),
            lambda image_path: setattr(self.service, "image_path", image_path),
        )
        set_button_roles(self)

        # Enable drag and drop
        self.setAcceptDrops(True)

        self._connect_callbacks()

    def _configure_asset_layout(self):
        """Keep the selector readable when large artwork changes the preview hint."""
        self.wallpaperView.setFixedWidth(240)
        self.wallpaperView.setIconSize(QSize(208, 150))
        self.wallpaperView.setGridSize(QSize(224, 166))
        self.wallpaperView.setFlow(QtWidgets.QListView.Flow.TopToBottom)
        self.wallpaperView.setWrapping(False)
        self.preview.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Ignored,
            QtWidgets.QSizePolicy.Policy.Expanding,
        )
        self.main_content.setStretch(0, 0)
        self.main_content.setStretch(1, 1)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        """Accepts drag and drop of image files."""
        if event.mimeData().hasUrls():
            # Check if the dragged file is an image
            for url in event.mimeData().urls():
                if (
                    url.toLocalFile()
                    .lower()
                    .endswith((".png", ".jpg", ".jpeg", ".bmp", ".gif"))
                ):
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        """Handles the drop event of an image file."""
        for url in event.mimeData().urls():
            file_path = url.toLocalFile()
            if file_path.lower().endswith((".png", ".jpg", ".jpeg", ".bmp", ".gif")):
                self._set_image(file_path)
                break

    def _set_image(self, file_path: str) -> None:
        if not self.wallpaper_size:
            show_toast(
                self,
                "Wallpaper",
                "Select a wallpaper before choosing its replacement image",
                ToastPreset.WARNING_DARK,
            )
            return
        if not self.image_fit.set_source(file_path):
            return
        self.wallpaperEdit.setText(file_path)

    @report_errors("Wallpaper")
    def _restore(self):
        if self.service.restore_asset():
            self.model.refresh()
            show_toast(
                self,
                "Backup",
                "Wallpaper restored successfully",
                ToastPreset.SUCCESS_DARK,
            )
        else:
            show_toast(
                self, "Backup", "Wallpaper backup not found", ToastPreset.WARNING_DARK
            )

    def _connect_callbacks(self):
        self.wallpaperView.clicked.connect(self._on_wallpaper_clicked)
        self.selectButton.clicked.connect(self._select_image)
        self.replaceButton.clicked.connect(self._replace_wallpaper)
        self.copyButton.clicked.connect(self._copy)
        self.extractButton.clicked.connect(self._extract_texture)
        self.restoreButton.clicked.connect(self._restore)

    def _on_wallpaper_clicked(self, index):
        self.selected = self.model.assets[index.row()]
        self.image = fetch_bundle_thumb(self.selected.bundle_foreground, None)
        size = self.image.availableSizes()[0]
        self.wallpaper_size = size
        self.preview.setPixmap(
            self.image.pixmap(self.image.actualSize(QSize(600, 900)))
        )
        self.image_fit.refresh_target_size()
        self.service.bundle = self.selected
        self.bundle.setText(
            f"Editing {self.selected.name} "
            f"(F: {self.selected.bundle_foreground} B: {self.selected.bundle_background}) |"
            f" Size: {size.width()}x{size.height()}px"
        )

        self.replaceButton.setEnabled(True)
        self.extractButton.setEnabled(True)
        self.restoreButton.setEnabled(True)
        self.copyButton.setEnabled(True)
        hide_selection_helper(self)

    def _select_image(self):
        file, _ = QFileDialog.getOpenFileUrl(self, "Select Image", "", IMAGE_FILTER)

        if file and file.url() != "":
            local_file = file.toLocalFile()

            self._set_image(local_file)

    def _copy(self):
        self.service.copy_bundle()
        show_toast(
            self,
            "Wallpaper Copying",
            'Wallpaper copied to the "wallpapers" folder',
            ToastPreset.SUCCESS_DARK,
        )

    def _extract_texture(self):
        wallpapers = self.service.bundle

        for wallpaper in [
            self.selected.bundle_foreground,
            self.selected.bundle_background,
        ]:
            self.service.bundle = wallpaper
            self.service.extract_texture(self.service.bundle)

        self.service.bundle = wallpapers
        show_toast(
            self,
            "Wallpaper Extraction",
            'Wallpaper extracted to the "wallpapers" folder',
            ToastPreset.SUCCESS_DARK,
        )

    @report_errors("Wallpaper")
    def _replace_wallpaper(self):
        if APP_CONFIG.create_backup and not self.service.has_backup(
            self.selected.bundle_foreground
        ):
            wallpapers = self.service.bundle
            self.service.bundle = self.selected.bundle_foreground
            self.service.create_backup(self.service.bundle)
            self.model.set_backup_state(self.selected.id, True)
            self.service.bundle = wallpapers

        self.service.replace_bundle()
        self.model.refresh()

        show_toast(
            self,
            "Wallpaper",
            "Wallpaper replacement successful",
            ToastPreset.SUCCESS_DARK,
        )
