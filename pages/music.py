"""Background music editor with previews and loop points."""

from PySide6 import QtCore, QtWidgets
from PySide6.QtCore import Qt, QSize, QSettings
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLayout,
    QListView,
    QMessageBox,
    QSizePolicy,
    QVBoxLayout,
)
from pyqttoast import ToastPreset

from database.objects import session
from pages.models.music_list_model import MusicListModel
from pages.models.named_asset_list_model import asset_name
from pages.ui.music import Ui_Music
from services.music_service import MusicService
from util.audio_utils import (
    AUDIO_FILTER,
    audio_duration,
    format_time,
    is_audio_file,
)
from util.constants import APP_CONFIG
from util.music_names import CATEGORY_LABELS, STAGE_LABELS
from util.ui_util import show_toast
from widgets.asset_search import add_asset_search
from widgets.audio_player import AudioPlayer
from widgets.grip_splitter import GripSplitter
from widgets.ux import configure_editor_chrome, set_button_roles

DROP_AUDIO_TEXT = "Select or drop an audio file"
TITLE_STYLE = "font-weight: 600; color: #ffffff;"
# The shortest loop the editor allows, in seconds.
MIN_LOOP = 0.5


class _Worker(QtCore.QThread):
    """Run a bundle write without freezing the window."""

    completed = QtCore.Signal(object)
    failed = QtCore.Signal(str)

    def __init__(self, callback, parent):
        super().__init__(parent)
        self.callback = callback

    def run(self):
        try:
            self.completed.emit(self.callback())
        except Exception as error:  # pylint: disable=broad-exception-caught
            self.failed.emit(str(error))


