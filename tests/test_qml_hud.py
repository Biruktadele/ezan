"""
Offscreen Verification Tests for the JARVIS Qt Quick / QML Holographic HUD.
"""

import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["QT_QUICK_CONTROLS_STYLE"] = "Basic"

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QGuiApplication, QImage
from PyQt6.QtQml import QQmlApplicationEngine

from gui.qml_bridge import CameraImageProvider, ChatListModel, DictListModel, JarvisQmlBridge


class TestQmlHud(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._app = QGuiApplication.instance() or QGuiApplication([])

    def test_chat_and_dict_models(self):
        chat = ChatListModel()
        chat.append_message("user", "BIRUK", "Hello JARVIS")
        chat.update_last_assistant_stream("Hello")
        chat.update_last_assistant_stream("Hello, sir.")
        self.assertEqual(chat.rowCount(), 2)
        chat.finalize_last_stream("Hello, sir.")
        idx = chat.index(1, 0)
        self.assertEqual(chat.data(idx, ChatListModel.RoleRole), "assistant")
        self.assertEqual(chat.data(idx, ChatListModel.TextRole), "Hello, sir.")

        dmodel = DictListModel()
        dmodel.set_items([{"id": "s1", "title": "Test", "subtitle": "Sub", "active": True}])
        self.assertEqual(dmodel.rowCount(), 1)
        self.assertEqual(dmodel.data(dmodel.index(0, 0), DictListModel.IdRole), "s1")

    def test_main_hud_qml_loads_cleanly_offscreen(self):
        engine = QQmlApplicationEngine()
        warnings = []
        engine.warnings.connect(lambda errs: warnings.extend([e.toString() for e in errs]))

        prov = CameraImageProvider()
        test_img = QImage(64, 48, QImage.Format.Format_RGB888)
        prov.update_image(test_img)
        ret_img, ret_size = prov.requestImage("0", None)
        self.assertEqual(ret_size.width(), 64)

        engine.addImageProvider("camera", prov)
        bridge = JarvisQmlBridge(image_provider=prov, start_camera=False)
        engine.rootContext().setContextProperty("jarvisBridge", bridge)

        qml_path = ROOT_DIR / "gui" / "qml" / "MainHud.qml"
        engine.load(QUrl.fromLocalFile(str(qml_path)))

        try:
            self.assertEqual(len(engine.rootObjects()), 1, f"QML failed to load: {warnings}")
            self.assertEqual(warnings, [], f"Unexpected QML warnings: {warnings}")
        finally:
            bridge.shutdown()


if __name__ == "__main__":
    unittest.main()
