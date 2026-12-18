"""Compact audio player for music previews, with loop playback."""

from PySide6 import QtCore, QtWidgets
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QIcon
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

from util.audio_utils import format_time

# Seconds of audio before the loop end played by "Hear loop".
LOOP_LEAD_IN = 4.0


class AudioPlayer(QtWidgets.QFrame):
    """Play one file and repeat it between loop points, like the game does.

    The source can be given as a path or as a callable returning one, so
    decoding the game's track waits until it is first played.
    """

    error = QtCore.Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("audioPlayer")
        self.setStyleSheet(
            "#audioPlayer { background-color: rgba(12, 12, 12, 0.7);"
            " border: 1px solid #2f2f2f; border-radius: 5px; }"
        )
        self._source = None
        self._loaded = None
        self._loop = None
        self._seeking = False

        self.output = QAudioOutput(self)
        self.output.setVolume(0.6)
        self.player = None
        self._new_player()

        self.playButton = QtWidgets.QPushButton(self)
        self.playButton.setObjectName("playButton")
        self.playButton.setCursor(Qt.CursorShape.PointingHandCursor)
        self.playButton.setToolTip("Play or pause")
        self.loopButton = QtWidgets.QPushButton("Hear loop", self)
        self.loopButton.setObjectName("hearLoopButton")
        self.loopButton.setCursor(Qt.CursorShape.PointingHandCursor)
        self.loopButton.setToolTip(
            f"Play the last {LOOP_LEAD_IN:g} seconds before the loop end and the jump"
            " back to the loop start"
        )
        self.slider = QtWidgets.QSlider(Qt.Orientation.Horizontal, self)
        self.slider.setObjectName("positionSlider")
        self.slider.setCursor(Qt.CursorShape.PointingHandCursor)
        self.time = QtWidgets.QLabel(self)
        self.time.setObjectName("timeLabel")
        self.time.setMinimumWidth(110)
        self.time.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self.loopCheck = QtWidgets.QCheckBox("Repeat loop", self)
        self.loopCheck.setObjectName("repeatLoopBox")
        self.loopCheck.setCursor(Qt.CursorShape.PointingHandCursor)
        self.loopCheck.setToolTip("Repeat between the loop points, as the game does")
        self.loopCheck.setChecked(True)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)
        controls = QtWidgets.QHBoxLayout()
        controls.setSpacing(8)
        controls.addWidget(self.playButton)
        controls.addWidget(self.slider, 1)
        controls.addWidget(self.time)
        layout.addLayout(controls)
        options = QtWidgets.QHBoxLayout()
        options.setSpacing(8)
        options.addWidget(self.loopCheck)
        options.addStretch(1)
        options.addWidget(self.loopButton)
        layout.addLayout(options)

        # Positions arrive too rarely for a clean loop; poll while playing.
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(15)
        self._timer.timeout.connect(self._enforce_loop)

        self.playButton.clicked.connect(self.toggle)
        self.loopButton.clicked.connect(self.hear_loop)
        self.slider.sliderPressed.connect(lambda: setattr(self, "_seeking", True))
        self.slider.sliderReleased.connect(self._seek)
        self._state_changed()
        self.set_source(None)

    def _new_player(self) -> None:
        """Create the media player, replacing and discarding any previous one."""
        old = self.player
        if old is not None:
            old.blockSignals(True)
            old.stop()
            old.deleteLater()
        self.player = QMediaPlayer(self)
        self.player.setAudioOutput(self.output)
        self.player.positionChanged.connect(self._position_changed)
        self.player.durationChanged.connect(self._duration_changed)
        self.player.playbackStateChanged.connect(self._state_changed)
        self.player.errorOccurred.connect(self._player_error)

    def _player_error(self, _error, message) -> None:
        self.error.emit(message or "Playback failed")

    def set_source(self, source, loop=None) -> None:
        """Use a path, or a callable returning one, and optional loop seconds."""
        if self._loaded is not None:
            # With Qt 6.7's FFmpeg backend, changing the source of a player that
            # has played, before the event loop runs again, can deadlock the GUI
            # thread. A new player never had a source, so nothing waits.
            self._new_player()
            self._state_changed()
        else:
            self.stop()
        self._source = source
        self._loaded = None
        self.set_loop(loop)
        enabled = source is not None
        for widget in (self.playButton, self.slider, self.loopCheck):
            widget.setEnabled(enabled)
        self.slider.setRange(0, 0)
        self.time.setText("–" if not enabled else "")

    def set_loop(self, loop) -> None:
        """Loop between (start, end) seconds; None plays to the end."""
        self._loop = loop if loop and loop[0] < loop[1] else None
        self.loopButton.setEnabled(self._source is not None and self._loop is not None)
        self.loopCheck.setEnabled(self._source is not None and self._loop is not None)

    def stop(self) -> None:
        """Stop playback, keeping the source."""
        self.player.stop()

    def _ensure_loaded(self) -> bool:
        if self._loaded is not None:
            return True
        source = self._source
        if source is None:
            return False
        try:
            QtWidgets.QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            path = source() if callable(source) else source
        except (OSError, ValueError) as error:
            self.error.emit(str(error))
            return False
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        self._loaded = str(path)
        self.player.setSource(QUrl.fromLocalFile(self._loaded))
        return True

    def toggle(self) -> None:
        """Play or pause."""
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        elif self._ensure_loaded():
            self.player.play()

    def hear_loop(self) -> None:
        """Play into the loop end to check that the jump back sounds right."""
        if self._loop is None or not self._ensure_loaded():
            return
        self.loopCheck.setChecked(True)
        start = max(self._loop[0], self._loop[1] - LOOP_LEAD_IN)
        self.player.setPosition(int(start * 1000))
        self.player.play()

    def _enforce_loop(self) -> None:
        if self._loop is None or not self.loopCheck.isChecked():
            return
        start, end = self._loop
        if self.player.position() >= end * 1000:
            self.player.setPosition(int(start * 1000))

    def _seek(self) -> None:
        self._seeking = False
        if self._ensure_loaded():
            self.player.setPosition(self.slider.value())

    def _position_changed(self, position: int) -> None:
        if not self._seeking:
            self.slider.setValue(position)
        self._update_time(position)
        self._enforce_loop()

    def _duration_changed(self, duration: int) -> None:
        self.slider.setRange(0, duration)
        self._update_time(self.player.position())

    def _update_time(self, position: int) -> None:
        duration = self.player.duration()
        if duration > 0:
            self.time.setText(
                f"{format_time(position / 1000)} / {format_time(duration / 1000)}"
            )

    def _state_changed(self, *_):
        playing = self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        self.playButton.setIcon(
            QIcon.fromTheme(
                QIcon.ThemeIcon.MediaPlaybackPause
                if playing
                else QIcon.ThemeIcon.MediaPlaybackStart
            )
        )
        if self.playButton.icon().isNull():
            self.playButton.setText("Pause" if playing else "Play")
        if playing:
            self._timer.start()
        else:
            self._timer.stop()
