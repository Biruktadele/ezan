"""
Dynamic Audio Spectrum / Waveform Visualizer
Renders an animated cyberpunk audio equalizer bar with glowing neon frequency peaks.
"""

import math
from PyQt6.QtCore import Qt, QTimer, QPointF
from PyQt6.QtGui import QPainter, QColor, QPen, QBrush, QLinearGradient
from PyQt6.QtWidgets import QWidget

from gui.theme import COLORS


class AudioWaveVisualizer(QWidget):
    """
    Sleek horizontal audio frequency equalizer bar that animates when active.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(28)
        self.setMinimumWidth(200)

        self.is_active = False
        self.phase = 0.0
        self.num_bars = 36
        self.color_scheme = "CYAN"  # CYAN, EMERALD, CORAL

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(20)

    def set_active(self, active: bool, color_scheme: str = "CYAN"):
        self.is_active = active
        self.color_scheme = color_scheme
        self.update()

    def _tick(self):
        if self.is_active:
            self.phase = (self.phase + 0.18) % (2 * math.pi)
            self.update()
        else:
            if self.phase != 0.0:
                self.phase = 0.0
                self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w = self.width()
        h = self.height()
        bar_w = max(2.0, (w - (self.num_bars * 3)) / self.num_bars)

        # Base color
        if self.color_scheme == "EMERALD":
            primary = QColor("#00FFA3")
            glow = QColor("#005030")
        elif self.color_scheme == "CORAL":
            primary = QColor("#FF3366")
            glow = QColor("#501020")
        else:
            primary = QColor("#00F0FF")
            glow = QColor("#004060")

        mid_y = h / 2.0

        for i in range(self.num_bars):
            x = i * (bar_w + 3) + 4
            if self.is_active:
                # Harmonic oscillation with bell-curve envelope in center
                center_factor = math.sin((i / self.num_bars) * math.pi)
                wave = (math.sin(self.phase * 2.2 + i * 0.4) * 0.6 +
                        math.cos(self.phase * 3.1 + i * 0.7) * 0.4)
                bar_h = max(3.0, (abs(wave) * (h - 6) * center_factor))
            else:
                bar_h = 2.0

            y = mid_y - bar_h / 2.0

            grad = QLinearGradient(x, y, x, y + bar_h)
            grad.setColorAt(0.0, primary)
            grad.setColorAt(1.0, glow)

            painter.setBrush(QBrush(grad))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(int(x), int(y), int(bar_w), int(bar_h), 2, 2)