class Music(QtWidgets.QWidget, Ui_Music):
    """Replace music tracks with the shared editor layout."""

    RESULT_ITEM_SIZE = QSize(176, 100)
    RESULT_ICON_SIZE = QSize(40, 36)
    RESULTS_MIN_HEIGHT = 250

    def __init__(self):
        super().__init__()
        self.setupUi(self)
        self.service = MusicService()
        self.model = MusicListModel()
        # Labels are longer than the icons; give every tile the full cell.
        self.model.item_size = self.RESULT_ITEM_SIZE - QSize(8, 8)
        self.musicView.setModel(self.model)
        self.selected = None
        self._worker = None
        self._on_success = None
        self._duration = 0.0
        self._settings = QSettings("Floowandereeze", "FloowandereezeAndModding")

        self.current = AudioPlayer(self)
        self.current.setObjectName("current")
        self.preview = AudioPlayer(self)
        self.preview.setObjectName("preview")
        for player in (self.current, self.preview):
            player.error.connect(self._playback_error)

        configure_editor_chrome(self, list_views=(self.musicView,))
        self.assetEdit.setPlaceholderText(DROP_AUDIO_TEXT)
        self.assetEdit.setToolTip(DROP_AUDIO_TEXT)
        self.categoryBox.addItem("All music", "")
        for key in ("duel", "menu", "solo", "other"):
            self.categoryBox.addItem(CATEGORY_LABELS[key], key)
        set_button_roles(self)
        self._configure_split_layout()
        self._set_editor_context("Select a Track")
        self._configure_results_grid()
        self._update_results_hint()

        self.setAcceptDrops(True)
        self._connect_callbacks()

    def _configure_split_layout(self):
        self.verticalLayout.setSpacing(8)
        self.verticalLayout.setContentsMargins(12, 8, 12, 12)
        self.label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.label.setStyleSheet("font-size: 15px; font-weight: 600;")
        self.bundle.hide()

        for widget in (
            self.trackInfo,
            self.label_4,
            self.assetEdit,
            self.selectButton,
            self.loopLabel,
            self.replaceButton,
            self.restoreButton,
            self.favoriteBox,
            self.musicView,
        ):
            self.verticalLayout.removeWidget(widget)
        for layout in (self.loopLayout, self.secondaryLayout, self.favoritesLayout):
            self.verticalLayout.removeItem(layout)

        self.editorPanel = QtWidgets.QWidget(self)
        self.editorPanel.setObjectName("musicEditorPanel")
        self.editorPanel.setMinimumHeight(260)
        editor_layout = QHBoxLayout(self.editorPanel)
        editor_layout.setContentsMargins(0, 0, 0, 0)
        editor_layout.setSpacing(18)
        editor_layout.addLayout(self._build_players(), 3)
        editor_layout.addLayout(self._build_controls(), 2)

        self.resultsPanel = QtWidgets.QWidget(self)
        self.resultsPanel.setObjectName("musicResultsPanel")
        self.resultsPanel.setMinimumHeight(self.RESULTS_MIN_HEIGHT)
        results_layout = QVBoxLayout(self.resultsPanel)
        results_layout.setContentsMargins(0, 0, 0, 0)
        results_layout.setSpacing(6)
        results_header = self._build_results_header()
        results_layout.addLayout(results_header)
        add_asset_search(self, results_header, results_layout, "music")
        self.resultsHint = QLabel("", self)
        self.resultsHint.setObjectName("resultsHint")
        self.resultsHint.setStyleSheet("color: #d6d6d6; font-size: 11px;")
        self.resultsHint.setWordWrap(True)
        results_layout.addWidget(self.resultsHint)
        results_layout.addWidget(self.musicView, 1)

        self.musicSplitter = GripSplitter(Qt.Orientation.Vertical, self)
        self.musicSplitter.setObjectName("musicSplitter")
        self.musicSplitter.setChildrenCollapsible(False)
        self.musicSplitter.setOpaqueResize(True)
        self.musicSplitter.addWidget(self.editorPanel)
        self.musicSplitter.addWidget(self.resultsPanel)
        self.musicSplitter.setStretchFactor(0, 3)
        self.musicSplitter.setStretchFactor(1, 2)
        self.musicSplitter.splitterMoved.connect(self._persist_splitter_state)

        stored_state = self._settings.value("music/splitter_state")
        if stored_state:
            self.musicSplitter.restoreState(stored_state)
        else:
            self.musicSplitter.setSizes([460, 360])

        self.verticalLayout.addWidget(self.musicSplitter, 1)

    def _build_players(self):
        players = QVBoxLayout()
        players.setSpacing(6)
        players.addStretch(1)
        for title, player in (("Current", self.current), ("Preview", self.preview)):
            label = QLabel(title, self)
            label.setObjectName(f"{player.objectName()}HeaderLabel")
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setStyleSheet(TITLE_STYLE)
            players.addWidget(label)
            players.addWidget(player)
            if player is self.current:
                self.trackInfo.setAlignment(Qt.AlignmentFlag.AlignCenter)
                self.trackInfo.setStyleSheet("color: #d6d6d6;")
                players.addWidget(self.trackInfo)
                players.addSpacing(8)
        self.previewInfo = QLabel("", self)
        self.previewInfo.setObjectName("previewInfo")
        self.previewInfo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.previewInfo.setStyleSheet("color: #d6d6d6;")
        self.previewInfo.setWordWrap(True)
        players.addWidget(self.previewInfo)
        players.addStretch(1)
        return players

    def _build_controls(self):
        for label in (self.label_4, self.loopLabel):
            label.setStyleSheet(TITLE_STYLE)
        self.assetEdit.setMinimumWidth(210)
        self.assetEdit.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )

        controls = QVBoxLayout()
        controls.setSpacing(8)
        controls.addStretch(1)
        controls.addWidget(self.label_4)
        controls.addWidget(self.assetEdit)
        controls.addWidget(self.selectButton)
        controls.addWidget(self.loopLabel)
        self.loopLayout.setSpacing(6)
        controls.addLayout(self.loopLayout)
        controls.addSpacing(6)
        controls.addWidget(self.replaceButton, alignment=Qt.AlignmentFlag.AlignHCenter)
        controls.addWidget(self.restoreButton)
        self.secondaryLayout.setSpacing(6)
        controls.addLayout(self.secondaryLayout)
        controls.addWidget(self.favoriteBox)
        controls.addStretch(1)
        return controls

    def _build_results_header(self):
        self.resultsLabel = QLabel("Results", self)
        self.resultsLabel.setObjectName("resultsLabel")
        self.resultsLabel.setStyleSheet(TITLE_STYLE)
        self.favoritesLayout.insertWidget(0, self.resultsLabel)
        self.favoritesLayout.setSpacing(8)
        self.favoritesLayout.setContentsMargins(0, 0, 0, 0)
        self.favoritesLayout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        return self.favoritesLayout

    def _configure_results_grid(self):
        self.musicView.setFlow(QListView.Flow.TopToBottom)
        self.musicView.setWrapping(True)
        self.musicView.setResizeMode(QListView.ResizeMode.Adjust)
        self.musicView.setMovement(QListView.Movement.Static)
        self.musicView.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        self.musicView.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.musicView.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.musicView.setUniformItemSizes(True)
        self.musicView.setWordWrap(True)
        self.musicView.setIconSize(self.RESULT_ICON_SIZE)
        self.musicView.setGridSize(self.RESULT_ITEM_SIZE)
        self.musicView.setStyleSheet("""
            QListView::item {
                border: 1px solid transparent;
                border-radius: 4px;
                padding: 4px;
            }
            QListView::item:selected {
                background: rgba(21, 160, 111, 0.24);
                border: 2px solid #15a06f;
            }
            QListView::item:focus {
                border: 2px solid #15a06f;
            }
            """)

    def _persist_splitter_state(self):
        self._settings.setValue("music/splitter_state", self.musicSplitter.saveState())

    def _set_editor_context(self, text):
        self.bundle.setText(text)
        self.label.setText(f"Music · {text}")

    def _update_results_hint(self):
        if not self.model.assets and not self.model.missing and not self.model.filter:
            self.resultsHint.setText(
                "No music data yet. Use Check in Configuration to download it."
            )
        elif self.model.missing:
            self.resultsHint.setText(
                f"{self.model.missing} tracks not in your game data are hidden. "
                "Complete the in-game download to edit them."
            )
        else:
            self.resultsHint.clear()

    def _connect_callbacks(self):
        self.musicView.clicked.connect(self._on_track_clicked)
        self.selectButton.clicked.connect(self._select_audio)
        self.replaceButton.clicked.connect(self._replace)
        self.restoreButton.clicked.connect(self._restore)
        self.extractButton.clicked.connect(self._extract)
        self.copyButton.clicked.connect(self._copy)
        self.wholeTrackButton.clicked.connect(self._loop_whole_track)
        self.loopStartBox.valueChanged.connect(self._loop_changed)
        self.loopEndBox.valueChanged.connect(self._loop_changed)
        self.favoriteBox.stateChanged.connect(self._toggle_favorite)
        self.favoritesBox.stateChanged.connect(self._toggle_favorites_filter)
        self.categoryBox.currentIndexChanged.connect(self._category_changed)
        self.model.modelReset.connect(self._update_results_hint)

    def hideEvent(self, event):
        for player in (self.current, self.preview):
            player.stop()
        super().hideEvent(event)

    def is_busy(self):
        """Whether a bundle is being written."""
        return self._worker is not None

    def _start(self, message, callback, success):
        if self.is_busy():
            return
        for player in (self.current, self.preview):
            player.stop()
        self.setEnabled(False)
        self._set_editor_context(message)
        # A bound method runs on the GUI thread; a closure would run in the worker.
        self._on_success = success
        self._worker = _Worker(callback, self)
        self._worker.completed.connect(self._completed)
        self._worker.failed.connect(self._failed)
        self._worker.finished.connect(self._finished)
        self._worker.start()

    def _completed(self, result):
        success, self._on_success = self._on_success, None
        if success:
            success(result)

    def _finished(self):
        worker, self._worker = self._worker, None
        self.setEnabled(True)
        if self.selected is not None:
            self._set_editor_context(f"Editing {asset_name(self.selected)}")
        if worker:
            worker.deleteLater()

    def _failed(self, message):
        show_toast(self, "Music", message, ToastPreset.ERROR_DARK)

    def _playback_error(self, message):
        show_toast(self, "Music", f"Playback failed: {message}", ToastPreset.ERROR_DARK)

    def _on_track_clicked(self, index):
        if not index.isValid() or self.is_busy():
            return
        self.selected = self.model.assets[index.row()]
        self.service.bundle = self.selected.bundle
        self._set_editor_context(f"Editing {asset_name(self.selected)}")
        self.favoriteBox.setEnabled(True)
        self.favoriteBox.setChecked(self.selected.favorite)
        self._load_current()

    def _load_current(self):
        for button in (
            self.replaceButton,
            self.extractButton,
            self.restoreButton,
            self.copyButton,
        ):
            button.setEnabled(False)
        try:
            info = self.service.current_info()
        except (OSError, ValueError) as error:
            self.current.set_source(None)
            self.trackInfo.setText("")
            QMessageBox.warning(self, "Music", f"Could not load this track:\n{error}")
            return
        self.current.set_source(self.service.preview_path, info["loop"])
        self.trackInfo.setText(_describe(self.selected, info))
        self.extractButton.setEnabled(True)
        self.restoreButton.setEnabled(True)
        self.copyButton.setEnabled(True)
        self._update_replace_button()

    def _update_replace_button(self):
        self.replaceButton.setEnabled(
            self.selected is not None
            and bool(self.service.audio_path)
            and self.extractButton.isEnabled()
        )

    def _select_audio(self):
        file, _ = QFileDialog.getOpenFileUrl(self, "Select Audio", "", AUDIO_FILTER)
        if file and file.url() != "":
            self._set_audio(file.toLocalFile())

    def _set_audio(self, file_path: str) -> None:
        try:
            duration = audio_duration(file_path)
        except (OSError, ValueError) as error:
            show_toast(
                self,
                "Music",
                f"Could not read this file: {error}",
                ToastPreset.ERROR_DARK,
            )
            return
        if duration <= MIN_LOOP:
            show_toast(self, "Music", "The audio is too short", ToastPreset.ERROR_DARK)
            return
        self.service.audio_path = file_path
        self.assetEdit.setText(file_path)
        self._duration = duration
        for box in (self.loopStartBox, self.loopEndBox):
            box.setEnabled(True)
        self.wholeTrackButton.setEnabled(True)
        self.preview.set_source(file_path)
        self._loop_whole_track()
        self._update_replace_button()

    def _loop_whole_track(self):
        with (
            QtCore.QSignalBlocker(self.loopStartBox),
            QtCore.QSignalBlocker(self.loopEndBox),
        ):
            self.loopEndBox.setRange(MIN_LOOP, self._duration)
            self.loopStartBox.setRange(0, self._duration - MIN_LOOP)
            self.loopStartBox.setValue(0)
            self.loopEndBox.setValue(self._duration)
        self._loop_changed()

    def _loop_changed(self, *_):
        start, end = self.loopStartBox.value(), self.loopEndBox.value()
        with (
            QtCore.QSignalBlocker(self.loopStartBox),
            QtCore.QSignalBlocker(self.loopEndBox),
        ):
            self.loopStartBox.setMaximum(max(0, end - MIN_LOOP))
            self.loopEndBox.setMinimum(start + MIN_LOOP)
        start, end = self.loopStartBox.value(), self.loopEndBox.value()
        whole = end >= self._duration - 0.005
        self.service.loop_start = start
        self.service.loop_end = None if whole else end
        self.preview.set_loop((start, end))
        self.previewInfo.setText(
            f"{format_time(self._duration)} · loops from {format_time(start)}"
            f" to {format_time(end)}"
            + ("" if whole else f" · audio after {format_time(end)} is never played")
        )

    def _replace(self):
        if not self.selected or not self.service.audio_path:
            return
        selected = self.selected

        def replace():
            if APP_CONFIG.create_backup:
                self.service.ensure_backup()
            self.service.replace_bundle()

        def done(_):
            if APP_CONFIG.create_backup:
                self.model.set_backup_state(selected.id, True)
                session.commit()
            self._refresh_results()
            self._load_current()
            show_toast(
                self, "Music", "Track replacement successful", ToastPreset.SUCCESS_DARK
            )

        self._start(f"Replacing {asset_name(selected)}…", replace, done)

    def _restore(self):
        if not self.selected:
            return

        def done(restored):
            if restored:
                self._load_current()
                show_toast(
                    self,
                    "Backup",
                    "Track restored successfully",
                    ToastPreset.SUCCESS_DARK,
                )
            else:
                show_toast(
                    self, "Backup", "Track backup not found", ToastPreset.WARNING_DARK
                )

        self._start(
            f"Restoring {asset_name(self.selected)}…", self.service.restore_asset, done
        )

    def _extract(self):
        if not self.selected:
            return
        self._start(
            f"Extracting {asset_name(self.selected)}…",
            lambda name=self.selected.name: self.service.extract_audio(name),
            lambda _: show_toast(
                self,
                "Music Extraction",
                'Track extracted to "images/music"',
                ToastPreset.SUCCESS_DARK,
            ),
        )

    def _copy(self):
        self.service.copy_bundle()
        show_toast(
            self,
            "Music Copying",
            'Track bundle copied to "bundles/music"',
            ToastPreset.SUCCESS_DARK,
        )

    def _refresh_results(self):
        bundle = self.selected.bundle if self.selected else None
        self.model.refresh()
        for row, asset in enumerate(self.model.assets):
            if asset.bundle == bundle:
                self.selected = asset
                self.musicView.setCurrentIndex(self.model.index(row, 0))
                break

    def _toggle_favorite(self, state):
        if self.selected and self.selected.favorite != (
            state == Qt.CheckState.Checked.value
        ):
            self.selected.favorite = state == Qt.CheckState.Checked.value
            session.commit()
            show_toast(
                self,
                "Favorite",
                "Track favorite status updated",
                ToastPreset.SUCCESS_DARK,
            )

    def _toggle_favorites_filter(self, state):
        self.model.show_favorites = state == Qt.CheckState.Checked.value
        self._refresh_results()

    def _category_changed(self, *_):
        self.model.category = self.categoryBox.currentData() or ""
        self._refresh_results()

    @staticmethod
    def _dropped_audio(event):
        if not event.mimeData().hasUrls():
            return None
        for url in event.mimeData().urls():
            if url.isLocalFile() and is_audio_file(url.toLocalFile()):
                return url.toLocalFile()
        return None

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        """Accepts drag and drop of audio files."""
        if not self.is_busy() and self._dropped_audio(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        """Handles the drop event of an audio file."""
        file_path = self._dropped_audio(event)
        if file_path and not self.is_busy():
            self._set_audio(file_path)
            event.acceptProposedAction()


def _describe(track, info) -> str:
    """Where the track plays, its length and loop, and whether it is replaced."""
    parts = [CATEGORY_LABELS.get(track.category or "", "Music")]
    if track.stage in STAGE_LABELS:
        parts.append(STAGE_LABELS[track.stage])
    parts.append(format_time(info["duration"]))
    if info["loop"]:
        start, end = info["loop"]
        parts.append(f"loops {format_time(start)}–{format_time(end)}")
    parts.append("Replaced" if info["replaced"] else "Original")
    return " · ".join(parts) + f"\n{track.name}"
