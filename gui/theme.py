"""
JARVIS HUD Theme & Stylesheet
Iron Man / Cyberpunk Holographic HUD aesthetic with frosted glassmorphism,
glowing neon borders, high-tech telemetry cards, and futuristic controls.
"""

COLORS = {
    "bg_dark": "#070A12",
    "bg_surface": "#0B101D",
    "bg_card": "#0F1626",
    "bg_card_alt": "#141E33",
    "bg_card_glow": "#102038",
    "border_subtle": "#1C2A44",
    "border_cyan": "#00F0FF",
    "border_cyan_alpha": "rgba(0, 240, 255, 0.35)",
    "accent_cyan": "#00F0FF",
    "accent_blue": "#0077FE",
    "accent_emerald": "#00FFA3",
    "accent_amber": "#FFB800",
    "accent_coral": "#FF3366",
    "accent_crimson": "#FF1744",
    "text_primary": "#F8FAFC",
    "text_secondary": "#94A3B8",
    "text_muted": "#64748B",
    "glow_cyan": "rgba(0, 240, 255, 0.18)",
    "glow_crimson": "rgba(255, 23, 68, 0.28)",
}

MAIN_STYLESHEET = f"""
QMainWindow {{
    background-color: {COLORS['bg_dark']};
}}

QWidget {{
    color: {COLORS['text_primary']};
    font-family: 'JetBrains Mono', 'Fira Code', 'Adwaita Sans', 'Noto Sans', sans-serif;
    font-size: 13px;
}}

/* Frosted Glass Panels and Cards */
QFrame#cardFrame {{
    background-color: {COLORS['bg_card']};
    border: 1px solid {COLORS['border_subtle']};
    border-radius: 14px;
}}

QFrame#cardFrameHighlight {{
    background-color: {COLORS['bg_card']};
    border: 1px solid {COLORS['accent_cyan']};
    border-radius: 14px;
}}

QFrame#telemetryPill {{
    background-color: {COLORS['bg_card_alt']};
    border: 1px solid {COLORS['border_subtle']};
    border-radius: 10px;
    padding: 4px 12px;
}}

/* Typography */
QLabel#headerTitle {{
    font-size: 22px;
    font-weight: 800;
    color: {COLORS['accent_cyan']};
    letter-spacing: 3px;
}}

QLabel#subText {{
    font-size: 11px;
    color: {COLORS['text_muted']};
    letter-spacing: 1px;
}}

QLabel#sectionTitle {{
    font-size: 11px;
    font-weight: 800;
    color: {COLORS['accent_cyan']};
    text-transform: uppercase;
    letter-spacing: 2px;
}}

QLabel#statValue {{
    font-size: 13px;
    font-weight: 700;
    color: {COLORS['text_primary']};
    letter-spacing: 0.5px;
}}

QLabel#statusOrb {{
    font-size: 12px;
    font-weight: bold;
    color: {COLORS['accent_emerald']};
}}

/* Input Box */
QLineEdit {{
    background-color: {COLORS['bg_surface']};
    border: 1px solid {COLORS['border_subtle']};
    border-radius: 10px;
    padding: 10px 16px;
    color: {COLORS['text_primary']};
    font-size: 13px;
    selection-background-color: {COLORS['accent_blue']};
}}

QLineEdit:focus {{
    border: 1px solid {COLORS['accent_cyan']};
    background-color: {COLORS['bg_card_alt']};
}}

/* Push Buttons */
QPushButton {{
    background-color: {COLORS['bg_card_alt']};
    border: 1px solid {COLORS['border_subtle']};
    border-radius: 9px;
    padding: 8px 16px;
    color: {COLORS['text_primary']};
    font-weight: 700;
    font-size: 12px;
    letter-spacing: 0.5px;
}}

QPushButton:hover {{
    background-color: #1A2844;
    border: 1px solid {COLORS['accent_cyan']};
    color: {COLORS['accent_cyan']};
}}

QPushButton:pressed {{
    background-color: #0E1728;
}}

/* Transmit / Primary Action Button */
QPushButton#primaryBtn {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #005080, stop:1 #0077FE);
    border: 1px solid {COLORS['accent_cyan']};
    color: #FFFFFF;
    font-weight: 800;
    border-radius: 9px;
}}

QPushButton#primaryBtn:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0066A6, stop:1 #0099FF);
    border: 1px solid #70F3FF;
}}

QPushButton#primaryBtn:pressed {{
    background: #003C60;
}}

/* Instant Stop Voice Button */
QPushButton#stopVoiceBtn {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #800A1F, stop:1 #C41235);
    border: 1px solid {COLORS['accent_coral']};
    color: #FFFFFF;
    font-weight: 800;
    font-size: 11px;
    letter-spacing: 1px;
    border-radius: 9px;
    padding: 7px 14px;
}}

QPushButton#stopVoiceBtn:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #A80D29, stop:1 #E61740);
    border: 1px solid #FFA0B0;
}}

QPushButton#stopVoiceBtn:pressed {{
    background: #600717;
}}

/* Active Microphone Listening State */
QPushButton#activeVoiceBtn {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #004D34, stop:1 #00875A);
    border: 1px solid {COLORS['accent_emerald']};
    color: #FFFFFF;
    font-weight: 800;
}}

/* Cyber Tactical Preset Chips */
QPushButton#pillBtn {{
    background-color: {COLORS['bg_card_alt']};
    border: 1px solid {COLORS['border_subtle']};
    border-radius: 12px;
    padding: 8px 12px;
    font-size: 11px;
    font-weight: 600;
    color: {COLORS['text_secondary']};
    text-align: left;
}}

QPushButton#pillBtn:hover {{
    background-color: #18253D;
    border-color: {COLORS['accent_cyan']};
    color: {COLORS['accent_cyan']};
}}

/* Secondary HUD Action Buttons */
QPushButton#subActionBtn {{
    background-color: transparent;
    border: 1px solid {COLORS['border_subtle']};
    border-radius: 8px;
    padding: 6px 12px;
    font-size: 11px;
    color: {COLORS['text_secondary']};
}}

QPushButton#subActionBtn:hover {{
    border-color: {COLORS['text_primary']};
    color: {COLORS['text_primary']};
}}

/* Scroll Area & Custom Neon Scrollbar */
QScrollArea {{
    border: none;
    background-color: transparent;
}}

QScrollBar:vertical {{
    background-color: {COLORS['bg_dark']};
    width: 6px;
    margin: 0px;
    border-radius: 3px;
}}

QScrollBar::handle:vertical {{
    background-color: #243555;
    min-height: 24px;
    border-radius: 3px;
}}

QScrollBar::handle:vertical:hover {{
    background-color: {COLORS['accent_cyan']};
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}

/* Chat Text Browser */
QTextBrowser {{
    background-color: transparent;
    border: none;
    color: {COLORS['text_primary']};
    font-size: 13px;
}}

/* Splitter */
QSplitter::handle {{
    background-color: {COLORS['border_subtle']};
    border-radius: 2px;
}}

QSplitter::handle:hover {{
    background-color: {COLORS['accent_cyan']};
}}
"""
