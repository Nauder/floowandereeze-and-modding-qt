"""
Main window implementation for the Floowandereeze & Modding application.
This module provides the main application window that hosts all the different
pages and handles navigation between them.
"""

import logging
import pathlib
from typing import List, Type

from PySide6 import QtWidgets, QtCore, QtGui
from PySide6.QtWidgets import QSplashScreen
from pyqttoast import ToastPreset

from pages.background import Background
from pages.backups import Backups
from pages.card import Card
from pages.card_icon import CardIcon
from pages.coin import Coin
from pages.deck_box import DeckBox
from pages.config import Config
from pages.face import Face
from pages.field import Field
from pages.icon import Icon
from pages.music import Music
from pages.sleeve import Sleeve
from pages.summon_animation import SummonAnimation
from pages.ui.main_window import Ui_MainWindow
from pages.wallpaper import Wallpaper
from util.python_utils import is_valid_game_path
from util.constants import APP_CONFIG, BG_TEMPLATE
from util.ui_util import show_toast

logger = logging.getLogger(__name__)


class MainWindow(QtWidgets.QMainWindow, Ui_MainWindow):
    """
    Main window class that serves as the container for all application pages.

    This class handles:
    - Loading and managing different pages (Config, Sleeve, Card, etc.)
    - Navigation between pages through the toolbar
    - Background image management
    - Game path validation and error handling

    Attributes:
        splash: The splash screen widget used during application startup
    """

    def __init__(self, splash: QSplashScreen):
        """
        Initialize the main window.

        Args:
            splash: The splash screen widget to show loading progress
        """
        super().__init__()
        self.splash = splash
        self.setupUi(self)
        self.actionbackups_button = QtGui.QAction(
            QtGui.QIcon(":/ui/images/backups.png"),
            "Backups",
            self,
        )
        self.toolBar.addAction(self.actionbackups_button)

        # Set minimum size for responsive behavior (16:9 aspect ratio)
        self.setMinimumSize(960, 540)

        self._load_pages()
        self._configure_navigation()
        self._connect_menu_callbacks()
        self._load_bg()

        self.showMaximized()

    def _load_pages(self) -> None:
        """Loads the pages into the main stack based on the validity of the game path."""
        is_valid, error_message = is_valid_game_path(APP_CONFIG.game_path or "")

        if APP_CONFIG.game_path and is_valid:
            pages: List[Type[QtWidgets.QWidget]] = [
                Config,
                Sleeve,
                Card,
                CardIcon,
                Face,
                Background,
                Icon,
                Field,
                Wallpaper,
                Coin,
                DeckBox,
                SummonAnimation,
                Music,
            ]

            # Always load the Config page first
            self.mainStack.addWidget(Config())

            # Try to load other pages, fallback to Config if they fail
            for page in pages[1:]:  # Skip Config since it's already loaded
                try:
                    self.splash.showMessage(
                        f"Loading {page.__name__}s...",
                        alignment=QtCore.Qt.AlignBottom | QtCore.Qt.AlignCenter,
                        color=QtCore.Qt.white,
                    )
                    self.mainStack.addWidget(page())
                except Exception as e:
                    logger.exception("Failed to load the %s tab", page.__name__)
                    show_toast(
                        self,
                        f"{page.__name__} Error",
                        f"Failed to load {page.__name__} tab: {str(e)}",
                        ToastPreset.WARNING_DARK,
                    )
                    # Add a placeholder widget that shows the error
                    error_widget = QtWidgets.QWidget()
                    layout = QtWidgets.QVBoxLayout()
                    error_label = QtWidgets.QLabel(
                        f"Failed to load {page.__name__} tab:\n{str(e)}"
                    )
                    error_label.setAlignment(QtCore.Qt.AlignCenter)
                    layout.addWidget(error_label)
                    error_widget.setLayout(layout)
                    self.mainStack.addWidget(error_widget)
        else:
            if error_message and APP_CONFIG.game_path:
                show_toast(
                    self,
                    "Game Path",
                    f"There was a problem with the Game Path: {error_message}",
                    ToastPreset.WARNING_DARK,
                )
            self.mainStack.addWidget(Config())
            for action in self.toolBar.actions():
                action.setEnabled(
                    action in (self.actionconfig_button, self.actionbackups_button)
                )

        self._backup_index = self.mainStack.addWidget(Backups())

    def closeEvent(self, event):
        """Keep worker-owned pages alive while bundle writes finish."""
        for page in self.findChildren(SummonAnimation):
            if page.is_busy():
                event.ignore()
                page.status.setText(
                    "Wait for the animation operation to finish before closing."
                )
                return
        for page in self.findChildren(Music):
            if page.is_busy():
                event.ignore()
                return
        super().closeEvent(event)

    def _connect_menu_callbacks(self) -> None:
        """Connects the menu buttons to their respective pages in the stack."""
        for index, button in enumerate(self._navigation_buttons):
            if button is self.actionbackups_button:
                index = self._backup_index
            button.triggered.connect(
                lambda _, idx=index: self.mainStack.setCurrentIndex(idx)
            )

        self.mainStack.currentChanged.connect(self._sync_navigation_state)
        self._sync_navigation_state(self.mainStack.currentIndex())

    def _configure_navigation(self) -> None:
        """Configure toolbar labels, active states, and text placement."""
        button_size = QtCore.QSize(92, 62)
        icon_size = QtCore.QSize(30, 30)

        self.toolBar.setToolButtonStyle(
            QtCore.Qt.ToolButtonStyle.ToolButtonTextUnderIcon
        )
        self.toolBar.setIconSize(icon_size)
        self._navigation_buttons = [
            self.actionconfig_button,
            self.actionsleeve_button,
            self.actioncard_button,
            self.actioncard_icon_button,
            self.actionface_button,
            self.actionbackground_button,
            self.actionicon_button,
            self.actionfield_button,
            self.actionwallpaper_button,
            self.actioncoin_button,
            self.actiondeck_box_button,
            self.actionsummon_animation_button,
            self.actionmusic_button,
            self.actionbackups_button,
        ]
        labels = [
            "Configuration",
            "Sleeves",
            "Cards",
            "Card Icons",
            "Faces",
            "Background",
            "Icons",
            "Fields",
            "Wallpapers",
            "Coins",
            "Deck Boxes",
            "Summons",
            "Music",
            "Backups",
        ]
        action_group = QtGui.QActionGroup(self)
        action_group.setExclusive(True)
        self._navigation_group = action_group

        for action, label in zip(self._navigation_buttons, labels):
            action.setText(label)
            action.setToolTip(label)
            action.setCheckable(True)
            self._normalize_navigation_icon(action, icon_size)
            action_group.addAction(action)
            tool_button = self.toolBar.widgetForAction(action)
            if isinstance(tool_button, QtWidgets.QToolButton):
                tool_button.setFixedSize(button_size)
                tool_button.setIconSize(icon_size)
                tool_button.setToolButtonStyle(
                    QtCore.Qt.ToolButtonStyle.ToolButtonTextUnderIcon
                )

    def _sync_navigation_state(self, index: int) -> None:
        """Keep the toolbar active state aligned with the stacked page."""
        if index == self._backup_index:
            self.actionbackups_button.setChecked(True)
            return
        if 0 <= index < len(self._navigation_buttons):
            self._navigation_buttons[index].setChecked(True)

    @staticmethod
    def _normalize_navigation_icon(action: QtGui.QAction, size: QtCore.QSize) -> None:
        """Center each toolbar icon in a fixed square pixmap."""
        source = action.icon().pixmap(QtCore.QSize(256, 256))
        if source.isNull():
            return

        source.setDevicePixelRatio(1)
        scaled = source.scaled(
            size,
            QtCore.Qt.AspectRatioMode.KeepAspectRatio,
            QtCore.Qt.TransformationMode.SmoothTransformation,
        )

        canvas = QtGui.QPixmap(size)
        canvas.fill(QtCore.Qt.GlobalColor.transparent)

        x = (size.width() - scaled.width()) // 2
        y = (size.height() - scaled.height()) // 2

        painter = QtGui.QPainter(canvas)
        painter.drawPixmap(x, y, scaled)
        painter.end()

        action.setIcon(QtGui.QIcon(canvas))

    def _load_bg(self) -> None:
        """Loads the background image based on the configuration."""
        bg_path = (
            pathlib.Path(APP_CONFIG.background_path)
            if APP_CONFIG.background_path
            else None
        )
        if bg_path and bg_path.exists():
            self.set_background(
                APP_CONFIG.background_path,
                APP_CONFIG.background_mode or "stretched",
            )
        else:
            self.set_background(None, "stretched")

    def set_background(self, file_path: str | None, mode: str) -> None:
        """Apply the selected background image and rendering mode."""
        self.centralwidget.set_background(file_path, mode)
        self.setStyleSheet(BG_TEMPLATE.replace("$BG$", ""))
