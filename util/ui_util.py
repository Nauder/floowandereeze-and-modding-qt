"""
UI utility functions for the application.
This module provides functions for UI-related tasks like showing toasts
and managing the application's color palette.
"""

import logging
from contextlib import contextmanager
from functools import wraps

from PySide6.QtGui import QPalette, QColor
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from pyqttoast import Toast, ToastPreset


def show_toast(parent, title: str, text: str, preset: ToastPreset):
    """
    Show a toast notification to the user.

    Args:
        parent: The parent widget for the toast
        title: The title text of the toast
        text: The main text content of the toast
        preset: The visual preset to apply to the toast
    """
    toast = Toast(parent)
    toast.setDuration(5000)
    toast.setBorderRadius(3)
    toast.setTitle(title)
    toast.setText(text)
    toast.applyPreset(preset)
    toast.show()


logger = logging.getLogger(__name__)


def report_errors(title: str):
    """Tell the user when a page action could not change the game files."""

    def decorator(action):
        # Only takes self: Qt would otherwise pass the button's checked state.
        @wraps(action)
        def wrapper(self):
            try:
                action(self)
            except (OSError, RuntimeError, ValueError) as error:
                logger.exception("%s action failed", title)
                show_toast(self, title, str(error), ToastPreset.ERROR_DARK)

        return wrapper

    return decorator


@contextmanager
def busy_cursor():
    """Show a wait cursor while slow work blocks the interface."""
    QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    try:
        yield
    finally:
        QApplication.restoreOverrideCursor()


def search_overframe_data(service, game_path) -> bool:
    """Search the install for the overframe gate with a busy cursor.

    Returns True when found; the service then remembers the location.
    """
    with busy_cursor():
        try:
            return service.search(game_path) is not None
        except OSError:
            logging.getLogger(__name__).exception("Overframe data search failed")
            return False


def get_dark_mode_palette(app=None):
    """
    Create and return a dark mode color palette for the application.

    Args:
        app: The QApplication instance to get the base palette from.
             If None, a new QPalette will be created.

    Returns:
        QPalette: A dark mode color palette configured with appropriate colors
                 for various UI elements.
    """
    dark_palette = app.palette()
    dark_palette.setColor(QPalette.Window, QColor(53, 53, 53))
    dark_palette.setColor(QPalette.WindowText, Qt.white)
    dark_palette.setColor(QPalette.Disabled, QPalette.WindowText, QColor(127, 127, 127))
    dark_palette.setColor(QPalette.Base, QColor(42, 42, 42))
    dark_palette.setColor(QPalette.AlternateBase, QColor(66, 66, 66))
    dark_palette.setColor(QPalette.ToolTipBase, QColor(53, 53, 53))
    dark_palette.setColor(QPalette.ToolTipText, Qt.white)
    dark_palette.setColor(QPalette.Text, Qt.white)
    dark_palette.setColor(QPalette.Disabled, QPalette.Text, QColor(127, 127, 127))
    dark_palette.setColor(QPalette.Dark, QColor(35, 35, 35))
    dark_palette.setColor(QPalette.Shadow, QColor(20, 20, 20))
    dark_palette.setColor(QPalette.Button, QColor(53, 53, 53))
    dark_palette.setColor(QPalette.ButtonText, Qt.white)
    dark_palette.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(127, 127, 127))
    dark_palette.setColor(QPalette.BrightText, Qt.red)
    dark_palette.setColor(QPalette.Link, QColor(42, 130, 218))
    dark_palette.setColor(QPalette.Highlight, QColor(42, 130, 218))
    dark_palette.setColor(QPalette.Disabled, QPalette.Highlight, QColor(80, 80, 80))
    dark_palette.setColor(QPalette.HighlightedText, Qt.white)
    dark_palette.setColor(
        QPalette.Disabled,
        QPalette.HighlightedText,
        QColor(127, 127, 127),
    )

    return dark_palette
