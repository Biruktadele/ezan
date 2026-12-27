"""Unit & real FFmpeg integration tests for EZAN's VideoEditor module."""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from core.tools import JarvisTools
from core.video_editor import (
    VideoEditor,
    _format_srt_time,
    _validate_timestamp,
    build_atempo_filter,
)


class TestVideoEditor(unittest.TestCase):
    def test_helpers_and_validation(self):
        self.assertEqual(_format_srt_time(3661.25), "01:01:01,250")
        self.assertEqual(_validate_timestamp("12.5"), "12.5")
        self.assertEqual(_validate_timestamp("00:01:15"), "00:01:15")
        with self.assertRaises(ValueError):
            _validate_timestamp("bad; rm -rf /")
        self.assertEqual(build_atempo_filter(2.0), "atempo=2.000")
        self.assertIn("atempo=2.000,atempo=2.000", build_atempo_filter(4.0))
        self.assertIn("atempo=0.500,atempo=0.500", build_atempo_filter(0.25))

    def test_blocks_sensitive_and_bad_extensions(self):
        with tempfile.TemporaryDirectory() as tmp:
            ed = VideoEditor(base_dir=Path(tmp))
            res = ed.execute_action("info", "/etc/passwd")
            self.assertIn("[ERROR]", res)
            bad = Path(tmp) / "note.txt"
            bad.write_text("hi")
            self.assertIn("[ERROR]", ed.execute_action("info", str(bad)))

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "ffmpeg not available")
    def test_real_ffmpeg_end_to_end_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            src = tmp_dir / "sample.mp4"
            # Generate a 2-second 640x360 test clip with sine wave audio
            subprocess.run(
                [
                    "ffmpeg", "-y",
                    "-f", "lavfi", "-i", "testsrc=duration=2:size=640x360:rate=24",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                    "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac",
                    str(src),
                ],
                check=True,
                capture_output=True,
            )

            ed = VideoEditor(
                base_dir=tmp_dir,
                transcriber=lambda _wav: [(0.0, 1.5, "Hello from EZAN")],
            )

            # 1. info
            info = ed.probe(str(src))
            self.assertEqual(info["video"]["width"], 640)
            self.assertEqual(info["video"]["height"], 360)
            self.assertGreater(info["duration_sec"], 1.5)

            # 2. trim (prevent overwrite)
            self.assertIn("[ERROR]", ed.execute_action("trim", str(src), output_path=str(src), start="0", end="1"))
            trimmed = ed.trim(str(src), start="0", end="1", reencode=True)
            self.assertTrue(trimmed.exists())

            # 3. resize vertical (9:16)
            vert = ed.resize(str(src), preset="vertical")
            v_info = ed.probe(str(vert))
            self.assertEqual((v_info["video"]["width"], v_info["video"]["height"]), (1080, 1920))

            # 4. extract audio (wav)
            wav = ed.extract_audio(str(src), audio_format="wav")
            self.assertTrue(wav.exists())
            self.assertGreater(wav.stat().st_size, 1000)

            # 5. concat
            merged = ed.concat(str(trimmed), [str(trimmed)])
            self.assertTrue(merged.exists())
            self.assertGreater(ed.probe(str(merged))["duration_sec"], 1.5)

            # 6. compress
            comp = ed.compress(str(src), crf=32)
            self.assertTrue(comp.exists())

            # 7. speed
            fast = ed.change_speed(str(src), speed=2.0)
            self.assertTrue(fast.exists())
            self.assertLess(ed.probe(str(fast))["duration_sec"], 1.3)

            # 8. caption (SRT + libass burn-in)
            cap = ed.caption(str(src), burn_in=True)
            self.assertEqual(cap["segments"], 1)
            self.assertTrue(Path(cap["srt_path"]).exists())
            self.assertIn("Hello from EZAN", Path(cap["srt_path"]).read_text(encoding="utf-8"))
            self.assertTrue(Path(cap["video_path"]).exists())

            # 9. Dispatch via JarvisTools
            tools = JarvisTools(workspace_dir=tmp_dir)
            out = tools.execute("video_edit", {"action": "info", "input_path": str(src)})
            self.assertIn("duration_sec", out)


if __name__ == "__main__":
    unittest.main()
