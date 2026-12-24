"""
JARVIS Qt Quick / QML Holographic Cockpit Entry Point.
"""

import os
import sys
import time
import traceback
from pathlib import Path

# Prevent Hyprland's QT_QUICK_CONTROLS_STYLE override from breaking QtQuick.Controls
os.environ["QT_QUICK_CONTROLS_STYLE"] = "Basic"

from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QGuiApplication, QIcon
from PyQt6.QtQml import QQmlApplicationEngine

from config import BASE_DIR
from gui.qml_bridge import CameraImageProvider, JarvisQmlBridge


def run_qml_app():
    """Launch the GPU-accelerated Qt Quick Holographic Cockpit HUD."""
    def exception_hook(exctype, value, tb):
        err_msg = "".join(traceback.format_exception(exctype, value, tb))
        print(f"[FATAL QML GUI ERROR]\n{err_msg}", file=sys.stderr)
        log_file = BASE_DIR / "data" / "gui_crash.log"
        try:
            with open(log_file, "a", encoding="utf-8") as f:
                f.write(f"\n--- {time.ctime()} ---\n{err_msg}\n")
        except Exception:
            pass

    sys.excepthook = exception_hook

    app = QGuiApplication(sys.argv)
    icon_path = BASE_DIR / "gui" / "assets" / "jarvis.png"
    if icon_path.is_file():
        app.setWindowIcon(QIcon(str(icon_path)))

    engine = QQmlApplicationEngine()
    image_provider = CameraImageProvider()
    engine.addImageProvider("camera", image_provider)

    bridge = JarvisQmlBridge(image_provider=image_provider, start_camera=True)
    engine.rootContext().setContextProperty("jarvisBridge", bridge)

    qml_file = Path(__file__).resolve().parent / "qml" / "MainHud.qml"
    engine.load(QUrl.fromLocalFile(str(qml_file)))

    if not engine.rootObjects():
        print("[-] Failed to load QML HUD root objects.", file=sys.stderr)
        bridge.shutdown()
        sys.exit(1)

    app.aboutToQuit.connect(bridge.shutdown)
    sys.exit(app.exec())


if __name__ == "__main__":
    run_qml_app()
