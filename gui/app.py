"""
EZAN Desktop Application
High-performance native HUD application built with PyQt6.
Integrates live YOLO vision, Piper TTS voice streaming, faster-whisper speech recognition,
and agentic tool execution on Arch Linux (RTX 4070).
Thread-safe architecture utilizing Python threading and QObject signal bridges.
Features Iron Man Holographic HUD styling, immediate voice stop/interrupt,
and dynamic audio waveform spectrum visualizer.
"""

import sys
import json
import time
import re
import html
import threading
import traceback
from pathlib import Path
from typing import Optional, Dict, Any

from PyQt6.QtCore import Qt, QObject, pyqtSignal, QTimer, QSize
from PyQt6.QtGui import QIcon, QFont, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QTextBrowser, QFrame,
    QScrollArea, QProgressBar, QSplitter, QGridLayout,
    QDialog, QListWidget, QListWidgetItem, QTabWidget
)

from config import AUTO_RESTORE_SESSION, BASE_DIR, LLM_MODEL
from core.brain import AssistantBrain
from core.memory import JarvisMemory
from core.session_memory import SessionMemoryManager
from core.mouth import JarvisMouth
from core.ears import JarvisEars
from core.tools import JarvisTools
from gui.theme import COLORS, MAIN_STYLESHEET
from gui.arc_reactor import ArcReactorWidget
from gui.camera_widget import CameraWidget
from gui.wave_visualizer import AudioWaveVisualizer
from core.robot import RobotObserver


def format_markdown_to_html(text: str) -> str:
    """Format assistant and user markdown text into sleek cyberpunk HTML."""
    if not text:
        return ""

    # Preserve code blocks
    code_blocks = []
    def code_block_repl(m):
        code_blocks.append(m.group(1))
        return f"__CODE_BLOCK_{len(code_blocks)-1}__"

    text = re.sub(r"```(?:\w+)?\n([\s\S]*?)```", code_block_repl, text)

    # Inline code
    inline_codes = []
    def inline_code_repl(m):
        inline_codes.append(m.group(1))
        return f"__INLINE_CODE_{len(inline_codes)-1}__"

    text = re.sub(r"`([^`]+)`", inline_code_repl, text)

    # Escape HTML
    text = html.escape(text)

    # Restore code blocks with high-tech styling
    for idx, cb in enumerate(code_blocks):
        escaped_cb = html.escape(cb)
        cb_html = (
            f'<pre style="background: #080D18; border: 1px solid #1C2A44; border-left: 3px solid #00F0FF; '
            f'border-radius: 8px; padding: 10px 14px; font-family: \'JetBrains Mono\', monospace; '
            f'color: #00FFA3; font-size: 11px; margin: 8px 0px; white-space: pre-wrap;">'
            f'<code>{escaped_cb}</code></pre>'
        )
        text = text.replace(f"__CODE_BLOCK_{idx}__", cb_html)

    # Restore inline codes
    for idx, ic in enumerate(inline_codes):
        escaped_ic = html.escape(ic)
        ic_html = (
            f'<code style="background: #141E33; color: #00F0FF; padding: 2px 6px; '
            f'border-radius: 4px; font-family: \'JetBrains Mono\', monospace; font-size: 11px;">'
            f'{escaped_ic}</code>'
        )
        text = text.replace(f"__INLINE_CODE_{idx}__", ic_html)

    # Bold and italics
    text = re.sub(r"\*\*([^*]+)\*\*", r'<b style="color: #FFFFFF;">\1</b>', text)
    text = re.sub(r"\*([^*]+)\*", r'<i style="color: #94A3B8;">\1</i>', text)

    # Bullets
    text = re.sub(r"(?m)^[\*\-]\s+(.+)$", r'&bull; \1<br>', text)

    # Line breaks
    text = text.replace("\n", "<br>")
    return text


class AgentQuerySignals(QObject):
    token_received = pyqtSignal(str)
    tool_executed = pyqtSignal(str, dict, str)
    state_changed = pyqtSignal(str)
    finished_response = pyqtSignal()


class VoiceInputSignals(QObject):
    transcription_ready = pyqtSignal(str)
    error_occurred = pyqtSignal(str)


