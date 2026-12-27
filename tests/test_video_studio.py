"""Unit tests for EZAN's Option C Hybrid AI Video Studio."""

import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

from core.tools import AVAILABLE_TOOLS, JarvisTools
from core.video_studio import EditClip, CaptionItem, EditPlan, VideoStudio, build_kdenlive_xml


class TestVideoStudio(unittest.TestCase):
    def test_kdenlive_xml_generation_is_valid_mlt(self):
        with tempfile.TemporaryDirectory() as tmp:
            plan = EditPlan(
                plan_id="plan_demo",
                title="ASTU Connect Launch",
                template_id="viral_reel",
                source_video="/tmp/demo.mp4",
                headline="Now Live!",
                duration_sec=12.0,
                clips=[EditClip(start_sec=0.0, end_sec=6.0, label="hook"), EditClip(start_sec=6.0, end_sec=12.0, label="cta")],
                captions=[CaptionItem(start_sec=0.0, end_sec=3.0, text="Welcome to ASTU Connect")],
            )
            out = Path(tmp) / "demo.kdenlive"
            build_kdenlive_xml(plan, out)
            self.assertTrue(out.is_file())
            root = ET.parse(out).getroot()
            self.assertEqual(root.tag, "mlt")
            prof = root.find("profile")
            self.assertEqual(prof.attrib["width"], "1080")
            self.assertEqual(prof.attrib["height"], "1920")
            self.assertEqual(len(root.findall(".//playlist[@id='playlist_video_1']/entry")), 2)

    def test_asset_manifest_and_secret_blocking(self):
        with tempfile.TemporaryDirectory() as tmp:
            tp = Path(tmp)
            studio = VideoStudio(base_dir=tp, data_dir=tp / "studio", remotion_dir=tp / "remotion")
            env_file = tp / ".env"
            env_file.write_text("SECRET=1", encoding="utf-8")
            self.assertIn("[BLOCKED]", studio.execute("add_asset", input_path=str(env_file), asset_type="sfx"))

            sfx = tp / "whoosh.wav"
            sfx.write_bytes(b"RIFF" + b"0" * 64)
            res = studio.execute("add_asset", input_path=str(sfx), asset_type="sfx", mood="energetic", tags="transition,fast")
            self.assertIn("[SUCCESS]", res)
            self.assertIn("whoosh.wav", studio.execute("list_assets", asset_type="sfx", mood="energetic"))

    def test_plan_edit_filters_hallucinated_assets_and_syncs_remotion(self):
        with tempfile.TemporaryDirectory() as tmp:
            tp = Path(tmp)
            rem_src = tp / "remotion" / "src"
            rem_src.mkdir(parents=True)
            studio = VideoStudio(base_dir=tp, data_dir=tp / "studio", remotion_dir=tp / "remotion")

            fake_llm_plan = {
                "title": "Demo Reel",
                "template_id": "promo_card",
                "headline": "EZAN AI v2",
                "subheadline": "Local Commander",
                "cta_text": "Try Now",
                "duration_sec": 10.0,
                "clips": [],
                "captions": [{"start_sec": 0.0, "end_sec": 4.0, "text": "Meet EZAN AI"}],
                "sfx_cues": [{"at_sec": 1.0, "asset_id": "hallucinated_sfx_999", "note": "boom"}],
                "music_asset_id": "fake_music",
                "rationale": "Clean vertical promo card.",
            }
            with patch.object(studio, "_call_gemini_planner", return_value=fake_llm_plan):
                out = studio.execute("plan_edit", goal="Make a launch promo", template_id="promo_card")
                self.assertIn("[SUCCESS]", out)

            active_plan = rem_src / "active_plan.json"
            self.assertTrue(active_plan.is_file())
            parsed = json.loads(active_plan.read_text(encoding="utf-8"))
            self.assertEqual(parsed["sfx_cues"], [])
            self.assertEqual(parsed["music_asset_id"], "")
            self.assertEqual(parsed["template_id"], "promo_card")

            # Build Kdenlive XML from latest plan
            kden = studio.execute("build_kdenlive")
            self.assertIn("[SUCCESS]", kden)

    def test_image_only_and_mixed_storyboard_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            tp = Path(tmp)
            img1 = tp / "shot1.png"
            img2 = tp / "shot2.jpg"
            img1.write_bytes(b"\x89PNG" + b"0" * 32)
            img2.write_bytes(b"\xff\xd8\xff" + b"0" * 32)
            studio = VideoStudio(base_dir=tp, data_dir=tp / "studio", remotion_dir=tp / "remotion")

            fake_plan = {
                "title": "Two-Photo Story",
                "template_id": "viral_reel",
                "headline": "From Just 2 Photos",
                "duration_sec": 7.0,
                "scenes": [
                    {"kind": "image", "source": "/fake/hallucinated.png", "start_sec": 0.0, "end_sec": 3.5, "motion": "ken_burns_in"},
                ],
                "captions": [],
                "sfx_cues": [],
            }
            with patch.object(studio, "_call_gemini_planner", return_value=fake_plan):
                out = studio.execute("plan_edit", input_path=str(img1), extra_paths=[str(img2)], goal="Make a reel")
                self.assertIn("mode=images_only", out)

            saved = json.loads(next((tp / "studio" / "plans").glob("*.json")).read_text(encoding="utf-8"))
            # Hallucinated source downgraded safely to text_card
            self.assertEqual(saved["scenes"][0]["kind"], "text_card")
            self.assertEqual(saved["scenes"][0]["source"], "")
            self.assertEqual(len(saved["input_images"]), 2)

            # Empty scenes triggers automatic balanced Ken Burns storyboard for all images
            with patch.object(studio, "_call_gemini_planner", return_value={"title": "Auto", "template_id": "viral_reel", "scenes": []}):
                out2 = studio.execute("plan_edit", input_path=str(img1), extra_paths=[str(img2)], goal="Auto storyboard")
                self.assertIn("Scenes: 2", out2)
            kden = studio.execute("build_kdenlive")
            self.assertIn("[SUCCESS]", kden)
            kden_xml = next((tp / "studio" / "kdenlive").glob("*.kdenlive")).read_text(encoding="utf-8")
            self.assertIn("qimage", kden_xml)

    def test_tool_wiring(self):
        tools = JarvisTools()
        self.assertIn("video_studio", tools.SUPPORTED_TOOLS)
        self.assertIn("video_studio", {t["function"]["name"] for t in AVAILABLE_TOOLS})
        self.assertIn("Viral Reel", tools.execute("video_studio", {"action": "list_templates"}))


if __name__ == "__main__":
    unittest.main()
