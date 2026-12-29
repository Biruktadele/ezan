"""Unit tests for EZAN's Option C Hybrid AI Video Studio."""

import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import MagicMock, patch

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

    def test_style_cloner_normalization_24bit_booms_and_fade_sanity(self):
        import struct
        import wave
        from core.style_cloner import (
            StyleBlueprint,
            _normalize_scenes,
            clone_style_from_video,
            detect_audio_booms,
        )

        # Normalization closes gaps, sorts, snaps start/end
        sc = _normalize_scenes(
            [
                {"start_sec": 3.0, "end_sec": 5.2, "layout": "full"},
                {"start_sec": 0.2, "end_sec": 2.9, "layout": "black_title"},
                {"start_sec": 5.1, "end_sec": 12.0, "layout": "phone_card"},
            ],
            10.0,
        )
        self.assertEqual([x["index"] for x in sc], [0, 1, 2])
        self.assertEqual(sc[0]["start_sec"], 0.0)
        self.assertEqual(sc[-1]["end_sec"], 10.0)
        self.assertEqual(sc[0]["end_sec"], sc[1]["start_sec"])
        self.assertEqual(sc[1]["end_sec"], sc[2]["start_sec"])

        with tempfile.TemporaryDirectory() as tmp:
            tp = Path(tmp)
            # 24-bit PCM WAV boom detection
            wav24 = tp / "boom24.wav"
            sr = 8000
            frames = bytearray()
            for i in range(sr * 2):
                val = int(0.8 * 8388607) if (4000 <= i < 4200 or 10000 <= i < 10200) else 0
                frames.extend(struct.pack("<i", val)[:3])
            with wave.open(str(wav24), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(3)
                wf.setframerate(sr)
                wf.writeframes(bytes(frames))
            booms = detect_audio_booms(wav24)
            self.assertTrue(len(booms) >= 1)

            # Hallucinated end_shadow_fade_sec reset when CV measured 0.0
            fake_vid = tp / "ref.mp4"
            fake_vid.write_bytes(b"\x00" * 64)
            fake_cv = {
                "fps": 30.0, "width": 1080, "height": 1920,
                "total_frames": 300, "duration_sec": 10.0, "cut_count": 2,
                "flash_events": [], "end_shadow_fade_sec": 0.0, "mean_vignette_strength": 0.2,
                "segments": [],
            }
            fake_raw = {
                "name": "Clean Reel",
                "recommended_template_id": "viral_reel",
                "community_template_refs": ["zoom-pulse", "hallucinated-fx"],
                "end_shadow_fade_sec": 2.4,
                "scenes": [
                    {
                        "start_sec": 0.0, "end_sec": 10.0,
                        "layout": "full", "text_style": "minimal_clean",
                        "text_position": "upper", "text_reveal": "fade",
                        "transition_in": "hard_cut", "transition_out": "none",
                        "sample_text": "CLEAN",
                    }
                ],
            }
            with patch("core.style_cloner.analyze_video_frames_cv", return_value=fake_cv), \
                 patch("core.style_cloner._call_gemini_video_cloner", return_value=fake_raw):
                bp, bp_file = clone_style_from_video(
                    fake_vid, wav24, tp / "styles",
                    font_ids=[], lut_ids=[], community_fx_ids=["zoom-pulse"],
                )
            self.assertTrue(bp_file.is_file())
            self.assertEqual(bp.end_shadow_fade_sec, 0.0)
            self.assertIn("CV check", bp.analysis_notes)
            self.assertEqual(bp.community_template_refs, ["zoom-pulse"])
            self.assertEqual(bp.recommended_template_id, "viral_reel")

            # plan_from_style + revise_plan preserve style & soundtrack fields
            studio = VideoStudio(base_dir=tp, data_dir=tp / "studio", remotion_dir=tp / "remotion")
            (tp / "studio" / "style_templates").mkdir(parents=True, exist_ok=True)
            bp_copy = bp.model_copy(update={"extracted_audio": str(wav24), "boom_hits_sec": [1.5, 4.2], "shadow_hex": "#101018"})
            (tp / "studio" / "style_templates" / f"{bp_copy.style_id}.json").write_text(bp_copy.model_dump_json(), encoding="utf-8")
            img = tp / "shot.png"
            img.write_bytes(b"\x89PNG" + b"0" * 32)
            with patch("core.style_cloner.match_media_and_copy_to_blueprint", return_value={}):
                out = studio.execute("plan_from_style", template_id=bp_copy.style_id, input_path=str(img))
            self.assertIn("[SUCCESS]", out)
            saved = json.loads(next((tp / "studio" / "plans").glob("*.json")).read_text(encoding="utf-8"))
            self.assertEqual(saved["template_id"], "viral_reel")
            self.assertEqual(saved["text_style"], "minimal_clean")
            self.assertEqual(saved["shadow_hex"], "#101018")
            self.assertEqual(saved["boom_hits_sec"], [1.5, 4.2])
            self.assertEqual(saved["scenes"][0]["text_position"], "upper")
            self.assertEqual(saved["scenes"][0]["text_reveal"], "fade")

            # revise_plan carries forward cloned fields omitted by Gemini
            with patch.object(studio, "_call_gemini_planner", return_value={"title": "Revised", "template_id": "viral_reel", "scenes": []}):
                rev_out = studio.execute("revise_plan", plan_id=saved["plan_id"], feedback="Change title")
            self.assertIn("[SUCCESS]", rev_out)
            rev_id = rev_out.split("'")[1]
            rev = json.loads((tp / "studio" / "plans" / f"{rev_id}.json").read_text(encoding="utf-8"))
            self.assertEqual(rev["external_audio_path"], str(wav24))
            self.assertTrue(rev["mute_internal_audio"])
            self.assertEqual(rev["shadow_hex"], "#101018")
            self.assertEqual(rev["boom_hits_sec"], [1.5, 4.2])

    def test_code_review_fixes_all_edge_cases(self):
        from core.style_cloner import (
            _MAX_INLINE_VIDEO_MB,
            _call_gemini_video_cloner,
            _normalize_scenes,
            _parse_json_response,
            clone_style_from_video,
        )
        from core.video_studio import _REMOTION_BUNDLE_LOCK, _clamp_float

        # 1. _normalize_scenes: nested deep overlap drops subsumed scene (never inverted)
        nested = _normalize_scenes(
            [
                {"start_sec": 0.0, "end_sec": 5.0, "layout": "full"},
                {"start_sec": 0.5, "end_sec": 0.6, "layout": "phone_card"},
                {"start_sec": 6.0, "end_sec": 10.0, "layout": "black_title"},
            ],
            10.0,
        )
        self.assertEqual(len(nested), 2)
        self.assertEqual(nested[0]["start_sec"], 0.0)
        self.assertEqual(nested[0]["end_sec"], nested[1]["start_sec"])
        self.assertEqual(nested[-1]["end_sec"], 10.0)
        for s in nested:
            self.assertGreaterEqual(s["end_sec"] - s["start_sec"], 0.1)

        # Wide gap (> 0.25s) closed cleanly
        gapped = _normalize_scenes(
            [
                {"start_sec": 0.0, "end_sec": 2.0, "layout": "full"},
                {"start_sec": 5.0, "end_sec": 10.0, "layout": "full"},
            ],
            10.0,
        )
        self.assertEqual(gapped[0]["end_sec"], gapped[1]["start_sec"])
        self.assertEqual(gapped[0]["start_sec"], 0.0)
        self.assertEqual(gapped[-1]["end_sec"], 10.0)

        # Invalid/non-numeric entries skipped; single scene snapped; identical starts keep longer span
        bad_and_single = _normalize_scenes(
            [{"start_sec": "bad", "end_sec": "nope"}, {"start_sec": 1.0, "end_sec": 4.0}],
            10.0,
        )
        self.assertEqual(len(bad_and_single), 1)
        self.assertEqual((bad_and_single[0]["start_sec"], bad_and_single[0]["end_sec"]), (0.0, 10.0))

        dup_start = _normalize_scenes(
            [{"start_sec": 0.0, "end_sec": 1.0}, {"start_sec": 0.0, "end_sec": 5.0}],
            10.0,
        )
        self.assertEqual(len(dup_start), 1)
        self.assertEqual((dup_start[0]["start_sec"], dup_start[0]["end_sec"]), (0.0, 10.0))

        # 2. _parse_json_response handles markdown code fences & rejects arrays
        self.assertEqual(_parse_json_response("```json\n{\"ok\": true}\n```"), {"ok": True})
        with self.assertRaises(ValueError):
            _parse_json_response("[1, 2, 3]")

        # 3. _clamp_float & _safe_float reject booleans and non-finite NaN/Inf values
        from core.style_cloner import _safe_float
        self.assertEqual(_clamp_float("medium", 0.55, lo=0.0, hi=1.0), 0.55)
        self.assertEqual(_clamp_float("0.5s", 0.0, lo=0.0, hi=5.0), 0.0)
        self.assertEqual(_clamp_float(float("nan"), 0.55, lo=0.0, hi=1.0), 0.55)
        self.assertEqual(_clamp_float("nan", 0.55, lo=0.0, hi=1.0), 0.55)
        self.assertEqual(_clamp_float(float("inf"), 0.55, lo=0.0, hi=1.0), 0.55)
        self.assertEqual(_clamp_float(float("-inf"), 0.55, lo=0.0, hi=1.0), 0.55)
        self.assertEqual(_clamp_float(True, 0.55, lo=0.0, hi=1.0), 0.55)
        self.assertEqual(_clamp_float(False, 0.55, lo=0.0, hi=1.0), 0.55)
        self.assertEqual(_clamp_float(9.0, 0.5, lo=0.0, hi=1.0), 1.0)
        self.assertEqual(_clamp_float(-2.0, 0.5, lo=0.0, hi=1.0), 0.0)
        self.assertEqual(_safe_float(float("nan"), 0.25), 0.25)
        self.assertEqual(_safe_float(float("inf"), 0.25), 0.25)
        self.assertEqual(_safe_float(True, 0.25), 0.25)
        self.assertEqual(_MAX_INLINE_VIDEO_MB, 13.5)

        # NaN/Inf/bool scenes are dropped cleanly instead of polluting timeline
        nan_filtered = _normalize_scenes(
            [
                {"start_sec": float("nan"), "end_sec": 3.0},
                {"start_sec": True, "end_sec": 5.0},
                {"start_sec": 0.0, "end_sec": 4.0, "layout": "full"},
                {"start_sec": 4.0, "end_sec": 10.0, "layout": "black_title"},
            ],
            10.0,
        )
        self.assertEqual([(s["start_sec"], s["end_sec"]) for s in nan_filtered], [(0.0, 4.0), (4.0, 10.0)])

        with tempfile.TemporaryDirectory() as tmp:
            tp = Path(tmp)
            fake_vid = tp / "ref.mp4"
            fake_vid.write_bytes(b"\x00" * 64)

            # 4. _call_gemini_video_cloner uses x-goog-api-key header & handles empty candidates
            seen_calls = []

            def _mock_post(url, **kwargs):
                seen_calls.append(kwargs)
                resp = MagicMock()
                resp.status_code = 200
                if len(seen_calls) == 1:
                    resp.json.return_value = {"candidates": []}
                else:
                    resp.json.return_value = {"candidates": [{"content": {"parts": [{"text": "```json\n{\"name\": \"OK\"}\n```"}]}}]}
                return resp

            with patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"}), \
                 patch("core.style_cloner.load_dotenv_file"), \
                 patch("core.style_cloner.requests.post", side_effect=_mock_post):
                res = _call_gemini_video_cloner(fake_vid, {"duration_sec": 5.0}, [], [], [])
            self.assertEqual(res, {"name": "OK"})
            self.assertNotIn("params", seen_calls[0])
            self.assertEqual(seen_calls[0]["headers"]["x-goog-api-key"], "test-key")

            # Verify non-200 HTTP error text is secret-redacted
            def _mock_err_post(url, **kwargs):
                r = MagicMock()
                r.status_code = 403
                r.text = "Invalid key AIzaSyD123456789012345678901234567890123"
                return r

            with patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"}), \
                 patch("core.style_cloner.load_dotenv_file"), \
                 patch("core.style_cloner.requests.post", side_effect=_mock_err_post):
                with self.assertRaises(RuntimeError) as ctx:
                    _call_gemini_video_cloner(fake_vid, {"duration_sec": 5.0}, [], [], [])
            self.assertNotIn("AIzaSyD123456789012345678901234567890123", str(ctx.exception))

            # 5. CV fade sanity check resets BOTH global & scenes[-1] fade and survives non-numeric input
            fake_cv = {
                "fps": 30.0, "width": 1080, "height": 1920,
                "total_frames": 300, "duration_sec": 10.0, "cut_count": 1,
                "flash_events": [], "end_shadow_fade_sec": 0.0, "mean_vignette_strength": 0.2,
                "segments": [],
            }
            fake_raw = {
                "name": "No Tail Fade",
                "end_shadow_fade_sec": 2.4,
                "scenes": [
                    {
                        "start_sec": 0.0, "end_sec": 10.0,
                        "layout": "full", "text_style": "minimal_clean",
                        "transition_out": "shadow_fade", "shadow_fade_sec": 2.4,
                    }
                ],
            }
            with patch("core.style_cloner.analyze_video_frames_cv", return_value=fake_cv), \
                 patch("core.style_cloner._call_gemini_video_cloner", return_value=fake_raw):
                bp, _ = clone_style_from_video(fake_vid, None, tp / "styles", font_ids=[], lut_ids=[])
            self.assertEqual(bp.end_shadow_fade_sec, 0.0)
            self.assertEqual(bp.scenes[-1].transition_out, "none")
            self.assertEqual(bp.scenes[-1].shadow_fade_sec, 0.0)

            fake_raw_bad_fade = {"name": "Bad Fade", "end_shadow_fade_sec": "long", "scenes": []}
            with patch("core.style_cloner.analyze_video_frames_cv", return_value=fake_cv), \
                 patch("core.style_cloner._call_gemini_video_cloner", return_value=fake_raw_bad_fade):
                bp_bad, _ = clone_style_from_video(fake_vid, None, tp / "styles", font_ids=[], lut_ids=[])
            self.assertEqual(bp_bad.end_shadow_fade_sec, 0.0)

            # 6. _validate_and_save_plan handles bad floats & inverted end_sec without crashing
            studio = VideoStudio(base_dir=tp, data_dir=tp / "studio", remotion_dir=tp / "remotion")
            img = tp / "shot.png"
            img.write_bytes(b"\x89PNG" + b"0" * 32)
            plan, _ = studio._validate_and_save_plan(
                raw_plan={
                    "title": "Robust Plan",
                    "template_id": "viral_reel",
                    "scenes": [
                        {
                            "kind": "image", "source": str(img),
                            "start_sec": "5.0", "end_sec": "2.0",
                            "vignette_strength": "medium", "shadow_fade_sec": "0.5s",
                            "clip_start_sec": "nope",
                        }
                    ],
                },
                plan_id="plan_robust01", src_path="", images=[img], videos=[],
                fallback_tpl="viral_reel", dur=10.0, assets=[],
                valid_ctx={"community_ids": set(), "mlt_filters": set(), "mlt_transitions": set()},
            )
            # _normalize_scenes snaps the single scene to cover the full [0.0, 10.0] timeline cleanly
            self.assertAlmostEqual(plan.scenes[0].start_sec, 0.0)
            self.assertAlmostEqual(plan.scenes[0].end_sec, 10.0)
            self.assertAlmostEqual(plan.scenes[0].vignette_strength, 0.55)
            self.assertEqual(plan.scenes[0].shadow_fade_sec, 0.0)
            self.assertEqual(plan.scenes[0].clip_start_sec, 0.0)

            # Verify _call_gemini_planner uses x-goog-api-key header (not URL params)
            planner_calls = []

            def _mock_planner_post(url, **kwargs):
                planner_calls.append(kwargs)
                r = MagicMock()
                r.status_code = 200
                r.json.return_value = {"candidates": [{"content": {"parts": [{"text": "{\"ok\": true}"}]}}]}
                return r

            with patch.dict("os.environ", {"GEMINI_API_KEY": "planner-key"}), \
                 patch("core.video_studio.requests.post", side_effect=_mock_planner_post):
                self.assertEqual(studio._call_gemini_planner("ping"), {"ok": True})
            self.assertNotIn("params", planner_calls[0])
            self.assertEqual(planner_calls[0]["headers"]["x-goog-api-key"], "planner-key")

            # 7. _revise_plan preserves boom_hits_sec on [] & omitted community_template_refs; respects explicit 0.0 fade
            plan_with_meta = plan.model_copy(update={
                "boom_hits_sec": [1.2, 3.4],
                "community_template_refs": ["zoom-pulse"],
                "end_shadow_fade_sec": 1.8,
            })
            (tp / "studio" / "plans" / f"{plan_with_meta.plan_id}.json").write_text(
                plan_with_meta.model_dump_json(), encoding="utf-8"
            )
            with patch.object(studio, "_full_catalog_prompt_block", return_value=("", {
                "community_ids": {"zoom-pulse"}, "mlt_filters": set(), "mlt_transitions": set(),
            })), patch.object(studio, "_call_gemini_planner", return_value={
                "title": "Revised 2", "template_id": "viral_reel",
                "boom_hits_sec": [], "end_shadow_fade_sec": 0.0, "scenes": [],
            }):
                rev_out = studio.execute("revise_plan", plan_id=plan_with_meta.plan_id, feedback="Remove end fade")
            self.assertIn("[SUCCESS]", rev_out)
            rev_id = rev_out.split("'")[1]
            rev2 = json.loads((tp / "studio" / "plans" / f"{rev_id}.json").read_text(encoding="utf-8"))
            self.assertEqual(rev2["boom_hits_sec"], [1.2, 3.4])
            self.assertEqual(rev2["community_template_refs"], ["zoom-pulse"])
            self.assertEqual(rev2["end_shadow_fade_sec"], 0.0)

            # 8. _plan_from_style deterministic tie-break (boxed_editorial beats minimal_clean alphabetically on 1-1 tie)
            (tp / "studio" / "style_templates").mkdir(parents=True, exist_ok=True)
            tie_bp = {
                "style_id": "tie_style", "name": "Tie Style",
                "recommended_template_id": "viral_reel", "duration_sec": 10.0,
                "scenes": [
                    {"index": 0, "start_sec": 0.0, "end_sec": 5.0, "text_style": "minimal_clean"},
                    {"index": 1, "start_sec": 5.0, "end_sec": 10.0, "text_style": "boxed_editorial"},
                ],
            }
            (tp / "studio" / "style_templates" / "tie_style.json").write_text(json.dumps(tie_bp), encoding="utf-8")
            with patch("core.style_cloner.match_media_and_copy_to_blueprint", return_value={}):
                tie_out = studio.execute("plan_from_style", template_id="tie_style", input_path=str(img))
            self.assertIn("[SUCCESS]", tie_out)
            import re as _re
            tie_m = _re.search(r"'(plan_[a-f0-9]+)'", tie_out)
            self.assertIsNotNone(tie_m)
            tie_id = tie_m.group(1)
            tie_plan = json.loads((tp / "studio" / "plans" / f"{tie_id}.json").read_text(encoding="utf-8"))
            self.assertEqual(tie_plan["text_style"], "boxed_editorial")

            # 9. _REMOTION_BUNDLE_LOCK is re-entrant (no deadlock when nesting bundle write)
            with _REMOTION_BUNDLE_LOCK:
                studio._write_remotion_bundle(plan)
            self.assertTrue((tp / "remotion" / "src" / "active_plan.json").is_file())

            # 10. api_server studio_list_styles logs warning on corrupted blueprint JSON (isolated import)
            import sys
            (tp / "studio" / "style_templates" / "broken.json").write_text("{not-json", encoding="utf-8")
            with patch("core.brain.AssistantBrain"), \
                 patch("core.daemon.JarvisMonitorDaemon"), \
                 patch("core.memory.JarvisMemory"), \
                 patch("core.session_memory.SessionMemoryManager"), \
                 patch("threading.Thread"):
                sys.modules.pop("core.api_server", None)
                try:
                    import core.api_server as api_server
                    with patch("core.video_studio.VideoStudio", return_value=studio), \
                         self.assertLogs("core.api_server", level="WARNING") as logs:
                        resp_data = api_server.studio_list_styles()
                finally:
                    sys.modules.pop("core.api_server", None)
            self.assertTrue(resp_data["ok"])
            self.assertEqual(len(resp_data["styles"]), 1)
            self.assertTrue(any("broken.json" in m for m in logs.output))

    def test_transition_and_effect_selection_fixes(self):
        import cv2
        import numpy as np
        from core.style_cloner import analyze_video_frames_cv, clone_style_from_video
        from core.video_studio import SUPPORTED_REMOTION_FX

        with tempfile.TemporaryDirectory() as tmp:
            tp = Path(tmp)

            # 1. Synthetic MP4 with a smooth multi-frame dissolve + a 4-frame consecutive flash (must debounce to 1!)
            vid_path = tp / "fx_test.mp4"
            fps = 30.0
            fourcc = cv2.VideoWriter_fourcc(*"mp4v")
            writer = cv2.VideoWriter(str(vid_path), fourcc, fps, (180, 320))
            for i in range(90):
                if i < 20:
                    val = 20
                elif i < 34:
                    # Smooth 14-frame cross-dissolve ramp from 20 -> 140
                    val = int(20 + (120 * (i - 20)) / 14.0)
                elif 55 <= i < 59:
                    # 4 consecutive bright flash frames -> must debounce into a single flash event
                    val = 240
                else:
                    val = 140
                writer.write(np.full((320, 180, 3), val, dtype=np.uint8))
            writer.release()

            tel = analyze_video_frames_cv(vid_path)
            self.assertEqual(len(tel["flash_events"]), 1, f"Expected debounced single flash, got {tel['flash_events']}")
            # Multi-frame dissolve should never fail silently as an unreachable branch
            in_hints = [s["transition_in_hint"] for s in tel["segments"]]
            self.assertTrue(len(tel["segments"]) >= 1)
            self.assertIn(in_hints[0], ("hard_cut", "flash_white", "flash_cream", "fade_from_black", "dissolve"))

            # 2. _full_catalog_prompt_block restricts live FX strictly to SUPPORTED_REMOTION_FX present on disk
            cdir = tp / "studio" / "community_templates" / "demo"
            cdir.mkdir(parents=True, exist_ok=True)
            for name in ("AlphaDeadFx.tsx", "ZoomPulse.tsx", "VignettePulse.tsx", "ZetaDeadFx.tsx"):
                (cdir / name).write_text("export const X = () => null;", encoding="utf-8")
            studio = VideoStudio(base_dir=tp, data_dir=tp / "studio", remotion_dir=tp / "remotion")
            with patch("core.video_studio.discover_mlt_effects", return_value={
                "filters": ["avfilter.lut3d", "avfilter.curves", "frei0r.glow"],
                "transitions": [f"tr_{i}" for i in range(75)],
            }):
                block, vctx = studio._full_catalog_prompt_block()
            self.assertEqual(vctx["community_ids"], set(SUPPORTED_REMOTION_FX))
            self.assertIn("tr_74", block)  # No [:60] truncation!
            self.assertNotIn("alpha-dead-fx", block)

            # 3. build_kdenlive_xml wires plan.lut_asset_id -> avfilter.lut3d with file= and skips bare param-required filters
            lut_file = tp / "warm.cube"
            lut_file.write_text("TITLE Warm\nLUT_3D_SIZE 2\n0 0 0\n1 1 1\n", encoding="utf-8")
            kden_out = tp / "out.kdenlive"
            plan = EditPlan(
                plan_id="plan_lut_test",
                title="LUT Export",
                template_id="viral_reel",
                duration_sec=5.0,
                lut_asset_id="lut_warm_golden",
                mlt_filters=["avfilter.lut3d", "avfilter.curves", "frei0r.glow"],
            )
            with patch("core.video_studio.discover_mlt_effects", return_value={
                "filters": ["avfilter.lut3d", "avfilter.curves", "frei0r.glow"],
                "transitions": [],
            }):
                build_kdenlive_xml(plan, kden_out, asset_map={"lut_warm_golden": {"id": "lut_warm_golden", "path": str(lut_file)}})
            root = ET.parse(kden_out).getroot()
            filters = root.findall(".//playlist[@id='playlist_video_1']/filter")
            services = [f.findtext("property[@name='mlt_service']") for f in filters]
            self.assertEqual(services.count("avfilter.lut3d"), 1)
            self.assertNotIn("avfilter.curves", services)
            self.assertIn("frei0r.glow", services)
            lut_node = next(f for f in filters if f.findtext("property[@name='mlt_service']") == "avfilter.lut3d")
            self.assertEqual(lut_node.findtext("property[@name='file']"), str(lut_file))

            # 4. clone_style_from_video & _plan_from_style carry overlay_asset_id, mlt_filters, mlt_transitions
            fake_raw = {
                "name": "FX Carry Style",
                "recommended_template_id": "viral_reel",
                "overlay_asset_id": "overlay_scanlines",
                "mlt_filters": ["frei0r.glow", "fake_filter"],
                "mlt_transitions": ["luma", "fake_tr"],
                "community_template_refs": ["zoom-pulse", "dead-fx"],
                "scenes": [{"start_sec": 0.0, "end_sec": 5.0, "layout": "full", "text_style": "minimal_clean"}],
            }
            fake_cv = {
                "fps": 30.0, "width": 1080, "height": 1920, "total_frames": 150,
                "duration_sec": 5.0, "cut_count": 1, "flash_events": [],
                "end_shadow_fade_sec": 0.0, "mean_vignette_strength": 0.2, "segments": [],
            }
            with patch("core.style_cloner.analyze_video_frames_cv", return_value=fake_cv), \
                 patch("core.style_cloner._call_gemini_video_cloner", return_value=fake_raw):
                bp, bp_file = clone_style_from_video(
                    vid_path, None, tp / "studio" / "style_templates",
                    font_ids=[], lut_ids=[], community_fx_ids=["zoom-pulse", "vignette-pulse"],
                    overlay_ids=["overlay_scanlines"], mlt_filter_ids=["frei0r.glow"], mlt_transition_ids=["luma"],
                )
            self.assertEqual(bp.overlay_asset_id, "overlay_scanlines")
            self.assertEqual(bp.mlt_filters, ["frei0r.glow"])
            self.assertEqual(bp.mlt_transitions, ["luma"])
            self.assertEqual(bp.community_template_refs, ["zoom-pulse"])

            img = tp / "s.png"
            img.write_bytes(b"\x89PNG" + b"0" * 32)
            with patch("core.style_cloner.match_media_and_copy_to_blueprint", return_value={}):
                out = studio.execute("plan_from_style", template_id=bp.style_id, input_path=str(img))
            self.assertIn("[SUCCESS]", out)
            import re as _re
            pid = _re.search(r"'(plan_[a-f0-9]+)'", out).group(1)
            saved = json.loads((tp / "studio" / "plans" / f"{pid}.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["overlay_asset_id"], "overlay_scanlines")
            self.assertEqual(saved["mlt_filters"], ["frei0r.glow"])
            self.assertEqual(saved["mlt_transitions"], ["luma"])

    def test_timing_template_cutting_and_pro_sfx_fixes(self):
        from core.style_cloner import clone_style_from_video
        from core.video_studio import CaptionItem, SfxCue, StoryboardScene, _file_sha1_prefix

        with tempfile.TemporaryDirectory() as tmp:
            tp = Path(tmp)
            studio = VideoStudio(base_dir=tp, data_dir=tp / "studio", remotion_dir=tp / "remotion")

            # 1. Kdenlive uses sc.clip_start_sec for video trim, clamps overlapping captions & splits overlapping SFX onto lanes
            vid = tp / "clip.mp4"
            vid.write_bytes(b"\x00" * 64)
            sfx1 = tp / "riser.wav"
            sfx2 = tp / "impact.wav"
            sfx1.write_bytes(b"RIFF" + b"0" * 64)
            sfx2.write_bytes(b"RIFF" + b"0" * 64)
            kden_out = tp / "cut_sfx.kdenlive"
            plan = EditPlan(
                plan_id="plan_cut_sfx",
                title="Pro Cut & SFX",
                template_id="viral_reel",
                duration_sec=10.0,
                scenes=[
                    StoryboardScene(kind="video", source=str(vid), start_sec=5.0, end_sec=8.0, clip_start_sec=1.0),
                ],
                captions=[
                    CaptionItem(start_sec=0.0, end_sec=4.0, text="First"),
                    CaptionItem(start_sec=2.0, end_sec=5.0, text="Second"),
                ],
                sfx_cues=[
                    SfxCue(at_sec=2.0, asset_id="sfx_riser", volume=0.7),
                    SfxCue(at_sec=3.0, asset_id="sfx_impact", volume=0.8),
                ],
            )
            build_kdenlive_xml(
                plan,
                kden_out,
                asset_map={
                    "sfx_riser": {"id": "sfx_riser", "name": "riser.wav", "path": str(sfx1), "duration_sec": 2.5},
                    "sfx_impact": {"id": "sfx_impact", "name": "impact.wav", "path": str(sfx2), "duration_sec": 1.2},
                },
            )
            root = ET.parse(kden_out).getroot()
            v_entry = root.find(".//playlist[@id='playlist_video_1']/entry")
            # Source trim uses clip_start_sec=1.0 (frame 30), NOT timeline start_sec=5.0 (frame 150)!
            self.assertEqual(v_entry.attrib["in"], "30")
            self.assertEqual(v_entry.attrib["out"], str(30 + (89)))  # seg_len = (239 - 150) = 89
            # Overlapping SFX routed onto separate playlist_sfx & playlist_sfx_2 lanes with exact blanks!
            self.assertIsNotNone(root.find(".//playlist[@id='playlist_sfx']"))
            self.assertIsNotNone(root.find(".//playlist[@id='playlist_sfx_2']"))
            b1 = root.find(".//playlist[@id='playlist_sfx']/blank")
            b2 = root.find(".//playlist[@id='playlist_sfx_2']/blank")
            self.assertEqual(b1.attrib["length"], "60")  # 2.0s @ 30fps
            self.assertEqual(b2.attrib["length"], "90")  # 3.0s @ 30fps
            # Overlapping caption clamped instead of shifting second caption off-beat
            cap_entries = root.findall(".//playlist[@id='playlist_captions']/entry")
            self.assertEqual(len(cap_entries), 2)
            self.assertEqual(cap_entries[0].attrib["out"], "59")  # ends cleanly at frame 59 right before 2.0s (frame 60)

            # Same-start captions: earlier overlapping caption skipped so second stays pinned at frame 30 (no 2-frame drift)
            same_start_kden = tp / "same_start.kdenlive"
            same_plan = EditPlan(
                plan_id="plan_same_cap", title="Same Cap", template_id="viral_reel", duration_sec=6.0,
                captions=[
                    CaptionItem(start_sec=1.0, end_sec=4.0, text="A"),
                    CaptionItem(start_sec=1.0, end_sec=2.0, text="B"),
                ],
            )
            build_kdenlive_xml(same_plan, same_start_kden)
            s_pl = ET.parse(same_start_kden).getroot().find(".//playlist[@id='playlist_captions']")
            s_children = [(c.tag, c.attrib) for c in s_pl]
            self.assertEqual(s_children[0], ("blank", {"length": "30"}))
            self.assertEqual(s_children[1][1]["producer"], "cap_1")
            self.assertEqual(s_children[1][1]["out"], "29")

            # 2. _validate_and_save_plan enforces asset types, clamps/sorts SFX & captions, locks template & overrides
            assets = [
                {"id": "mus_1", "type": "music", "mood": "hype", "duration_sec": 12.0, "tags": ["upbeat"], "path": str(sfx1)},
                {"id": "sfx_ok", "type": "sfx", "mood": "dramatic", "duration_sec": 1.2, "tags": ["impact"], "path": str(sfx2)},
            ]
            saved_p, _ = studio._validate_and_save_plan(
                raw_plan={
                    "title": "Strict Validation",
                    "template_id": "tech_explainer",  # must be overridden by lock_template=True
                    "duration_sec": "10s",  # bad string -> falls back to dur=10.0
                    "music_asset_id": "sfx_ok",  # wrong type -> cleared
                    "sfx_cues": [
                        {"at_sec": 50.0, "asset_id": "sfx_ok", "volume": 2.5},  # clamped to 9.95, vol 1.5
                        {"at_sec": 1.0, "asset_id": "mus_1"},  # wrong type -> dropped
                        {"at_sec": 1.02, "asset_id": "sfx_ok", "volume": 0.6},
                        {"at_sec": 1.0, "asset_id": "sfx_ok", "volume": 0.6},  # duplicate within 0.05s
                    ],
                    "captions": [
                        {"start_sec": 9.9, "end_sec": 15.0, "text": "Late"},
                        {"start_sec": 0.5, "end_sec": 0.51, "text": "Short"},
                    ],
                    "scenes": [
                        {"kind": "text_card", "start_sec": 0.0, "end_sec": 25.0},
                    ],
                },
                plan_id="plan_strict01", src_path="", images=[], videos=[],
                fallback_tpl="promo_card", dur=10.0, assets=assets,
                valid_ctx={"community_ids": set(), "mlt_filters": set(), "mlt_transitions": set()},
                cta_text="JOIN NOW", accent_color="#FF3366", lock_template=True,
            )
            self.assertEqual(saved_p.template_id, "promo_card")
            self.assertEqual(saved_p.cta_text, "JOIN NOW")
            self.assertEqual(saved_p.accent_color, "#FF3366")
            self.assertEqual(saved_p.duration_sec, 10.0)
            self.assertEqual(saved_p.music_asset_id, "")
            self.assertEqual(len(saved_p.sfx_cues), 2)
            self.assertAlmostEqual(saved_p.sfx_cues[0].at_sec, 1.0)
            self.assertAlmostEqual(saved_p.sfx_cues[1].at_sec, 9.95)
            self.assertAlmostEqual(saved_p.sfx_cues[1].volume, 1.5)
            self.assertEqual(saved_p.scenes[-1].end_sec, 10.0)
            self.assertAlmostEqual(saved_p.captions[0].end_sec, 0.7)
            self.assertAlmostEqual(saved_p.captions[1].start_sec, 9.8)
            self.assertAlmostEqual(saved_p.captions[1].end_sec, 10.0)

            # 3. _render_preview proportionally retimes scenes/captions/SFX instead of chopping off outro
            ext_wav = tp / "short_audio.wav"
            ext_wav.write_bytes(b"RIFF" + b"0" * 64)
            retime_plan = EditPlan(
                plan_id="plan_retime01", title="Retime", template_id="viral_reel", duration_sec=20.0,
                scenes=[
                    StoryboardScene(kind="text_card", start_sec=0.0, end_sec=10.0, label="Hook"),
                    StoryboardScene(kind="text_card", start_sec=10.0, end_sec=20.0, label="Outro"),
                ],
                captions=[CaptionItem(start_sec=10.0, end_sec=18.0, text="Bye")],
                sfx_cues=[SfxCue(at_sec=10.0, asset_id="sfx_ok", volume=0.7)],
            )
            (tp / "studio" / "plans").mkdir(parents=True, exist_ok=True)
            (tp / "studio" / "plans" / "plan_retime01.json").write_text(retime_plan.model_dump_json(), encoding="utf-8")
            (tp / "remotion" / "node_modules").mkdir(parents=True, exist_ok=True)

            def _fake_remotion(cmd, **kwargs):
                Path(cmd[5]).write_bytes(b"\x00" * 64)
                return MagicMock(returncode=0, stderr="", stdout="")

            def _fake_merge(v_src, a_src, out_p):
                Path(out_p).write_bytes(b"\x00" * 64)
                return True, ""

            with patch("core.video_studio.probe_duration_sec", return_value=10.0), \
                 patch("core.video_studio.subprocess.run", side_effect=_fake_remotion), \
                 patch.object(studio, "_merge_audio_file", side_effect=_fake_merge):
                studio._render_preview(plan_id="plan_retime01", audio_path=str(ext_wav))
            retimed = json.loads((tp / "studio" / "plans" / "plan_retime01.json").read_text(encoding="utf-8"))
            self.assertEqual(retimed["duration_sec"], 10.0)
            self.assertEqual(len(retimed["scenes"]), 2)  # Outro preserved!
            self.assertAlmostEqual(retimed["scenes"][0]["end_sec"], 5.0)
            self.assertAlmostEqual(retimed["scenes"][1]["end_sec"], 10.0)
            self.assertAlmostEqual(retimed["captions"][0]["start_sec"], 5.0)
            self.assertAlmostEqual(retimed["sfx_cues"][0]["at_sec"], 5.0)

            # 4. clone_style_from_video respects landscape 1920x1080 & defaults to tech_explainer
            fake_cv_land = {
                "fps": 30.0, "width": 1920, "height": 1080, "total_frames": 300,
                "duration_sec": 10.0, "cut_count": 1, "flash_events": [],
                "end_shadow_fade_sec": 0.0, "mean_vignette_strength": 0.2, "segments": [],
            }
            with patch("core.style_cloner.analyze_video_frames_cv", return_value=fake_cv_land), \
                 patch("core.style_cloner._call_gemini_video_cloner", return_value={"name": "Landscape", "scenes": []}):
                bp_l, _ = clone_style_from_video(vid, None, tp / "styles_l", font_ids=[], lut_ids=[])
            self.assertEqual((bp_l.width, bp_l.height), (1920, 1080))
            self.assertEqual(bp_l.recommended_template_id, "tech_explainer")

            # 5. _extract_audio deduplicates identical source files via source_sha1
            sha1 = _file_sha1_prefix(vid)
            studio._save_manifest([{
                "id": "music_ref_existing", "name": "ex.wav", "type": "music",
                "mood": "reference", "tags": ["reference"], "duration_sec": 10.0,
                "source_sha1": sha1, "path": str(sfx1),
            }])
            with patch("core.video_studio.shutil.which", return_value="/usr/bin/ffmpeg"):
                ext_res = studio._extract_audio(str(vid))
            self.assertIn("Reused existing extracted soundtrack", ext_res)
            self.assertIn("music_ref_existing", ext_res)

            # 6. _plan_edit prompt includes duration_sec, tags & per-clip media metadata
            captured_prompt = []
            studio._save_manifest([
                {"id": "sfx_riser", "type": "sfx", "mood": "dramatic", "duration_sec": 2.5, "tags": ["riser", "build"], "path": str(sfx1)},
            ])
            with patch("core.video_studio.probe_media_info", return_value={
                "duration_sec": 12.0, "width": 1920, "height": 1080, "fps": 30.0, "aspect": "landscape", "has_audio": True,
            }), patch.object(studio, "_call_gemini_planner", side_effect=lambda p: (captured_prompt.append(p) or {"title": "T", "scenes": []})):
                studio.execute("plan_edit", input_path=str(vid), template_id="auto", goal="Demo")
            self.assertIn("duration_sec", captured_prompt[0])
            self.assertIn("riser", captured_prompt[0])
            self.assertIn("landscape", captured_prompt[0])

    def test_planning_quality_fade_slot_date_and_dedup_fixes(self):
        from core.style_cloner import _sanitize_scene_enums, clone_style_from_video

        # 1. _sanitize_scene_enums maps descriptive Gemini synonyms into valid StyleSceneSpec literals
        san = _sanitize_scene_enums([
            {"layout": "full", "media_slot": "video_clip_1"},
            {"layout": "phone_card", "media_slot": "app_ui_1"},
            {"layout": "phone_card", "media_slot": "app_final_mockup"},
            {"layout": "split_3_horizontal", "media_slot": "three_way"},
            {"layout": "black_title", "media_slot": "sky_broll"},
        ])
        self.assertEqual([x["media_slot"] for x in san], ["broll", "phone_showcase", "phone_endcard", "split_3", "none"])

        # 2. CV sanity guard preserves Gemini's end_shadow_fade_sec when tail is genuinely darkening (ratio < 0.85)
        with tempfile.TemporaryDirectory() as tmp:
            tp = Path(tmp)
            vid = tp / "ref.mp4"
            vid.write_bytes(b"\x00" * 64)
            darkening_cv = {
                "fps": 30.0, "width": 1080, "height": 1920, "total_frames": 300,
                "duration_sec": 10.0, "cut_count": 1, "flash_events": [],
                "end_shadow_fade_sec": 0.0, "cv_tail_ratio": 0.44, "mean_vignette_strength": 0.5, "segments": [],
            }
            raw_fade = {"name": "Gradual Fade", "end_shadow_fade_sec": 2.8, "scenes": [{"start_sec": 0.0, "end_sec": 10.0, "layout": "full"}]}
            with patch("core.style_cloner.analyze_video_frames_cv", return_value=darkening_cv), \
                 patch("core.style_cloner._call_gemini_video_cloner", return_value=raw_fade):
                bp_keep, _ = clone_style_from_video(vid, None, tp / "styles", font_ids=[], lut_ids=[])
            self.assertEqual(bp_keep.end_shadow_fade_sec, 2.8)

            # Flat/bright tail (ratio >= 0.85) STILL resets hallucinated fade to 0.0
            flat_cv = dict(darkening_cv, cv_tail_ratio=0.96)
            with patch("core.style_cloner.analyze_video_frames_cv", return_value=flat_cv), \
                 patch("core.style_cloner._call_gemini_video_cloner", return_value=raw_fade):
                bp_drop, _ = clone_style_from_video(vid, None, tp / "styles2", font_ids=[], lut_ids=[])
            self.assertEqual(bp_drop.end_shadow_fade_sec, 0.0)

            # 3. _plan_from_style prefers phone_feed/phone_profile over broll_phone, replaces leaked dates, dedups slogans & upgrades instant reveal
            studio = VideoStudio(base_dir=tp, data_dir=tp / "studio", remotion_dir=tp / "remotion")
            (tp / "studio" / "style_templates").mkdir(parents=True, exist_ok=True)
            broll_phone = tp / "broll_phone.jpg"
            phone_feed = tp / "phone_feed.png"
            phone_profile = tp / "phone_profile.png"
            phone_end = tp / "phone_end.png"
            for f in (broll_phone, phone_feed, phone_profile, phone_end):
                f.write_bytes(b"0" * 32)
            bp_json = {
                "style_id": "polish_bp", "name": "Polish BP",
                "recommended_template_id": "trailer_hype", "duration_sec": 12.0,
                "scenes": [
                    {"index": 0, "start_sec": 0.0, "end_sec": 3.0, "layout": "black_title", "media_slot": "none", "text_style": "boxed_editorial", "text_reveal": "instant", "sample_text": "THE COUNTDOWN||HAS STARTED"},
                    {"index": 1, "start_sec": 3.0, "end_sec": 5.0, "layout": "full", "media_slot": "broll", "text_style": "boxed_editorial", "text_reveal": "instant", "sample_text": "THE COUNTDOWN||HAS STARTED"},
                    {"index": 2, "start_sec": 5.0, "end_sec": 7.5, "layout": "phone_card", "media_slot": "phone_showcase", "text_style": "boxed_editorial", "text_reveal": "instant", "sample_text": "SOMETHING EXCITING"},
                    {"index": 3, "start_sec": 7.5, "end_sec": 9.5, "layout": "phone_card", "media_slot": "phone_showcase", "text_style": "boxed_editorial", "text_reveal": "typewriter_bar", "sample_text": "ASTU CONNECT"},
                    {"index": 4, "start_sec": 9.5, "end_sec": 12.0, "layout": "phone_card", "media_slot": "phone_endcard", "text_style": "centered_bold", "text_reveal": "instant", "sample_text": "OCT 01 2026||STAY TUNED", "ghost_echo": True},
                ],
            }
            (tp / "studio" / "style_templates" / "polish_bp.json").write_text(json.dumps(bp_json), encoding="utf-8")
            with patch("core.style_cloner.match_media_and_copy_to_blueprint", return_value={}):
                out = studio.execute(
                    "plan_from_style", template_id="polish_bp",
                    input_path=str(broll_phone),
                    extra_paths=[str(phone_feed), str(phone_profile), str(phone_end)],
                    headline="COMING SOON", cta_text="STAY TUNED",
                )
            self.assertIn("[SUCCESS]", out)
            import re as _re
            pid = _re.search(r"'(plan_[a-f0-9]+)'", out).group(1)
            saved = json.loads((tp / "studio" / "plans" / f"{pid}.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["scenes"][0]["text_reveal"], "typewriter_bar")
            self.assertEqual(saved["scenes"][1]["caption"], "")  # duplicate suppressed!
            self.assertEqual(saved["scenes"][1]["text_style"], "none")
            self.assertTrue(saved["scenes"][2]["source"].endswith("phone_feed.png"))
            self.assertTrue(saved["scenes"][3]["source"].endswith("phone_feed.png"))  # priority hint matched phone_feed (or cycles if matched)
            self.assertTrue(saved["scenes"][4]["source"].endswith("phone_end.png"))
            self.assertNotIn("OCT 01 2026", saved["scenes"][4]["caption"])
            self.assertIn("COMING SOON", saved["scenes"][4]["caption"])
            self.assertEqual(saved["scenes"][4]["text_reveal"], "fade")

    def test_vision_media_matcher_random_filenames_and_copy_rewrite(self):
        import cv2
        import numpy as np
        from core.style_cloner import StyleBlueprint, _build_media_thumbnail_b64, match_media_and_copy_to_blueprint

        with tempfile.TemporaryDirectory() as tmp:
            tp = Path(tmp)
            # Random meaningless filenames (IMG_0001..IMG_0004)
            f0 = tp / "IMG_0001.jpg"
            f1 = tp / "IMG_0002.png"
            f2 = tp / "IMG_0003.jpg"
            f3 = tp / "IMG_0004.png"
            for idx, fp in enumerate((f0, f1, f2, f3)):
                img = np.full((640, 360, 3), 40 + idx * 45, dtype=np.uint8)
                cv2.imwrite(str(fp), img)

            # Thumbnail builder produces compact base64 JPEG + real aspect metadata
            b64, w, h, aspect = _build_media_thumbnail_b64(f0, max_side=256)
            self.assertIsNotNone(b64)
            self.assertEqual((w, h, aspect), (360, 640, "portrait"))

            bp = StyleBlueprint(
                style_id="ref_bp", name="Ref BP", recommended_template_id="trailer_hype",
                duration_sec=10.0,
                scenes=[
                    {"index": 0, "start_sec": 0.0, "end_sec": 2.5, "layout": "black_title", "media_slot": "none", "text_style": "boxed_editorial", "sample_text": "THE COUNTDOWN||HAS STARTED"},
                    {"index": 1, "start_sec": 2.5, "end_sec": 5.0, "layout": "split_3_horizontal", "media_slot": "split_3", "text_style": "none", "sample_text": ""},
                    {"index": 2, "start_sec": 5.0, "end_sec": 7.5, "layout": "phone_card", "media_slot": "phone_showcase", "text_style": "boxed_editorial", "sample_text": "SOMETHING||EXCITING"},
                    {"index": 3, "start_sec": 7.5, "end_sec": 10.0, "layout": "phone_card", "media_slot": "phone_endcard", "text_style": "boxed_editorial", "sample_text": "OCT 01 2026||STAY TUNED", "ghost_echo": True},
                ],
            )
            fake_resp = MagicMock(status_code=200)
            fake_resp.json.return_value = {
                "candidates": [{
                    "content": {
                        "parts": [{
                            "text": json.dumps({
                                "scene_overrides": [
                                    {"index": 0, "source_idx": -1, "extra_indices": [], "caption": "FRESH ROAST||STARTS TODAY", "has_baked_text": False},
                                    {"index": 1, "source_idx": 0, "extra_indices": [0, 2, 1, 999], "caption": "", "has_baked_text": False},  # 999 must be dropped!
                                    {"index": 2, "source_idx": 3, "extra_indices": [], "caption": "POURED||FRESH", "has_baked_text": False},
                                    {"index": 3, "source_idx": 1, "extra_indices": [], "caption": "GRAND OPENING||VISIT US", "has_baked_text": True},
                                ]
                            })
                        }]
                    }
                }]
            }
            with patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"}), \
                 patch("core.style_cloner.load_dotenv_file"), \
                 patch("core.style_cloner.requests.post", return_value=fake_resp):
                ovs = match_media_and_copy_to_blueprint(
                    bp, [f0, f1, f2, f3], brand_name="Addis Bean", goal="Coffee shop launch teaser",
                )
            self.assertEqual(ovs[1]["extra_indices"], [0, 2, 1])  # out-of-bounds 999 stripped!
            self.assertEqual(ovs[2]["source_idx"], 3)
            self.assertEqual(ovs[0]["caption"], "FRESH ROAST||STARTS TODAY")

            # Wire into _plan_from_style end-to-end (completely ignoring random IMG_* filenames!)
            studio = VideoStudio(base_dir=tp, data_dir=tp / "studio", remotion_dir=tp / "remotion")
            (tp / "studio" / "style_templates").mkdir(parents=True, exist_ok=True)
            (tp / "studio" / "style_templates" / "ref_bp.json").write_text(bp.model_dump_json(), encoding="utf-8")
            with patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"}), \
                 patch("core.style_cloner.match_media_and_copy_to_blueprint", return_value=ovs):
                out = studio.execute(
                    "plan_from_style", template_id="ref_bp",
                    input_path=str(f0), extra_paths=[str(f1), str(f2), str(f3)],
                    title="Addis Bean", cta_text="VISIT US", goal="Coffee shop launch teaser",
                )
            self.assertIn("media_match=vision_ai", out)
            import re as _re
            pid = _re.search(r"'(plan_[a-f0-9]+)'", out).group(1)
            saved = json.loads((tp / "studio" / "plans" / f"{pid}.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["scenes"][0]["caption"], "FRESH ROAST||STARTS TODAY")
            self.assertEqual([Path(p).name for p in saved["scenes"][1]["extra_sources"]], ["IMG_0001.jpg", "IMG_0003.jpg", "IMG_0002.png"])
            self.assertEqual(Path(saved["scenes"][2]["source"]).name, "IMG_0004.png")
            self.assertEqual(Path(saved["scenes"][3]["source"]).name, "IMG_0002.png")
            self.assertEqual(saved["scenes"][3]["caption"], "GRAND OPENING||VISIT US")
            # Graceful fallback when vision API errors
            with patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"}), \
                 patch("core.style_cloner.match_media_and_copy_to_blueprint", side_effect=RuntimeError("offline")):
                out_fb = studio.execute("plan_from_style", template_id="ref_bp", input_path=str(f0), extra_paths=[str(f1)])
            self.assertIn("[SUCCESS]", out_fb)
            self.assertIn("filename_fallback", out_fb)

    def test_pro_media_fx_cutout_inpaint_tracking_and_schema(self):
        import cv2
        import numpy as np
        from core.media_fx import cutout_subject, detect_focal_point, remove_object_inpaint
        from core.video_studio import SUPPORTED_REMOTION_FX

        self.assertGreaterEqual(len(SUPPORTED_REMOTION_FX), 7)
        for fx in ("zoom-pulse", "vignette-pulse", "camera-shake", "film-grain", "depth-of-field", "zoom-through", "chromatic-split"):
            self.assertIn(fx, SUPPORTED_REMOTION_FX)

        with tempfile.TemporaryDirectory() as tmp:
            tp = Path(tmp)
            # Synthetic image: dark background with bright red circle subject in center
            img_path = tp / "subj.png"
            canvas = np.full((320, 240, 3), 18, dtype=np.uint8)
            cv2.circle(canvas, (120, 160), 65, (30, 40, 220), -1)
            cv2.imwrite(str(img_path), canvas)

            # 1. Focal point finds subject near center (120/240=0.5, 160/320=0.5)
            fx, fy = detect_focal_point(img_path)
            self.assertTrue(0.2 <= fx <= 0.8)
            self.assertTrue(0.2 <= fy <= 0.8)

            # 2. Cutout outputs real 4-channel RGBA PNG with transparent background
            out_cut = tp / "cutout.png"
            info = cutout_subject(img_path, out_cut, bbox_px=(48, 88, 192, 232), grabcut_iters=3)
            self.assertTrue(Path(info["out_png"]).is_file())
            rgba = cv2.imread(str(out_cut), cv2.IMREAD_UNCHANGED)
            self.assertEqual(rgba.shape[2], 4)
            # Center pixel should be opaque foreground, corner should be transparent background
            self.assertGreater(int(rgba[160, 120, 3]), 180)
            self.assertLess(int(rgba[5, 5, 3]), 40)

            # 3. Object removal inpainting fills bbox cleanly
            out_clean = tp / "clean.png"
            rem = remove_object_inpaint(img_path, out_clean, bbox_px=(50, 90, 190, 230))
            self.assertTrue(Path(rem["out_path"]).is_file())
            cleaned = cv2.imread(str(out_clean))
            # Red channel at center should drop dramatically after erasing red circle into dark bg
            self.assertLess(int(cleaned[160, 120, 2]), 100)

            # 4. Schema + _write_remotion_bundle stage fg_cutout -> fgPublicUrl + pro fields
            (tp / "remotion" / "src").mkdir(parents=True, exist_ok=True)
            studio = VideoStudio(base_dir=tp, data_dir=tp / "studio", remotion_dir=tp / "remotion")
            plan, _ = studio._validate_and_save_plan(
                raw_plan={
                    "title": "Pro FX Plan",
                    "template_id": "trailer_hype",
                    "community_template_refs": ["camera-shake", "film-grain", "zoom-through", "chromatic-split"],
                    "scenes": [
                        {
                            "kind": "image", "source": str(img_path),
                            "fg_cutout": str(out_cut), "text_behind_subject": True,
                            "start_sec": 0.0, "end_sec": 4.0,
                            "layout": "full", "transition": "circle_portal", "transition_out": "zoom_through",
                            "text_style": "kinetic_tilt", "text_reveal": "letter_track",
                            "playback_rate": 0.5, "speed_ramp": "fast_to_slow",
                            "focal_x": 0.45, "focal_y": 0.6,
                            "track_points": [{"t": 0.0, "x": 0.4, "y": 0.5}, {"t": 4.0, "x": 0.6, "y": 0.5}],
                            "caption": "PRO||MOTION",
                        }
                    ],
                },
                plan_id="plan_profx01", src_path="", images=[img_path], videos=[],
                fallback_tpl="trailer_hype", dur=4.0, assets=[],
                valid_ctx={"community_ids": set(SUPPORTED_REMOTION_FX), "mlt_filters": set(), "mlt_transitions": set()},
            )
            self.assertEqual(plan.scenes[0].text_style, "kinetic_tilt")
            self.assertEqual(plan.scenes[0].transition, "circle_portal")
            self.assertEqual(plan.scenes[0].speed_ramp, "fast_to_slow")
            self.assertTrue(plan.scenes[0].text_behind_subject)
            ap = json.loads((tp / "remotion" / "src" / "active_plan.json").read_text(encoding="utf-8"))
            self.assertEqual(ap["scenes"][0]["fgPublicUrl"], "active_media/scene_0_fg.png")
            self.assertTrue((tp / "remotion" / "public" / "active_media" / "scene_0_fg.png").is_file())

    def test_cloud_gemini_spatial_analysis_and_hole_free_cutout(self):
        import cv2
        import numpy as np
        from core.media_fx import _feather_alpha, analyze_spatial_surfaces, cutout_with_cloud_box

        # 1. _feather_alpha fills dark interior holes (e.g. dark emblem/logo on white cup)
        ring = np.zeros((200, 200), dtype=np.uint8)
        cv2.circle(ring, (100, 100), 65, 255, -1)
        cv2.circle(ring, (100, 100), 22, 0, -1)  # interior hole
        filled_alpha = _feather_alpha(ring, blur_px=5)
        self.assertGreater(int(filled_alpha[100, 100]), 200)
        self.assertLess(int(filled_alpha[10, 10]), 20)

        with tempfile.TemporaryDirectory() as tmp:
            tp = Path(tmp)
            # 2. cutout_with_cloud_box normalizes [ymin, xmin, ymax, xmax] (0-1000) to pixel bbox
            img_path = tp / "cup.png"
            canvas = np.full((400, 200, 3), 24, dtype=np.uint8)
            cv2.circle(canvas, (100, 200), 55, (235, 235, 235), -1)
            cv2.circle(canvas, (100, 200), 18, (20, 25, 30), -1)  # dark emblem hole inside cup
            cv2.imwrite(str(img_path), canvas)

            out_cut = tp / "cup_v2.png"
            # Capture pixel bbox computed from [ymin=250, xmin=100, ymax=750, xmax=900] -> (20, 100, 180, 300)
            with patch("core.media_fx.cutout_subject", wraps=__import__("core.media_fx", fromlist=["cutout_subject"]).cutout_subject) as spy:
                info = cutout_with_cloud_box(img_path, out_cut, [250, 100, 750, 900], grabcut_iters=3)
            self.assertEqual(spy.call_args.kwargs["bbox_px"], (20, 100, 180, 300))
            self.assertTrue(Path(info["out_png"]).is_file())
            rgba = cv2.imread(str(out_cut), cv2.IMREAD_UNCHANGED)
            self.assertEqual(rgba.shape[2], 4)
            # Emblem center inside cup must remain solid opaque
            self.assertGreater(int(rgba[200, 100, 3]), 200)
            self.assertLess(int(rgba[5, 5, 3]), 40)

            # 3. analyze_spatial_surfaces parses fenced JSON and clamps out-of-range fields safely
            fake_payload = {
                "analyses": [{
                    "image": "cup.png",
                    "subject_label": "coffee cup and splash",
                    "subject_box_2d": [-50, 120, 1250, 880],
                    "surface_type": "invalid_plane",
                    "text_x_pct": 5,
                    "text_y_pct": 95,
                    "rotate_x_deg": 99,
                    "rotate_y_deg": -99,
                    "rotate_z_deg": 40,
                    "orbit_x_pct": 57,
                    "orbit_y_pct": 23,
                    "orbit_radius_pct": 60,
                    "recommend_behind_subject": True,
                    "reason": "Clean dark studio backdrop behind cup.",
                }]
            }
            fake_resp = MagicMock(status_code=200)
            fake_resp.json.return_value = {
                "candidates": [{
                    "content": {"parts": [{"text": f"```json\n{json.dumps(fake_payload)}\n```"}]}
                }]
            }
            with patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"}), \
                 patch("core.media_fx.load_dotenv_file"), \
                 patch("core.media_fx.requests.post", return_value=fake_resp):
                res = analyze_spatial_surfaces([img_path])
            self.assertIn("cup.png", res)
            item = res["cup.png"]
            self.assertEqual(item["subject_box_2d"], [0.0, 120.0, 1000.0, 880.0])
            self.assertEqual(item["surface_type"], "dark_studio")
            self.assertEqual(item["text_x_pct"], 15.0)
            self.assertEqual(item["text_y_pct"], 85.0)
            self.assertEqual(item["rotate_x_deg"], 28.0)
            self.assertEqual(item["rotate_y_deg"], -28.0)
            self.assertEqual(item["rotate_z_deg"], 14.0)
            self.assertEqual(item["orbit_x_pct"], 57.0)
            self.assertEqual(item["orbit_y_pct"], 23.0)
            self.assertEqual(item["orbit_radius_pct"], 38.0)
            self.assertTrue(item["recommend_behind_subject"])

    def test_component_extraction_anchor_tracking_and_3d_bundle(self):
        import cv2
        import numpy as np
        from core.media_fx import detect_components, extract_component_layer, track_anchor_point

        with tempfile.TemporaryDirectory() as tmp:
            tp = Path(tmp)
            # 1. Synthetic car image with bright left headlight + dark body
            car_img = tp / "car.png"
            canvas = np.full((320, 240, 3), 20, dtype=np.uint8)
            cv2.rectangle(canvas, (30, 110), (210, 240), (90, 50, 20), -1)
            cv2.circle(canvas, (65, 165), 18, (240, 250, 255), -1)  # bright left headlight
            cv2.imwrite(str(car_img), canvas)

            # detect_components parses fenced Gemini JSON and clamps coords
            fake_comp_json = {
                "image": "car.png",
                "components": [{
                    "label": "left_headlight",
                    "box_2d": [450, 180, 580, 360],
                    "anchor_x_pct": 27.1,
                    "anchor_y_pct": 51.6,
                    "tilt_x_deg": 60,   # must clamp to 45
                    "tilt_y_deg": -70,  # must clamp to -45
                    "confidence": 1.4,  # must clamp to 1.0
                }],
            }
            fake_resp = MagicMock(status_code=200)
            fake_resp.json.return_value = {
                "candidates": [{"content": {"parts": [{"text": f"```json\n{json.dumps(fake_comp_json)}\n```"}]}}]
            }
            with patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"}), \
                 patch("core.media_fx.load_dotenv_file"), \
                 patch("core.media_fx.requests.post", return_value=fake_resp):
                det = detect_components(car_img)
            self.assertEqual(len(det["components"]), 1)
            hl = det["components"][0]
            self.assertEqual(hl["tilt_x_deg"], 45.0)
            self.assertEqual(hl["tilt_y_deg"], -45.0)
            self.assertEqual(hl["confidence"], 1.0)

            # extract_component_layer outputs full-canvas RGBA PNG aligned 1:1 with headlight
            hl_png = tp / "left_headlight.png"
            layer = extract_component_layer(car_img, hl_png, hl["box_2d"], label="left_headlight", full_canvas=True)
            self.assertEqual((layer["width"], layer["height"]), (240, 320))
            rgba = cv2.imread(str(hl_png), cv2.IMREAD_UNCHANGED)
            self.assertEqual(rgba.shape, (320, 240, 4))
            self.assertGreater(int(rgba[165, 65, 3]), 200)  # headlight lens opaque!
            self.assertLess(int(rgba[10, 10, 3]), 20)       # background transparent!

            # fg_mask_png strips pixels outside parent subject cutout alpha
            fg_mask = tp / "fg_mask.png"
            fg_rgba = np.zeros((320, 240, 4), dtype=np.uint8)
            fg_rgba[155:180, 55:80, 3] = 255
            cv2.imwrite(str(fg_mask), fg_rgba)
            hl_masked = tp / "left_headlight_masked.png"
            extract_component_layer(car_img, hl_masked, hl["box_2d"], label="left_headlight", full_canvas=True, fg_mask_png=fg_mask)
            m_rgba = cv2.imread(str(hl_masked), cv2.IMREAD_UNCHANGED)
            self.assertGreater(int(m_rgba[165, 65, 3]), 200)  # inside parent mask stays opaque
            self.assertEqual(int(m_rgba[145, 50, 3]), 0)      # outside parent mask stripped to 0

            # 2. track_anchor_point tracks a moving bright headlight rightwards via Lucas-Kanade optical flow
            vid = tp / "moving_hl.mp4"
            fourcc = cv2.VideoWriter_fourcc(*"mp4v")
            writer = cv2.VideoWriter(str(vid), fourcc, 10.0, (240, 180))
            for i in range(10):
                fr = np.full((180, 240, 3), 15, dtype=np.uint8)
                cv2.circle(fr, (60 + i * 6, 90), 14, (245, 245, 255), -1)
                writer.write(fr)
            writer.release()
            pts = track_anchor_point(vid, anchor_x_pct=25.0, anchor_y_pct=50.0, max_samples=10)
            self.assertGreaterEqual(len(pts), 5)
            self.assertGreater(pts[-1]["x"], pts[0]["x"] + 0.12)  # tracked rightward motion cleanly!

            # 3. _validate_and_save_plan + _write_remotion_bundle stage component_layers, anchor_orbit, bg_mode, fg_3d_mode & mediaWidth/Height
            (tp / "remotion" / "src").mkdir(parents=True, exist_ok=True)
            studio = VideoStudio(base_dir=tp, data_dir=tp / "studio", remotion_dir=tp / "remotion")
            plan, _ = studio._validate_and_save_plan(
                raw_plan={
                    "title": "3D Car Headlight Orbit",
                    "template_id": "trailer_hype",
                    "scenes": [{
                        "kind": "image", "source": str(car_img),
                        "start_sec": 0.0, "end_sec": 4.0,
                        "bg_mode": "dimmed_blur",
                        "parallax_depth": 0.75,
                        "fg_3d_mode": "camera_orbit",
                        "component_layers": [{
                            "label": "left_headlight", "path": str(hl_png),
                            "anchor_x_pct": 27.1, "anchor_y_pct": 51.6, "mode": "glow_pulse", "pop_scale": 1.25,
                        }],
                        "anchor_orbit": {
                            "enabled": True, "anchor_label": "left_headlight",
                            "anchor_x_pct": 27.1, "anchor_y_pct": 51.6,
                            "radius_pct": 16.0, "speed_dps": 54.0, "direction": "cw",
                            "tilt_x_deg": 12.0, "tilt_y_deg": -8.0, "show_reticle": True,
                            "text": "GT 500",
                        },
                    }],
                },
                plan_id="plan_3dcar01", src_path="", images=[car_img], videos=[],
                fallback_tpl="trailer_hype", dur=4.0, assets=[],
                valid_ctx={"community_ids": set(), "mlt_filters": set(), "mlt_transitions": set()},
            )
            self.assertEqual(plan.scenes[0].fg_3d_mode, "camera_orbit")
            self.assertEqual(plan.scenes[0].bg_mode, "dimmed_blur")
            self.assertAlmostEqual(plan.scenes[0].parallax_depth, 0.75)
            ap = json.loads((tp / "remotion" / "src" / "active_plan.json").read_text(encoding="utf-8"))
            self.assertEqual(ap["scenes"][0]["mediaWidth"], 240)
            self.assertEqual(ap["scenes"][0]["mediaHeight"], 320)
            self.assertEqual(ap["scenes"][0]["component_layers"][0]["publicUrl"], "active_media/scene_0_comp_0.png")
            self.assertTrue((tp / "remotion" / "public" / "active_media" / "scene_0_comp_0.png").is_file())

    def test_gemini_omni_motion_gen_and_auto_enhance(self):
        import base64
        from core.motion_gen import _is_allowed_google_uri, generate_motion_clip

        self.assertTrue(_is_allowed_google_uri("https://generativelanguage.googleapis.com/v1beta/files/abc?alt=media"))
        self.assertFalse(_is_allowed_google_uri("https://evil.example.com/v1beta/files/abc?alt=media"))
        self.assertFalse(_is_allowed_google_uri("http://generativelanguage.googleapis.com/v1beta/files/abc"))

        with tempfile.TemporaryDirectory() as tmp:
            tp = Path(tmp)
            ref1 = tp / "car_a.png"
            ref2 = tp / "car_b.png"
            ref1.write_bytes(b"\x89PNG\r\n\x1a\n" + b"A" * 256)
            ref2.write_bytes(b"\x89PNG\r\n\x1a\n" + b"B" * 256)
            out_dir = tp / "clips"
            fake_mp4 = b"\x00\x00\x00\x18ftypmp42" + b"X" * 2048
            fake_b64 = base64.b64encode(fake_mp4).decode("ascii")

            # 1. Async polling: POST returns in_progress -> GET returns completed inline base64 MP4; auth via header only
            post_in_prog = MagicMock(status_code=200)
            post_in_prog.json.return_value = {"id": "inter_123", "status": "in_progress"}
            get_done = MagicMock(status_code=200)
            get_done.json.return_value = {"id": "inter_123", "status": "completed", "output_video": {"data": fake_b64}}

            with patch.dict("os.environ", {"GEMINI_API_KEY": "secret-gemini-test-key"}), \
                 patch("core.motion_gen.load_dotenv_file"), \
                 patch("core.motion_gen.requests.post", return_value=post_in_prog) as mock_post, \
                 patch("core.motion_gen.requests.get", return_value=get_done) as mock_get:
                res1 = generate_motion_clip(
                    prompt="Subtle 3D arc around car grille",
                    out_dir=out_dir,
                    image_path=ref1,
                    duration_sec=2.0,  # clamps to 3s
                    resolution="720p",
                    aspect_ratio="9:16",
                    poll_interval_sec=0.05,
                )
                self.assertTrue(res1["ok"])
                self.assertEqual(res1["status"], "completed")
                self.assertEqual(res1["duration_sec"], 3)
                self.assertTrue(Path(res1["path"]).is_file())
                self.assertEqual(mock_post.call_count, 1)
                self.assertEqual(mock_get.call_count, 1)
                # Header auth only — never query string!
                called_url = mock_post.call_args[0][0]
                self.assertNotIn("key=", called_url)
                self.assertEqual(mock_post.call_args[1]["headers"]["x-goog-api-key"], "secret-gemini-test-key")
                sent_body = mock_post.call_args[1]["json"]
                self.assertEqual(sent_body["response_format"]["type"], "video")
                self.assertEqual(sent_body["response_format"]["duration"], "3s")

                # 2. Second identical call hits SHA-256 cache without extra HTTP calls
                res_cached = generate_motion_clip(
                    prompt="Subtle 3D arc around car grille",
                    out_dir=out_dir,
                    image_path=ref1,
                    duration_sec=2.0,
                    resolution="720p",
                    aspect_ratio="9:16",
                )
                self.assertTrue(res_cached["ok"])
                self.assertEqual(res_cached["status"], "cached")
                self.assertEqual(mock_post.call_count, 1)

            # 3. Free Tier HTTP 429 returns clean quota_blocked without crashing or leaking key
            resp_429 = MagicMock(status_code=429, text="Rate limit exceeded (limit: 0 requests per day on Free Tier).")
            with patch.dict("os.environ", {"GEMINI_API_KEY": "secret-gemini-test-key"}), \
                 patch("core.motion_gen.load_dotenv_file"), \
                 patch("core.motion_gen.requests.post", return_value=resp_429):
                res_q = generate_motion_clip(prompt="Headlights ignite", out_dir=out_dir, image_path=ref2)
                self.assertFalse(res_q["ok"])
                self.assertEqual(res_q["status"], "quota_blocked")
                self.assertNotIn("secret-gemini-test-key", res_q["message"])

            # 4. auto_enhance_motion upgrades ONLY the hero scene selected by Director AI
            (tp / "remotion" / "src").mkdir(parents=True, exist_ok=True)
            studio = VideoStudio(base_dir=tp, data_dir=tp / "studio", remotion_dir=tp / "remotion")
            plan, _ = studio._validate_and_save_plan(
                raw_plan={
                    "title": "Two Scene Test",
                    "template_id": "trailer_hype",
                    "scenes": [
                        {"kind": "image", "source": str(ref1), "start_sec": 0.0, "end_sec": 3.0, "label": "Hero"},
                        {"kind": "image", "source": str(ref2), "start_sec": 3.0, "end_sec": 6.0, "label": "Still"},
                    ],
                },
                plan_id="plan_omni_test", src_path="", images=[ref1, ref2], videos=[],
                fallback_tpl="trailer_hype", dur=6.0, assets=[],
                valid_ctx={"community_ids": set(), "mlt_filters": set(), "mlt_transitions": set()},
            )
            fake_gen_path = str(Path(res1["path"]))
            with patch("core.motion_gen.plan_hero_motion_requests", return_value=[{
                "scene_index": 0, "shot_type": "3d_orbit", "prompt": "Smooth 3D arc",
                "duration_sec": 3, "resolution": "720p", "aspect_ratio": "9:16", "reason": "Hero shot",
            }]), patch("core.motion_gen.generate_motion_clip", return_value={
                "ok": True, "status": "completed", "path": fake_gen_path,
                "model": "gemini-omni-1.2-flash", "duration_sec": 3, "message": "Generated 3s clip",
            }):
                msg = studio.execute(action="auto_enhance_motion", plan_id=plan.plan_id, goal="Car promo")
            self.assertIn("[SUCCESS]", msg)
            updated = studio._load_plan(plan.plan_id)
            self.assertEqual(updated.scenes[0].kind, "video")
            self.assertEqual(updated.scenes[0].source, fake_gen_path)
            self.assertEqual(updated.scenes[1].kind, "image")
            self.assertEqual(updated.scenes[1].source, str(ref2))


if __name__ == "__main__":
    unittest.main()