class JarvisMainWindow(QMainWindow):
    """
    Main High-Tech HUD Window for EZAN.
    """

    def __init__(self):
        super().__init__()
        self.setWindowTitle("EZAN — Autonomous Neural HUD (Arch Linux · RTX 4070)")
        self.setMinimumSize(1160, 780)
        self.resize(1280, 840)
        self.setStyleSheet(MAIN_STYLESHEET)

        # Backend Modules
        self.session_memory = SessionMemoryManager()
        self.brain = AssistantBrain(
            enable_tools=True,
            session_memory=self.session_memory,
            persist_session=True,
            auto_restore=AUTO_RESTORE_SESSION,
        )
        self.tools = self.brain.tools
        self.memory = JarvisMemory()
        self.mouth = JarvisMouth()
        self.ears = None  # Lazy loaded on microphone click

        self.voice_enabled = True
        self.is_busy = False
        self.chat_history_html = ""
        self.current_assistant_text = ""
        self._active_worker_cancel = threading.Event()

        # Signal bridges for background workers
        self.agent_signals = AgentQuerySignals()
        self.agent_signals.token_received.connect(self._on_token_received)
        self.agent_signals.tool_executed.connect(self._on_tool_executed)
        self.agent_signals.state_changed.connect(self._on_state_changed)
        self.agent_signals.finished_response.connect(self._on_response_finished)

        self.voice_signals = VoiceInputSignals()
        self.voice_signals.transcription_ready.connect(self._on_voice_transcribed)
        self.voice_signals.error_occurred.connect(self._on_voice_error)

        self.presence_badge = None
        self.ctx_badge = None
        self._init_ui()
        self._restore_session_to_ui()
        self._update_context_badge()
        self._init_shortcuts()
        self._init_telemetry_timer()

        # Intelligent Robotic Observer & Cognitive Heartbeat Core
        self.ambient_robot_active = False
        self.ambient_cancel_event = threading.Event()
        self.robot = RobotObserver(
            mouth=self.mouth,
            tools=self.tools,
            on_gaze_updated=self.reactor.set_gaze_target,
            on_presence_changed=self._on_robot_presence_changed,
            on_remark_spoken=self._on_robot_remark_spoken,
            enabled=True
        )
        self.camera_card.detections_updated.connect(self._on_camera_detections)

    def _init_ui(self):
        central_widget = QWidget(self)
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(18, 14, 18, 14)
        main_layout.setSpacing(12)

        # 1. Top Bar: Identity & Real-Time Hardware Telemetry
        main_layout.addLayout(self._build_top_bar())

        # 2. Main Content Splitter
        content_splitter = QSplitter(Qt.Orientation.Horizontal)
        content_splitter.setHandleWidth(8)

        # Left Column: Neural Core, Visual Sensors, and Tactical Action Deck
        left_panel = QWidget()
        left_layout = QVBoxLayout(left_panel)
        left_layout.setContentsMargins(0, 0, 6, 0)
        left_layout.setSpacing(12)

        # Arc Reactor & Core Status Card
        reactor_card = QFrame()
        reactor_card.setObjectName("cardFrame")
        reactor_layout = QVBoxLayout(reactor_card)
        reactor_layout.setContentsMargins(14, 12, 14, 14)
        reactor_layout.setSpacing(6)

        r_hdr = QHBoxLayout()
        r_title = QLabel("NEURAL CORE & VOICE SYNTHESIS")
        r_title.setObjectName("sectionTitle")
        self.voice_state_badge = QLabel("READY")
        self.voice_state_badge.setObjectName("subText")
        self.voice_state_badge.setStyleSheet(f"color: {COLORS['accent_cyan']}; font-weight: bold;")
        r_hdr.addWidget(r_title)
        r_hdr.addStretch()
        r_hdr.addWidget(self.voice_state_badge)
        reactor_layout.addLayout(r_hdr)

        self.reactor = ArcReactorWidget()
        reactor_layout.addWidget(self.reactor, alignment=Qt.AlignmentFlag.AlignCenter)
        left_layout.addWidget(reactor_card)

        # Camera HUD Card
        self.camera_card = CameraWidget()
        left_layout.addWidget(self.camera_card)

        # Tactical Presets Action Deck
        deck_card = QFrame()
        deck_card.setObjectName("cardFrame")
        deck_layout = QVBoxLayout(deck_card)
        deck_layout.setContentsMargins(14, 12, 14, 12)
        deck_layout.setSpacing(8)

        deck_title = QLabel("TACTICAL COMMAND DECK")
        deck_title.setObjectName("sectionTitle")
        deck_layout.addWidget(deck_title)

        grid = QGridLayout()
        grid.setSpacing(8)

        btn_gpu = QPushButton("⚡ GPU Telemetry")
        btn_gpu.setObjectName("pillBtn")
        btn_gpu.clicked.connect(lambda: self.submit_query("Inspect GPU status, temperature, and VRAM"))

        btn_screen = QPushButton("👁️ Screen Scan")
        btn_screen.setObjectName("pillBtn")
        btn_screen.clicked.connect(lambda: self.submit_query("Inspect what is visible on my screen"))

        btn_apps = QPushButton("🖥️ Open Windows")
        btn_apps.setObjectName("pillBtn")
        btn_apps.clicked.connect(lambda: self.submit_query("List open windows and applications on my desktop"))

        btn_who = QPushButton("👤 Detect Persons")
        btn_who.setObjectName("pillBtn")
        btn_who.clicked.connect(lambda: self.submit_query("Scan through the camera and detect people in the room"))

        btn_journal = QPushButton("📓 Daily Journal")
        btn_journal.setObjectName("pillBtn")
        btn_journal.clicked.connect(lambda: self.submit_query("Log today's accomplishments into our Obsidian journal"))

        btn_pong = QPushButton("🎮 CyberPong AI")
        btn_pong.setObjectName("pillBtn")
        btn_pong.clicked.connect(self._launch_cyberpong)

        btn_remember = QPushButton("🧠 Remember Face")
        btn_remember.setObjectName("pillBtn")
        btn_remember.setToolTip("Enroll current face into biometric memory")
        btn_remember.clicked.connect(lambda: self.submit_query("Remember my face as Biruk, Commander"))

        btn_known = QPushButton("📋 Known Faces")
        btn_known.setObjectName("pillBtn")
        btn_known.setToolTip("List registered facial identities")
        btn_known.clicked.connect(lambda: self.submit_query("List all registered faces in memory"))

        grid.addWidget(btn_gpu, 0, 0)
        grid.addWidget(btn_screen, 0, 1)
        grid.addWidget(btn_apps, 1, 0)
        grid.addWidget(btn_who, 1, 1)
        grid.addWidget(btn_journal, 2, 0)
        grid.addWidget(btn_pong, 2, 1)
        grid.addWidget(btn_remember, 3, 0)
        grid.addWidget(btn_known, 3, 1)

        deck_layout.addLayout(grid)
        left_layout.addWidget(deck_card)

        content_splitter.addWidget(left_panel)

        # Right Column: Holographic Command & Chat Console
        right_panel = QFrame()
        right_panel.setObjectName("cardFrame")
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(18, 14, 18, 14)
        right_layout.setSpacing(10)

        # Console Header
        console_hdr = QHBoxLayout()
        c_title = QLabel("INTERACTIVE TACTICAL CONSOLE")
        c_title.setObjectName("sectionTitle")

        self.tool_indicator = QLabel("")
        self.tool_indicator.setObjectName("subText")
        self.tool_indicator.setStyleSheet(f"color: {COLORS['accent_amber']}; font-weight: bold;")

        console_hdr.addWidget(c_title)
        console_hdr.addStretch()
        console_hdr.addWidget(self.tool_indicator)
        right_layout.addLayout(console_hdr)

        # Chat History Browser
        self.chat_browser = QTextBrowser()
        self.chat_browser.setOpenExternalLinks(True)
        self._append_system_message("⚡ EZAN Mark-VII Online · Neural Core & RTX 4070 Acceleration Ready.")
        right_layout.addWidget(self.chat_browser)

        # Dynamic Audio Waveform Spectrum Bar
        self.wave_viz = AudioWaveVisualizer()
        right_layout.addWidget(self.wave_viz)

        # Input & Control Bar
        input_row = QHBoxLayout()
        input_row.setSpacing(8)

        self.input_field = QLineEdit()
        self.input_field.setPlaceholderText("Transmit command to EZAN... (e.g. 'check GPU', 'who is here', or press Esc to stop voice)")
        self.input_field.returnPressed.connect(self._on_send_clicked)

        # Prominent Instant Stop Voice Button in Input Bar
        self.input_stop_btn = QPushButton("🛑 Stop")
        self.input_stop_btn.setObjectName("stopVoiceBtn")
        self.input_stop_btn.setToolTip("Instantly stop voice output (Esc)")
        self.input_stop_btn.setEnabled(False)
        self.input_stop_btn.clicked.connect(self.stop_voice)

        self.send_btn = QPushButton("Transmit ➔")
        self.send_btn.setObjectName("primaryBtn")
        self.send_btn.clicked.connect(self._on_send_clicked)

        self.mic_btn = QPushButton("🎙️ Talk")
        self.mic_btn.clicked.connect(self._on_mic_clicked)

        input_row.addWidget(self.input_field)
        input_row.addWidget(self.input_stop_btn)
        input_row.addWidget(self.send_btn)
        input_row.addWidget(self.mic_btn)
        right_layout.addLayout(input_row)

        content_splitter.addWidget(right_panel)
        content_splitter.setStretchFactor(0, 4)
        content_splitter.setStretchFactor(1, 6)
        main_layout.addWidget(content_splitter)

    def _build_top_bar(self) -> QHBoxLayout:
        top_layout = QHBoxLayout()
        top_layout.setSpacing(12)

        # Branding & Status
        brand_box = QVBoxLayout()
        brand_box.setSpacing(2)

        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        title = QLabel("EZAN")
        title.setObjectName("headerTitle")
        status_orb = QLabel("● CORE ONLINE")
        status_orb.setObjectName("statusOrb")
        title_row.addWidget(title)
        title_row.addWidget(status_orb)
        title_row.addStretch()

        subtitle = QLabel("AUTONOMOUS LOCAL ASSISTANT · ARCH LINUX (WAYLAND) · NVIDIA CUDA")
        subtitle.setObjectName("subText")

        brand_box.addLayout(title_row)
        brand_box.addWidget(subtitle)
        top_layout.addLayout(brand_box)

        top_layout.addStretch()

        # Telemetry Pills
        self.gpu_badge = QLabel("GPU: RTX 4070 · --°C")
        self.gpu_badge.setObjectName("statValue")
        self.gpu_badge.setStyleSheet(
            f"color: {COLORS['accent_cyan']}; background: {COLORS['bg_card_alt']}; "
            f"padding: 6px 12px; border-radius: 9px; border: 1px solid {COLORS['border_subtle']}; font-size: 11px;"
        )

        self.ram_badge = QLabel("RAM: -- GB")
        self.ram_badge.setObjectName("statValue")
        self.ram_badge.setStyleSheet(
            f"color: {COLORS['accent_emerald']}; background: {COLORS['bg_card_alt']}; "
            f"padding: 6px 12px; border-radius: 9px; border: 1px solid {COLORS['border_subtle']}; font-size: 11px;"
        )

        self.llm_badge = QLabel(f"CORE: {LLM_MODEL}")
        self.llm_badge.setObjectName("statValue")
        self.llm_badge.setStyleSheet(
            f"color: {COLORS['accent_amber']}; background: {COLORS['bg_card_alt']}; "
            f"padding: 6px 12px; border-radius: 9px; border: 1px solid {COLORS['border_subtle']}; font-size: 11px;"
        )

        self.ctx_badge = QLabel("CTX: 0/6000 tok")
        self.ctx_badge.setObjectName("statValue")
        self.ctx_badge.setToolTip("Active conversation context token budget")
        self.ctx_badge.setStyleSheet(
            f"color: {COLORS['accent_cyan']}; background: {COLORS['bg_card_alt']}; "
            f"padding: 6px 12px; border-radius: 9px; border: 1px solid {COLORS['border_subtle']}; font-size: 11px;"
        )

        # Robotic Presence Indicator
        self.presence_badge = QLabel("● BIRUK: DETECTING...")
        self.presence_badge.setObjectName("statValue")
        self.presence_badge.setStyleSheet(
            f"color: {COLORS['text_muted']}; background: {COLORS['bg_card_alt']}; "
            f"padding: 6px 12px; border-radius: 9px; border: 1px solid {COLORS['border_subtle']}; font-size: 11px;"
        )

        top_layout.addWidget(self.presence_badge)
        top_layout.addWidget(self.gpu_badge)
        top_layout.addWidget(self.ram_badge)
        top_layout.addWidget(self.ctx_badge)
        top_layout.addWidget(self.llm_badge)

        # Ambient Hands-Free Robot Listening Mode
        self.ambient_btn = QPushButton("🤖 Ambient: OFF")
        self.ambient_btn.setObjectName("subActionBtn")
        self.ambient_btn.setToolTip("Toggle continuous hands-free voice mode (Hotkey: F3)")
        self.ambient_btn.clicked.connect(self._toggle_ambient_robot)
        top_layout.addWidget(self.ambient_btn)

        # Instant Master Stop Voice Button
        self.top_stop_voice_btn = QPushButton("🛑 STOP SPEECH")
        self.top_stop_voice_btn.setObjectName("stopVoiceBtn")
        self.top_stop_voice_btn.setToolTip("Instantly stop voice output (Hotkey: Esc)")
        self.top_stop_voice_btn.setEnabled(False)
        self.top_stop_voice_btn.clicked.connect(self.stop_voice)
        top_layout.addWidget(self.top_stop_voice_btn)

        # Voice output toggle
        self.voice_toggle_btn = QPushButton("🔊 Voice ON")
        self.voice_toggle_btn.clicked.connect(self._toggle_voice)
        top_layout.addWidget(self.voice_toggle_btn)

        # Sessions & Episodic Memory browser
        self.sessions_btn = QPushButton("🗂️ Sessions")
        self.sessions_btn.setObjectName("subActionBtn")
        self.sessions_btn.setToolTip("Browse saved sessions and episodic memories")
        self.sessions_btn.clicked.connect(self._open_sessions_dialog)
        top_layout.addWidget(self.sessions_btn)

        # New Session / Clear Chat button
        self.clear_btn = QPushButton("🆕 New Chat")
        self.clear_btn.setObjectName("subActionBtn")
        self.clear_btn.setToolTip("Checkpoint current session and start a new conversation")
        self.clear_btn.clicked.connect(self._clear_chat)
        top_layout.addWidget(self.clear_btn)

        return top_layout

    def _init_shortcuts(self):
        """Register global keyboard shortcuts."""
        # Escape key immediately interrupts and stops voice
        self.esc_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        self.esc_shortcut.activated.connect(self.stop_voice)

        # F2 key triggers Push-to-Talk voice recording
        self.mic_shortcut = QShortcut(QKeySequence(Qt.Key.Key_F2), self)
        self.mic_shortcut.activated.connect(self._on_mic_clicked)

        # F3 key toggles ambient hands-free robot listening
        self.ambient_shortcut = QShortcut(QKeySequence(Qt.Key.Key_F3), self)
        self.ambient_shortcut.activated.connect(self._toggle_ambient_robot)

    def stop_voice(self):
        """
        Immediately interrupt voice synthesis and halt audio playback.
        Can be triggered via button or Escape key.
        """
        self._active_worker_cancel.set()
        if self.mouth:
            self.mouth.stop()

        self.reactor.set_state("STOPPED")
        self.wave_viz.set_active(False)
        self.top_stop_voice_btn.setEnabled(False)
        self.input_stop_btn.setEnabled(False)
        self.voice_state_badge.setText("HALTED")
        self.voice_state_badge.setStyleSheet(f"color: {COLORS['accent_coral']}; font-weight: bold;")
        self.tool_indicator.setText("🛑 Voice Interrupted")

        # Smooth transition back to idle
        QTimer.singleShot(700, lambda: self._reset_voice_state())

    def _reset_voice_state(self):
        if not self.is_busy:
            self.reactor.set_state("IDLE")
            self.voice_state_badge.setText("READY")
            self.voice_state_badge.setStyleSheet(f"color: {COLORS['accent_cyan']}; font-weight: bold;")
            self.tool_indicator.setText("")

    def _init_telemetry_timer(self):
        """Update system metrics every 3 seconds."""
        self.telemetry_timer = QTimer(self)
        self.telemetry_timer.timeout.connect(self._update_telemetry)
        self.telemetry_timer.start(3000)
        self._update_telemetry()

    def _update_telemetry(self):
        try:
            status = self.tools.get_system_status()
            if "gpu" in status:
                g = status["gpu"]
                self.gpu_badge.setText(f"RTX 4070: {g['temperature_c']}°C · {g['memory_used_mb']}/{g['memory_total_mb']} MB")
            if "ram" in status:
                r = status["ram"]
                self.ram_badge.setText(f"RAM: {r['used_gb']}/{r['total_gb']} GB ({r['percent_used']}%)")
        except Exception:
            pass

    def _toggle_voice(self):
        self.voice_enabled = not self.voice_enabled
        if self.voice_enabled:
            self.voice_toggle_btn.setText("🔊 Voice ON")
            self.voice_toggle_btn.setStyleSheet("")
        else:
            if self.mouth:
                self.mouth.stop()
            self.voice_toggle_btn.setText("🔇 Voice MUTED")
            self.voice_toggle_btn.setStyleSheet(f"color: {COLORS['accent_coral']}; border-color: {COLORS['accent_coral']};")

    def _clear_chat(self):
        if self.is_busy:
            return
        new_id = self.brain.new_session()
        self.chat_history_html = ""
        self.current_assistant_text = ""
        self._append_system_message(f"⚡ Previous session saved. Started fresh session ({new_id}). Ready, sir.")
        self._update_context_badge()

    def _update_context_badge(self):
        """Refresh top bar context token meter."""
        if not self.ctx_badge:
            return
        stats = self.brain.get_token_stats()
        pct = stats["percent"]
        color = COLORS["accent_cyan"]
        if pct >= 88:
            color = COLORS["accent_coral"]
        elif pct >= 70:
            color = COLORS["accent_amber"]
        self.ctx_badge.setText(f"CTX: {stats['tokens']}/{stats['limit']} tok ({pct:.0f}%)")
        self.ctx_badge.setStyleSheet(
            f"color: {color}; background: {COLORS['bg_card_alt']}; "
            f"padding: 6px 12px; border-radius: 9px; border: 1px solid {COLORS['border_subtle']}; font-size: 11px;"
        )

    def _restore_session_to_ui(self):
        """Populate the chat log with restored conversation turns if a session was loaded."""
        if not self.brain.was_restored:
            return
        msgs = self.brain.get_display_messages()
        if not msgs:
            return

        stats = self.brain.get_token_stats()
        self._append_system_message(
            f"↺ Restored Session \"{html.escape(self.brain.session_title)}\" · "
            f"{stats['turns']} turn(s) · ~{stats['tokens']}/{stats['limit']} tokens"
        )
        for m in msgs:
            role = m["role"]
            content = m["content"]
            if role == "user":
                self._append_user_message(content)
            elif role == "assistant":
                formatted = format_markdown_to_html(content)
                self.chat_history_html += f"""
                <div style="margin: 12px 0px; text-align: left;">
                    <div style="display: inline-block; background-color: #0E1626; color: {COLORS['text_primary']}; padding: 12px 18px; border-radius: 14px 14px 14px 2px; max-width: 88%; border: 1px solid #1C2A44; border-left: 3px solid {COLORS['accent_cyan']};">
                        <div style="font-size: 10px; font-weight: 800; color: {COLORS['accent_cyan']}; letter-spacing: 1.5px; margin-bottom: 6px;">
                            EZAN // RESTORED MEMORY
                        </div>
                        <div style="font-size: 13px; line-height: 1.5;">{formatted}</div>
                    </div>
                </div>
                """
            elif role == "summary":
                self._append_system_message(f"🧠 {html.escape(content)}")
        self._render_chat()

    def _open_sessions_dialog(self):
        """Open a cyberpunk dialog to browse/resume past sessions and inspect episodic memory."""
        if self.is_busy:
            return

        dlg = QDialog(self)
        dlg.setWindowTitle("EZAN — Sessions & Episodic Memory")
        dlg.setMinimumSize(640, 460)
        dlg.setStyleSheet(MAIN_STYLESHEET)

        layout = QVBoxLayout(dlg)
        tabs = QTabWidget()
        tabs.setStyleSheet(
            f"QTabWidget::pane {{ border: 1px solid {COLORS['border_subtle']}; background: {COLORS['bg_surface']}; border-radius: 8px; }}"
            f"QTabBar::tab {{ background: {COLORS['bg_card']}; color: {COLORS['text_secondary']}; padding: 8px 16px; border: 1px solid {COLORS['border_subtle']}; border-top-left-radius: 8px; border-top-right-radius: 8px; }}"
            f"QTabBar::tab:selected {{ color: {COLORS['accent_cyan']}; border-bottom: 2px solid {COLORS['accent_cyan']}; }}"
        )

        # Tab 1: Saved Sessions
        sess_tab = QWidget()
        sess_layout = QVBoxLayout(sess_tab)
        sess_list = QListWidget()
        sess_list.setStyleSheet(
            f"QListWidget {{ background: {COLORS['bg_card']}; border: 1px solid {COLORS['border_subtle']}; border-radius: 8px; padding: 6px; }}"
            f"QListWidget::item {{ padding: 8px; border-bottom: 1px solid {COLORS['border_subtle']}; }}"
            f"QListWidget::item:selected {{ background: #14243D; color: {COLORS['accent_cyan']}; }}"
        )

        def populate_sessions():
            sess_list.clear()
            for s in self.session_memory.list_sessions(limit=30):
                ts = time.strftime("%Y-%m-%d %H:%M", time.localtime(s["updated_at"]))
                active = " [ACTIVE]" if s["session_id"] == self.brain.session_id else ""
                label = f"{s['title']}{active}\n{s['session_id']} · {s['turn_count']} turns · ~{s['token_estimate']} tok · {ts}"
                item = QListWidgetItem(label)
                item.setData(Qt.ItemDataRole.UserRole, s["session_id"])
                sess_list.addItem(item)

        populate_sessions()
        sess_layout.addWidget(sess_list)

        sess_btns = QHBoxLayout()
        resume_btn = QPushButton("▶ Resume Selected")
        resume_btn.setObjectName("primaryBtn")
        del_sess_btn = QPushButton("🗑️ Delete")
        del_sess_btn.setObjectName("stopVoiceBtn")

        def on_resume():
            item = sess_list.currentItem()
            if not item:
                return
            sid = item.data(Qt.ItemDataRole.UserRole)
            self.brain.finalize_session(record_summary=True)
            if self.brain.restore_session(sid):
                self.chat_history_html = ""
                self.current_assistant_text = ""
                self._restore_session_to_ui()
                self._update_context_badge()
                dlg.accept()

        def on_delete_session():
            item = sess_list.currentItem()
            if not item:
                return
            sid = item.data(Qt.ItemDataRole.UserRole)
            if sid == self.brain.session_id:
                self._clear_chat()
            self.session_memory.delete_session(sid)
            populate_sessions()

        resume_btn.clicked.connect(on_resume)
        del_sess_btn.clicked.connect(on_delete_session)
        sess_btns.addWidget(resume_btn)
        sess_btns.addWidget(del_sess_btn)
        sess_layout.addLayout(sess_btns)
        tabs.addTab(sess_tab, "Conversation Checkpoints")

        # Tab 2: Episodic Memory
        ep_tab = QWidget()
        ep_layout = QVBoxLayout(ep_tab)
        ep_list = QListWidget()
        ep_list.setStyleSheet(sess_list.styleSheet())

        def populate_episodes():
            ep_list.clear()
            for ep in self.session_memory.list_episodes(limit=40):
                ts = time.strftime("%Y-%m-%d %H:%M", time.localtime(ep["created_at"]))
                item = QListWidgetItem(f"[{ep['kind'].upper()}] {ep['content']}\n{ep['episode_id']} · {ts}")
                item.setData(Qt.ItemDataRole.UserRole, ep["episode_id"])
                ep_list.addItem(item)

        populate_episodes()
        ep_layout.addWidget(ep_list)

        ep_add_row = QHBoxLayout()
        ep_input = QLineEdit()
        ep_input.setPlaceholderText("Store a new episodic fact or preference...")
        ep_add_btn = QPushButton("+ Remember")
        ep_add_btn.setObjectName("primaryBtn")
        ep_del_btn = QPushButton("🗑️ Forget")
        ep_del_btn.setObjectName("subActionBtn")

        def on_add_ep():
            txt = ep_input.text().strip()
            if not txt:
                return
            self.session_memory.record_episode(content=txt, kind="fact", session_id=self.brain.session_id, importance=1.2)
            ep_input.clear()
            populate_episodes()

        def on_del_ep():
            item = ep_list.currentItem()
            if not item:
                return
            self.session_memory.forget_episode(item.data(Qt.ItemDataRole.UserRole))
            populate_episodes()

        ep_add_btn.clicked.connect(on_add_ep)
        ep_del_btn.clicked.connect(on_del_ep)
        ep_add_row.addWidget(ep_input)
        ep_add_row.addWidget(ep_add_btn)
        ep_add_row.addWidget(ep_del_btn)
        ep_layout.addLayout(ep_add_row)
        tabs.addTab(ep_tab, "Episodic Memory")

        layout.addWidget(tabs)
        dlg.exec()

    def _launch_cyberpong(self):
        self._append_system_message("🎮 Initializing CYBERPONG Arcade subsystem...")
        def run_pong():
            try:
                from games.cyber_pong import launch_game
                launch_game()
            except Exception as e:
                print(f"CyberPong error: {e}")
        t = threading.Thread(target=run_pong, daemon=True)
        t.start()

    def _on_mic_clicked(self):
        """Handle Push-to-Talk microphone recording via background thread."""
        if self.is_busy:
            return

        if self.ears is None:
            self.mic_btn.setText("Loading...")
            QApplication.processEvents()
            self.ears = JarvisEars()

        self.mic_btn.setText("Listening...")
        self.mic_btn.setObjectName("activeVoiceBtn")
        self.reactor.set_state("LISTENING")
        self.wave_viz.set_active(True, "EMERALD")
        self.voice_state_badge.setText("LISTENING")
        self.voice_state_badge.setStyleSheet(f"color: {COLORS['accent_emerald']}; font-weight: bold;")

        def listen_task():
            try:
                text = self.ears.listen_push_to_talk(max_duration=4.5)
                self.voice_signals.transcription_ready.emit(text)
            except Exception as e:
                self.voice_signals.error_occurred.emit(str(e))

        t = threading.Thread(target=listen_task, daemon=True)
        t.start()

    def _on_voice_transcribed(self, text: str):
        self.mic_btn.setText("🎙️ Talk")
        self.mic_btn.setObjectName("")
        self.reactor.set_state("IDLE")
        self.wave_viz.set_active(False)
        self.voice_state_badge.setText("READY")
        self.voice_state_badge.setStyleSheet(f"color: {COLORS['accent_cyan']}; font-weight: bold;")

        if text.strip():
            self.input_field.setText(text)
            self._on_send_clicked()
        else:
            self._append_system_message("[-] No speech detected. Speak closer to the microphone.")

    def _on_voice_error(self, err: str):
        self.mic_btn.setText("🎙️ Talk")
        self.mic_btn.setObjectName("")
        self.reactor.set_state("IDLE")
        self.wave_viz.set_active(False)
        self.voice_state_badge.setText("READY")
        self._append_system_message(f"[-] Microphone error: {err}")

    def _on_send_clicked(self):
        text = self.input_field.text().strip()
        if not text or self.is_busy:
            return
        self.input_field.clear()
        self.submit_query(text)

    def submit_query(self, prompt: str):
        """Execute LLM query in pure Python background thread with streaming TTS."""
        if self.is_busy:
            return

        self.is_busy = True
        self._active_worker_cancel.clear()
        self._append_user_message(prompt)

        # 1. Query RAG vector store & Episodic Memory for relevant context
        context_chunks = []
        episodic_memories = []
        try:
            context_chunks = self.memory.query(prompt)
            if context_chunks:
                self._append_rag_badge(len(context_chunks))
        except Exception as e:
            print(f"[-] RAG query notice: {e}")

        try:
            episodic_memories = self.session_memory.recall_episodes(prompt)
            if episodic_memories:
                self._append_episodic_badge(len(episodic_memories))
        except Exception as e:
            print(f"[-] Episodic recall notice: {e}")

        augmented_prompt = self.brain.build_prompt_with_context(
            prompt, context_chunks, episodic_memories=episodic_memories
        )

        self.input_field.setEnabled(False)
        self.send_btn.setEnabled(False)
        self.top_stop_voice_btn.setEnabled(True)
        self.input_stop_btn.setEnabled(True)
        self.current_assistant_text = ""

        mouth_to_use = self.mouth if self.voice_enabled else None
        if mouth_to_use:
            mouth_to_use.reset_interrupt()

        def worker_task():
            self.agent_signals.state_changed.emit("THINKING")

            def on_tool(tool_name: str, args: Dict[str, Any]):
                self.agent_signals.state_changed.emit("THINKING")
                self.agent_signals.tool_executed.emit(tool_name, args, "RUNNING")

            try:
                token_stream = self.brain.stream_response(
                    augmented_prompt,
                    on_tool_call=on_tool,
                    user_display_text=prompt,
                )

                self.agent_signals.state_changed.emit("SPEAKING")
                if mouth_to_use and mouth_to_use.voice:
                    for token in mouth_to_use.speak_stream(token_stream):
                        if self._active_worker_cancel.is_set():
                            break
                        self.agent_signals.token_received.emit(token)
                    mouth_to_use.wait_until_done()
                else:
                    for token in token_stream:
                        if self._active_worker_cancel.is_set():
                            break
                        self.agent_signals.token_received.emit(token)

            except Exception as e:
                self.agent_signals.token_received.emit(f"\n[System Error: {e}]")
            finally:
                self.agent_signals.state_changed.emit("IDLE")
                self.agent_signals.finished_response.emit()

        t = threading.Thread(target=worker_task, daemon=True)
        t.start()

    def _on_state_changed(self, state: str):
        self.reactor.set_state(state)
        if state == "SPEAKING":
            self.wave_viz.set_active(True, "CYAN")
            self.voice_state_badge.setText("VOCALIZING")
            self.voice_state_badge.setStyleSheet(f"color: {COLORS['accent_cyan']}; font-weight: bold;")
            self.top_stop_voice_btn.setEnabled(True)
            self.input_stop_btn.setEnabled(True)
        elif state == "THINKING":
            self.wave_viz.set_active(True, "CORAL")
            self.voice_state_badge.setText("PROCESSING")
            self.voice_state_badge.setStyleSheet(f"color: {COLORS['accent_amber']}; font-weight: bold;")
        elif state == "LISTENING":
            self.wave_viz.set_active(True, "EMERALD")
            self.voice_state_badge.setText("LISTENING")
            self.voice_state_badge.setStyleSheet(f"color: {COLORS['accent_emerald']}; font-weight: bold;")
        elif state == "IDLE":
            self.wave_viz.set_active(False)
            self.voice_state_badge.setText("READY")
            self.voice_state_badge.setStyleSheet(f"color: {COLORS['accent_cyan']}; font-weight: bold;")
            self.top_stop_voice_btn.setEnabled(False)
            self.input_stop_btn.setEnabled(False)

    def _on_token_received(self, token: str):
        self.current_assistant_text += token
        self._render_chat()

    def _on_tool_executed(self, tool_name: str, args: dict, status: str):
        arg_str = json.dumps(args)
        if len(arg_str) > 55:
            arg_str = arg_str[:52] + "..."
        self.tool_indicator.setText(f"⚡ EXECUTING: {tool_name}({arg_str})")
        self._append_tool_badge(tool_name, args)

    def _on_response_finished(self):
        self.tool_indicator.setText("")
        if self.current_assistant_text:
            formatted = format_markdown_to_html(self.current_assistant_text)
            self.chat_history_html += f"""
            <div style="margin: 12px 0px; text-align: left;">
                <div style="display: inline-block; background-color: #0E1626; color: {COLORS['text_primary']}; padding: 12px 18px; border-radius: 14px 14px 14px 2px; max-width: 88%; border: 1px solid #1C2A44; border-left: 3px solid {COLORS['accent_cyan']};">
                    <div style="font-size: 10px; font-weight: 800; color: {COLORS['accent_cyan']}; letter-spacing: 1.5px; margin-bottom: 6px;">
                        EZAN // AI COGNITIVE CORE
                    </div>
                    <div style="font-size: 13px; line-height: 1.5;">{formatted}</div>
                </div>
            </div>
            """
            self.current_assistant_text = ""
            self._render_chat()

        self.is_busy = False
        self.input_field.setEnabled(True)
        self.send_btn.setEnabled(True)
        self.top_stop_voice_btn.setEnabled(False)
        self.input_stop_btn.setEnabled(False)
        self._update_context_badge()
        self.input_field.setFocus()

    def _render_chat(self):
        """Render persistent history plus active in-flight response without flickering."""
        active_html = ""
        if self.current_assistant_text:
            formatted = format_markdown_to_html(self.current_assistant_text)
            active_html = f"""
            <div style="margin: 12px 0px; text-align: left;">
                <div style="display: inline-block; background-color: #0E1626; color: {COLORS['text_primary']}; padding: 12px 18px; border-radius: 14px 14px 14px 2px; max-width: 88%; border: 1px solid #1C2A44; border-left: 3px solid {COLORS['accent_cyan']};">
                    <div style="font-size: 10px; font-weight: 800; color: {COLORS['accent_cyan']}; letter-spacing: 1.5px; margin-bottom: 6px;">
                        EZAN // STREAMING RESPONSE...
                    </div>
                    <div style="font-size: 13px; line-height: 1.5;">{formatted}</div>
                </div>
            </div>
            """

        self.chat_browser.setHtml(self.chat_history_html + active_html)
        sb = self.chat_browser.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _append_user_message(self, text: str):
        formatted = format_markdown_to_html(text)
        self.chat_history_html += f"""
        <div style="margin: 10px 0px; text-align: right;">
            <div style="display: inline-block; background-color: #141E33; color: {COLORS['text_primary']}; padding: 12px 18px; border-radius: 14px 14px 2px 14px; max-width: 82%; border: 1px solid #223455; text-align: left;">
                <div style="font-size: 10px; font-weight: 800; color: {COLORS['accent_emerald']}; letter-spacing: 1.5px; margin-bottom: 4px;">
                    BIRUK // COMMANDER
                </div>
                <div style="font-size: 13px; line-height: 1.45;">{formatted}</div>
            </div>
        </div>
        """
        self._render_chat()

    def _append_rag_badge(self, count: int):
        self.chat_history_html += f"""
        <div style="margin: 4px 0px; text-align: left;">
            <div style="display: inline-block; background-color: #0A1C28; color: {COLORS['accent_cyan']}; padding: 4px 10px; border-radius: 6px; border: 1px solid #104060; font-size: 10px; font-weight: bold;">
                📚 RAG RETRIEVAL: {count} relevant knowledge chunk(s) injected from memory
            </div>
        </div>
        """
        self._render_chat()

    def _append_episodic_badge(self, count: int):
        self.chat_history_html += f"""
        <div style="margin: 4px 0px; text-align: left;">
            <div style="display: inline-block; background-color: #161229; color: #A78BFA; padding: 4px 10px; border-radius: 6px; border: 1px solid #3B2D6E; font-size: 10px; font-weight: bold;">
                🧠 EPISODIC MEMORY: {count} relevant past memory(ies) recalled
            </div>
        </div>
        """
        self._render_chat()

    def _append_tool_badge(self, tool_name: str, args: dict):
        clean_args = html.escape(json.dumps(args))
        self.chat_history_html += f"""
        <div style="margin: 6px 0px; text-align: left;">
            <div style="display: inline-block; background-color: #1C1605; color: {COLORS['accent_amber']}; padding: 5px 12px; border-radius: 8px; border: 1px solid #634C08; font-size: 11px;">
                ⚡ <b>TOOL INVOKED:</b> {tool_name} <span style="color: #F1F5F9; font-family: monospace;">{clean_args}</span>
            </div>
        </div>
        """
        self._render_chat()

    def _append_system_message(self, text: str):
        self.chat_history_html += f"""
        <div style="margin: 8px 0px; text-align: center;">
            <span style="color: {COLORS['text_muted']}; font-size: 11px; font-style: italic; letter-spacing: 0.5px;">
                {text}
            </span>
        </div>
        """
        self._render_chat()

    def _on_camera_detections(self, detections: list):
        """Pass live vision detections to the autonomous robot observer daemon."""
        if hasattr(self, "robot") and self.robot:
            self.robot.process_vision_frame(detections)

    def _on_robot_presence_changed(self, state: str):
        """Update top bar presence status pill when Biruk arrives or departs."""
        def update_ui():
            if not self.presence_badge:
                return
            if state == "PRESENT":
                self.presence_badge.setText("● BIRUK: IN-VIEW")
                self.presence_badge.setStyleSheet(
                    f"color: {COLORS['accent_emerald']}; background: {COLORS['bg_card_alt']}; "
                    f"padding: 6px 12px; border-radius: 9px; border: 1px solid {COLORS['accent_emerald']}; font-size: 11px; font-weight: bold;"
                )
            else:
                self.presence_badge.setText("● BIRUK: AWAY")
                self.presence_badge.setStyleSheet(
                    f"color: {COLORS['text_muted']}; background: {COLORS['bg_card_alt']}; "
                    f"padding: 6px 12px; border-radius: 9px; border: 1px solid {COLORS['border_subtle']}; font-size: 11px;"
                )
        QTimer.singleShot(0, update_ui)

    def _on_robot_remark_spoken(self, text: str):
        """Display proactive intelligent robot remark in the tactical console."""
        def update_chat():
            formatted = format_markdown_to_html(text)
            self.chat_history_html += f"""
            <div style="margin: 10px 0px; text-align: left;">
                <div style="display: inline-block; background-color: #0E1626; color: {COLORS['text_primary']}; padding: 12px 18px; border-radius: 14px 14px 14px 2px; max-width: 88%; border: 1px solid #1C2A44; border-left: 3px solid #9D8CFF;">
                    <div style="font-size: 10px; font-weight: 800; color: #9D8CFF; letter-spacing: 1.5px; margin-bottom: 6px;">
                        🤖 EZAN // AUTONOMOUS ROBOTIC OBSERVATION
                    </div>
                    <div style="font-size: 13px; line-height: 1.5;">{formatted}</div>
                </div>
            </div>
            """
            self._render_chat()
        QTimer.singleShot(0, update_chat)

    def _toggle_ambient_robot(self):
        """Toggle hands-free ambient continuous voice listening mode (F3)."""
        self.ambient_robot_active = not self.ambient_robot_active
        if self.ambient_robot_active:
            self.ambient_cancel_event.clear()
            self.ambient_btn.setText("🤖 Ambient: ON")
            self.ambient_btn.setStyleSheet(
                f"border-color: {COLORS['accent_emerald']}; color: {COLORS['accent_emerald']}; font-weight: bold;"
            )
            self._append_system_message("🤖 Ambient Hands-Free Robot Mode ACTIVATED. Listening continuously for commands...")
            self._start_ambient_listener()
        else:
            self.ambient_cancel_event.set()
            self.ambient_btn.setText("🤖 Ambient: OFF")
            self.ambient_btn.setStyleSheet("")
            self._append_system_message("🤖 Ambient Hands-Free Robot Mode SUSPENDED.")

    def _start_ambient_listener(self):
        """Background thread executing continuous hands-free VAD speech listening."""
        def ambient_worker():
            if self.ears is None:
                try:
                    self.ears = JarvisEars()
                except Exception as e:
                    print(f"[-] Ambient mode: failed to load ears: {e}")
                    return

            while self.ambient_robot_active and not self.ambient_cancel_event.is_set():
                if self.is_busy or (self.mouth and self.mouth.is_speaking):
                    time.sleep(0.4)
                    continue

                try:
                    text = self.ears.listen_continuous(energy_threshold=0.018, silence_timeout=1.1, max_duration=8.0)
                    if text and text.strip() and self.ambient_robot_active and not self.ambient_cancel_event.is_set():
                        clean_text = text.strip()
                        QTimer.singleShot(0, lambda t=clean_text: self.submit_query(t))
                        time.sleep(1.2)
                except Exception as e:
                    time.sleep(0.8)

        t = threading.Thread(target=ambient_worker, daemon=True)
        t.start()

    def closeEvent(self, event):
        """Clean shutdown of background threads, session checkpoints, robotic daemons, and cameras."""
        if hasattr(self, "brain") and self.brain:
            try:
                self.brain.finalize_session(record_summary=True)
            except Exception:
                pass
        if hasattr(self, "session_memory") and self.session_memory:
            try:
                self.session_memory.close()
            except Exception:
                pass
        if hasattr(self, "robot") and self.robot:
            self.robot.stop()
        self.ambient_robot_active = False
        self.ambient_cancel_event.set()
        if self.mouth:
            self.mouth.stop()
        if self.camera_card:
            self.camera_card.stop_feed()
        event.accept()


def run_app():
    # Safety exception hook so unhandled bugs are logged cleanly
    def exception_hook(exctype, value, tb):
        err_msg = "".join(traceback.format_exception(exctype, value, tb))
        print(f"[FATAL GUI ERROR]\n{err_msg}", file=sys.stderr)
        log_file = BASE_DIR / "data" / "gui_crash.log"
        try:
            with open(log_file, "a") as f:
                f.write(f"\n--- {time.ctime()} ---\n{err_msg}\n")
        except Exception:
            pass

    sys.excepthook = exception_hook

    app = QApplication(sys.argv)
    window = JarvisMainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    run_app()
