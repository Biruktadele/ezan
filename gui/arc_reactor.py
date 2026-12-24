"""
Arc Reactor Animated Visualizer Widget
Represents the neural core, audio synthesis state, and sensory activity of JARVIS.
Features multi-layer counter-rotating holographic rings, precision HUD reticle ticks,
dynamic audio waveform frequency visualizer, pulsating quantum core,
and real-time robotic gaze-tracking that follows Biruk's movement across the room.
"""

import math
from PyQt6.QtCore import Qt, QTimer, QPointF
from PyQt6.QtGui import QPainter, QColor, QPen, QBrush, QRadialGradient, QFont, QPolygonF
from PyQt6.QtWidgets import QWidget

from gui.theme import COLORS


class ArcReactorWidget(QWidget):
    """
    Stunning Animated Holographic Arc Reactor widget with integrated
    real-time audio waveform visualizer and robotic gaze tracking.
    """

    STATES = {
        "IDLE": {
            "name": "STANDBY // ONLINE",
            "color_main": QColor("#00F0FF"),
            "color_glow": QColor(0, 240, 255, 60),
            "speed": 0.6,
            "pulse_speed": 0.04,
            "wave_amp": 0.2
        },
        "LISTENING": {
            "name": "SENSORY // LISTENING",
            "color_main": QColor("#00FFA3"),
            "color_glow": QColor(0, 255, 163, 90),
            "speed": 1.4,
            "pulse_speed": 0.09,
            "wave_amp": 0.8
        },
        "THINKING": {
            "name": "NEURAL // SYNTHESIS",
            "color_main": QColor("#FFB800"),
            "color_glow": QColor(255, 184, 0, 90),
            "speed": 3.2,
            "pulse_speed": 0.14,
            "wave_amp": 0.5
        },
        "SPEAKING": {
            "name": "AUDIO // VOCALIZING",
            "color_main": QColor("#0099FF"),
            "color_glow": QColor(0, 153, 255, 110),
            "speed": 2.2,
            "pulse_speed": 0.11,
            "wave_amp": 1.0
        },
        "STOPPED": {
            "name": "INTERRUPT // HALTED",
            "color_main": QColor("#FF3366"),
            "color_glow": QColor(255, 51, 102, 100),
            "speed": 0.2,
            "pulse_speed": 0.05,
            "wave_amp": 0.1
        }
    }

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(220, 220)
        self.setMaximumHeight(260)

        self.current_state = "IDLE"
        self.angle = 0.0
        self.inner_angle = 0.0
        self.pulse_phase = 0.0
        self.wave_phase = 0.0

        # Robotic Gaze Coordinates (-1.0 to +1.0)
        self.gaze_target_x = 0.0
        self.gaze_target_y = 0.0
        self.current_gaze_x = 0.0
        self.current_gaze_y = 0.0

        # Animation timer at ~60 FPS
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._update_animation)
        self.timer.start(16)

    def set_state(self, state: str):
        """Update active reactor state."""
        state_key = state.upper()
        if state_key in self.STATES:
            self.current_state = state_key
            self.update()

    def set_gaze_target(self, dx: float, dy: float):
        """Update robotic eye-contact gaze target coordinates (-1.0 to +1.0)."""
        self.gaze_target_x = max(-1.0, min(1.0, dx))
        self.gaze_target_y = max(-1.0, min(1.0, dy))

    def _update_animation(self):
        cfg = self.STATES.get(self.current_state, self.STATES["IDLE"])
        self.angle = (self.angle + cfg["speed"]) % 360
        self.inner_angle = (self.inner_angle - cfg["speed"] * 1.5) % 360
        self.pulse_phase = (self.pulse_phase + cfg["pulse_speed"]) % (2 * math.pi)
        self.wave_phase = (self.wave_phase + 0.12) % (2 * math.pi)

        # Smooth exponential interpolation for robotic gaze
        self.current_gaze_x += (self.gaze_target_x - self.current_gaze_x) * 0.12
        self.current_gaze_y += (self.gaze_target_y - self.current_gaze_y) * 0.12

        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        width = self.width()
        height = self.height()
        center = QPointF(width / 2.0, height / 2.0)
        radius = min(width, height) / 2.0 - 18

        cfg = self.STATES.get(self.current_state, self.STATES["IDLE"])
        main_color = cfg["color_main"]
        glow_color = cfg["color_glow"]
        wave_amp = cfg["wave_amp"]

        # Pulse modifier (-4 to +4 pixels)
        pulse = math.sin(self.pulse_phase) * 4.0

        # Dynamic Gaze Center for Core (shifts up to ±16px with Biruk's position)
        gaze_shift_x = self.current_gaze_x * 16.0
        gaze_shift_y = self.current_gaze_y * 14.0
        core_center = QPointF(center.x() + gaze_shift_x, center.y() + gaze_shift_y)

        # 1. Background radial ambient glow (centered on core)
        grad = QRadialGradient(core_center, radius + pulse + 10)
        grad.setColorAt(0.0, glow_color)
        grad.setColorAt(0.65, QColor(glow_color.red(), glow_color.green(), glow_color.blue(), 25))
        grad.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setBrush(QBrush(grad))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(core_center, radius + pulse + 10, radius + pulse + 10)

        # 2. Outer Precision Fixed HUD Reticle Ticks (36 ticks = every 10 degrees)
        tick_pen = QPen(QColor(COLORS["border_subtle"]), 1.2)
        tick_accent_pen = QPen(main_color, 1.8)

        for i in range(36):
            deg = i * 10
            rad = math.radians(deg)
            is_cardinal = (i % 3 == 0)
            t_len = 8 if is_cardinal else 4

            r_out = radius
            r_in = radius - t_len

            p1 = QPointF(center.x() + r_out * math.cos(rad), center.y() + r_out * math.sin(rad))
            p2 = QPointF(center.x() + r_in * math.cos(rad), center.y() + r_in * math.sin(rad))

            painter.setPen(tick_accent_pen if is_cardinal else tick_pen)
            painter.drawLine(p1, p2)

        # 3. Outer Boundary Circle
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(COLORS["border_subtle"]), 1.0))
        painter.drawEllipse(center, radius, radius)

        # 4. Outer Rotating Segmented Holographic Arcs (4 quadrants)
        pen_arcs = QPen(main_color, 2.8)
        painter.setPen(pen_arcs)
        for i in range(4):
            start_deg = int((self.angle + i * 90) % 360) * 16
            span_deg = 50 * 16
            arc_r = radius - 6
            painter.drawArc(
                int(center.x() - arc_r),
                int(center.y() - arc_r),
                int(arc_r * 2),
                int(arc_r * 2),
                start_deg,
                span_deg
            )

        # 5. Middle Counter-Rotating Dial with Energy Notches (follows gaze slightly)
        mid_center = QPointF(center.x() + gaze_shift_x * 0.4, center.y() + gaze_shift_y * 0.4)
        mid_r = radius * 0.72 + pulse * 0.4
        painter.setPen(QPen(QColor(main_color.red(), main_color.green(), main_color.blue(), 140), 1.2, Qt.PenStyle.DashLine))
        painter.drawEllipse(mid_center, mid_r, mid_r)

        # 6. Dynamic Radial Audio Waveform Visualizer (24 bouncing spectrum bars centered on gaze)
        num_bars = 24
        bar_base_r = radius * 0.50
        for i in range(num_bars):
            angle_rad = math.radians(i * (360.0 / num_bars) + self.inner_angle)
            # Harmonic frequency oscillation
            wave_val = (math.sin(self.wave_phase * 2.0 + i * 0.8) + math.cos(self.wave_phase + i * 1.5)) * 0.5
            bar_height = (4.0 + abs(wave_val) * 14.0 * wave_amp)

            b_start = bar_base_r
            b_end = bar_base_r + bar_height

            p_start = QPointF(core_center.x() + b_start * math.cos(angle_rad), core_center.y() + b_start * math.sin(angle_rad))
            p_end = QPointF(core_center.x() + b_end * math.cos(angle_rad), core_center.y() + b_end * math.sin(angle_rad))

            alpha = int(120 + abs(wave_val) * 135)
            bar_color = QColor(main_color.red(), main_color.green(), main_color.blue(), alpha)
            painter.setPen(QPen(bar_color, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(p_start, p_end)

        # 7. Inner Quantum Core (Tracks Biruk's face/body position!)
        core_r = radius * 0.34 + pulse * 0.6
        core_grad = QRadialGradient(core_center, core_r)
        core_grad.setColorAt(0.0, QColor(255, 255, 255, 240))
        core_grad.setColorAt(0.35, main_color)
        core_grad.setColorAt(0.85, QColor(main_color.red(), main_color.green(), main_color.blue(), 90))
        core_grad.setColorAt(1.0, QColor(main_color.red(), main_color.green(), main_color.blue(), 20))
        painter.setBrush(QBrush(core_grad))
        painter.setPen(QPen(main_color, 1.8))
        painter.drawEllipse(core_center, core_r, core_r)

        # 8. Core Hexagon Node Grid / Robotic Iris
        hex_poly = QPolygonF()
        hex_r = core_r * 0.65
        for i in range(6):
            rad = math.radians(i * 60 + self.angle * 0.5)
            hex_poly.append(QPointF(core_center.x() + hex_r * math.cos(rad), core_center.y() + hex_r * math.sin(rad)))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(255, 255, 255, 180), 1.2))
        painter.drawPolygon(hex_poly)

        # 9. Center Status Label with Holographic Pill
        pill_w = 140
        pill_h = 22
        pill_x = int(center.x() - pill_w / 2.0)
        pill_y = int(center.y() + radius + 2)

        painter.setBrush(QBrush(QColor(7, 10, 18, 210)))
        painter.setPen(QPen(QColor(main_color.red(), main_color.green(), main_color.blue(), 160), 1.0))
        painter.drawRoundedRect(pill_x, pill_y, pill_w, pill_h, 6, 6)

        painter.setPen(main_color)
        font = QFont("JetBrains Mono", 8, QFont.Weight.Bold)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.2)
        painter.setFont(font)
        painter.drawText(pill_x, pill_y, pill_w, pill_h, Qt.AlignmentFlag.AlignCenter, cfg["name"])
