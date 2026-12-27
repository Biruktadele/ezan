"""
Local Video Editing Module for EZAN (FFmpeg + faster-whisper).

Capabilities (via `VideoEditor`):
  - info          : Probe duration, resolution, FPS, codecs & file size via ffprobe
  - trim          : Cut clip between start and end timestamps
  - resize        : Convert to vertical (9:16 Reels/TikTok/Shorts), square (1:1), 16:9, or 720p
  - extract_audio : Export MP3 or WAV audio track
  - concat        : Merge multiple video clips into one MP4
  - compress      : Shrink file size using H.264 CRF + AAC
  - speed         : Adjust playback speed (0.25x–4.0x) with audio pitch preserved
  - caption       : Transcribe speech with faster-whisper -> .srt + optional libass burn-in

Security:
  - Always executes ffmpeg/ffprobe with `shell=False` (argv lists).
  - Blocks sensitive credential/system paths via `validate_file_path`.
  - Refuses to overwrite the source file in place.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from config import STT_MODEL
from core.security import clamp_int, redact_secrets, validate_file_path

_ALLOWED_VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".mp3", ".wav", ".m4a", ".flac", ".ogg"}
_TIMESTAMP_RE = re.compile(r"^(?:\d{1,2}:)?\d{1,2}:\d{1,2}(?:\.\d+)?$|^\d+(?:\.\d+)?$")

_RESIZE_PRESETS: Dict[str, Tuple[str, str]] = {
    "vertical": ("scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920", "vertical"),
    "9:16": ("scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920", "9x16"),
    "reel": ("scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920", "reel"),
    "tiktok": ("scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920", "tiktok"),
    "shorts": ("scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920", "shorts"),
    "square": ("scale=1080:1080:force_original_aspect_ratio=increase,crop=1080:1080", "square"),
    "1:1": ("scale=1080:1080:force_original_aspect_ratio=increase,crop=1080:1080", "1x1"),
    "landscape": ("scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2", "landscape"),
    "16:9": ("scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2", "16x9"),
    "720p": ("scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2", "720p"),
}


def _validate_media_path(raw_path: str, base_dir: Path, must_exist: bool = True, mode: str = "read") -> Path:
    if not (raw_path or "").strip():
        raise ValueError("Media file path is required.")
    candidate = Path(raw_path).expanduser()
    if not candidate.is_absolute():
        candidate = (base_dir / candidate).resolve()
    else:
        candidate = candidate.resolve()

    # Reuse centralized credential/system path guard (allow user media dirs under home as well as workspace)
    allowed_root = Path.home() if str(candidate).startswith(str(Path.home())) else base_dir
    ok, safe_path, err = validate_file_path(str(candidate), base_dir=allowed_root, mode=mode)
    if not ok or safe_path is None:
        raise ValueError(err or f"Blocked unsafe path: {raw_path}")
    if must_exist and not safe_path.is_file():
        raise FileNotFoundError(f"Media file not found: {safe_path}")
    if safe_path.suffix.lower() not in _ALLOWED_VIDEO_EXTS:
        raise ValueError(f"Unsupported media extension '{safe_path.suffix}'. Allowed: {sorted(_ALLOWED_VIDEO_EXTS)}")
    return safe_path


def _validate_timestamp(ts: str) -> str:
    clean = str(ts or "").strip()
    if not clean or not _TIMESTAMP_RE.match(clean):
        raise ValueError(f"Invalid timestamp '{ts}'. Use seconds (e.g. '12.5') or HH:MM:SS.")
    return clean


def _default_output(src: Path, suffix: str, ext: Optional[str] = None) -> Path:
    out_ext = ext if ext else (src.suffix if src.suffix.lower() in {".mp4", ".mov", ".mkv", ".webm"} else ".mp4")
    return src.with_name(f"{src.stem}_{suffix}{out_ext}")


def _escape_ffmpeg_filter_path(path: Path) -> str:
    """Escape a filesystem path for FFmpeg's libass `subtitles=` filter argument."""
    s = str(path.resolve())
    for ch in ("\\", ":", "'", ",", "[", "]"):
        s = s.replace(ch, f"\\{ch}")
    return s


def _format_srt_time(seconds: float) -> str:
    total_ms = max(0, int(round(seconds * 1000)))
    hrs, rem = divmod(total_ms, 3_600_000)
    mins, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{ms:03d}"


def build_atempo_filter(speed: float) -> str:
    """Build a valid chained FFmpeg `atempo` filter string for any speed in [0.25, 4.0]."""
    val = max(0.25, min(4.0, float(speed)))
    factors: List[float] = []
    while val > 2.0:
        factors.append(2.0)
        val /= 2.0
    while val < 0.5:
        factors.append(0.5)
        val /= 0.5
    factors.append(val)
    return ",".join(f"atempo={f:.3f}" for f in factors)


def _format_bytes(num_bytes: int) -> str:
    size = float(max(0, num_bytes))
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"


class VideoEditor:
    """Safe, shell-free wrapper around local FFmpeg/FFprobe & faster-whisper."""

    def __init__(
        self,
        base_dir: Path,
        whisper_model_name: str = STT_MODEL,
        transcriber: Optional[Callable[[Path], List[Tuple[float, float, str]]]] = None,
        timeout: float = 300.0,
    ):
        self.base_dir = Path(base_dir).resolve()
        self.whisper_model_name = whisper_model_name
        self._transcriber = transcriber
        self.timeout = timeout

    def _ensure_bin(self, name: str) -> str:
        found = shutil.which(name)
        if not found:
            raise RuntimeError(f"'{name}' is not installed on this system.")
        return found

    def _run(self, argv: List[str]) -> subprocess.CompletedProcess:
        res = subprocess.run(
            argv,
            shell=False,
            capture_output=True,
            text=True,
            timeout=self.timeout,
        )
        if res.returncode != 0:
            err_tail = (res.stderr or res.stdout or "").strip()[-400:]
            raise RuntimeError(f"Command failed ({Path(argv[0]).name} exit {res.returncode}): {redact_secrets(err_tail)}")
        return res

    def _resolve_out(self, src: Path, output_path: str, suffix: str, ext: Optional[str] = None) -> Path:
        out = (
            _validate_media_path(output_path, self.base_dir, must_exist=False, mode="write")
            if (output_path or "").strip()
            else _default_output(src, suffix, ext=ext)
        )
        if out.resolve() == src.resolve():
            raise ValueError("Output path must differ from input file (refusing to overwrite source).")
        out.parent.mkdir(parents=True, exist_ok=True)
        return out

    def probe(self, input_path: str) -> Dict[str, Any]:
        src = _validate_media_path(input_path, self.base_dir)
        ffprobe = self._ensure_bin("ffprobe")
        res = self._run([
            ffprobe,
            "-v", "error",
            "-print_format", "json",
            "-show_format",
            "-show_streams",
            str(src),
        ])
        raw = json.loads(res.stdout or "{}")
        fmt = raw.get("format") or {}
        streams = raw.get("streams") or []
        v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
        a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
        fps = ""
        if v_stream and v_stream.get("avg_frame_rate"):
            num_den = str(v_stream["avg_frame_rate"]).split("/")
            if len(num_den) == 2 and float(num_den[1]) > 0:
                fps = f"{float(num_den[0]) / float(num_den[1]):.2f}"
        return {
            "path": str(src),
            "size": _format_bytes(int(fmt.get("size") or src.stat().st_size)),
            "duration_sec": round(float(fmt.get("duration") or 0.0), 2),
            "video": {
                "codec": v_stream.get("codec_name"),
                "width": v_stream.get("width"),
                "height": v_stream.get("height"),
                "fps": fps,
            } if v_stream else None,
            "audio": {
                "codec": a_stream.get("codec_name"),
                "sample_rate": a_stream.get("sample_rate"),
                "channels": a_stream.get("channels"),
            } if a_stream else None,
        }

    def trim(
        self,
        input_path: str,
        start: str,
        end: str = "",
        output_path: str = "",
        reencode: bool = False,
    ) -> Path:
        src = _validate_media_path(input_path, self.base_dir)
        start_ts = _validate_timestamp(start)
        end_ts = _validate_timestamp(end) if (end or "").strip() else ""
        out = self._resolve_out(src, output_path, "trimmed")
        ffmpeg = self._ensure_bin("ffmpeg")

        argv = [ffmpeg, "-y", "-i", str(src), "-ss", start_ts]
        if end_ts:
            argv.extend(["-to", end_ts])
        if reencode:
            argv.extend(["-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-c:a", "aac"])
        else:
            argv.extend(["-c", "copy"])
        argv.append(str(out))
        self._run(argv)
        return out

    def resize(self, input_path: str, preset: str = "vertical", output_path: str = "") -> Path:
        src = _validate_media_path(input_path, self.base_dir)
        key = (preset or "vertical").strip().lower()
        if key not in _RESIZE_PRESETS:
            raise ValueError(f"Unknown resize preset '{preset}'. Choose from: {', '.join(sorted(_RESIZE_PRESETS))}")
        vf, tag = _RESIZE_PRESETS[key]
        out = self._resolve_out(src, output_path, tag, ext=".mp4")
        ffmpeg = self._ensure_bin("ffmpeg")
        self._run([
            ffmpeg, "-y", "-i", str(src),
            "-vf", vf,
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
            "-c:a", "aac", "-movflags", "+faststart",
            str(out),
        ])
        return out

    def extract_audio(self, input_path: str, audio_format: str = "mp3", output_path: str = "") -> Path:
        src = _validate_media_path(input_path, self.base_dir)
        fmt = (audio_format or "mp3").strip().lower().lstrip(".")
        if fmt not in ("mp3", "wav"):
            raise ValueError("audio_format must be 'mp3' or 'wav'.")
        out = self._resolve_out(src, output_path, "audio", ext=f".{fmt}")
        ffmpeg = self._ensure_bin("ffmpeg")
        argv = [ffmpeg, "-y", "-i", str(src), "-vn"]
        if fmt == "wav":
            argv.extend(["-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1"])
        else:
            argv.extend(["-acodec", "libmp3lame", "-q:a", "2"])
        argv.append(str(out))
        self._run(argv)
        return out

    def concat(self, input_path: str, extra_paths: List[str], output_path: str = "") -> Path:
        first = _validate_media_path(input_path, self.base_dir)
        clips = [first] + [_validate_media_path(p, self.base_dir) for p in (extra_paths or [])]
        if len(clips) < 2:
            raise ValueError("concat requires at least 2 video files (input_path + extra_paths).")
        out = self._resolve_out(first, output_path, "merged", ext=".mp4")
        ffmpeg = self._ensure_bin("ffmpeg")

        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as tf:
            list_path = Path(tf.name)
            for clip in clips:
                escaped = str(clip).replace("'", "'\\''")
                tf.write(f"file '{escaped}'\n")
        try:
            self._run([
                ffmpeg, "-y", "-f", "concat", "-safe", "0",
                "-i", str(list_path),
                "-c", "copy",
                str(out),
            ])
        finally:
            try:
                list_path.unlink(missing_ok=True)
            except Exception:
                pass
        return out

    def compress(self, input_path: str, crf: int = 28, output_path: str = "") -> Path:
        src = _validate_media_path(input_path, self.base_dir)
        safe_crf = clamp_int(crf, default=28, min_val=18, max_val=35)
        out = self._resolve_out(src, output_path, f"crf{safe_crf}", ext=".mp4")
        ffmpeg = self._ensure_bin("ffmpeg")
        self._run([
            ffmpeg, "-y", "-i", str(src),
            "-c:v", "libx264", "-preset", "medium", "-crf", str(safe_crf),
            "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
            str(out),
        ])
        return out

    def change_speed(self, input_path: str, speed: float = 1.5, output_path: str = "") -> Path:
        src = _validate_media_path(input_path, self.base_dir)
        factor = float(speed)
        if not (0.25 <= factor <= 4.0):
            raise ValueError("speed must be between 0.25 and 4.0.")
        info = self.probe(str(src))
        out = self._resolve_out(src, output_path, f"{factor:.2f}x".replace(".", "p"), ext=".mp4")
        ffmpeg = self._ensure_bin("ffmpeg")

        argv = [ffmpeg, "-y", "-i", str(src), "-filter:v", f"setpts={1.0 / factor:.4f}*PTS"]
        if info.get("audio"):
            argv.extend(["-filter:a", build_atempo_filter(factor)])
        argv.extend(["-c:v", "libx264", "-preset", "veryfast", "-crf", "23", str(out)])
        self._run(argv)
        return out

    def _default_transcribe(self, audio_path: Path) -> List[Tuple[float, float, str]]:
        # Use CPU int8 by default so transcription never contends with qwen3.5:9b on 8 GB VRAM
        from faster_whisper import WhisperModel

        model = WhisperModel(self.whisper_model_name, device="cpu", compute_type="int8", cpu_threads=4)
        segments, _ = model.transcribe(str(audio_path), beam_size=1)
        return [(float(s.start), float(s.end), str(s.text).strip()) for s in segments if str(s.text).strip()]

    def caption(self, input_path: str, burn_in: bool = True, output_path: str = "") -> Dict[str, Any]:
        src = _validate_media_path(input_path, self.base_dir)
        srt_path = src.with_suffix(".srt")
        tmp_wav = Path(tempfile.gettempdir()) / f"ezan_cap_{os.getpid()}_{src.stem}.wav"
        ffmpeg = self._ensure_bin("ffmpeg")
        try:
            # Extract lightweight 16kHz mono WAV for Whisper
            self._run([
                ffmpeg, "-y", "-i", str(src), "-vn",
                "-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1",
                str(tmp_wav),
            ])
            transcribe_fn = self._transcriber or self._default_transcribe
            segments = transcribe_fn(tmp_wav)
        finally:
            try:
                tmp_wav.unlink(missing_ok=True)
            except Exception:
                pass

        if not segments:
            return {"srt_path": None, "video_path": None, "segments": 0}

        srt_lines: List[str] = []
        for idx, (st, en, txt) in enumerate(segments, start=1):
            srt_lines.append(f"{idx}\n{_format_srt_time(st)} --> {_format_srt_time(en)}\n{txt}\n")
        srt_path.write_text("\n".join(srt_lines), encoding="utf-8")

        video_out: Optional[Path] = None
        if burn_in:
            video_out = self._resolve_out(src, output_path, "captioned", ext=".mp4")
            escaped_srt = _escape_ffmpeg_filter_path(srt_path)
            style = "FontSize=20,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,Outline=2,Alignment=2,MarginV=36"
            self._run([
                ffmpeg, "-y", "-i", str(src),
                "-vf", f"subtitles='{escaped_srt}':force_style='{style}'",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
                "-c:a", "copy",
                str(video_out),
            ])
        return {"srt_path": str(srt_path), "video_path": str(video_out) if video_out else None, "segments": len(segments)}

    def execute_action(
        self,
        action: str,
        input_path: str,
        output_path: str = "",
        start: str = "",
        end: str = "",
        preset: str = "vertical",
        audio_format: str = "mp3",
        extra_paths: Optional[List[str]] = None,
        crf: int = 28,
        speed: float = 1.5,
        reencode: bool = False,
        burn_in: bool = True,
    ) -> str:
        act = (action or "info").strip().lower()
        try:
            if act == "info":
                return json.dumps(self.probe(input_path), indent=2)
            if act == "trim":
                out = self.trim(input_path, start=start, end=end, output_path=output_path, reencode=reencode)
                return f"[SUCCESS] Trimmed video saved to: {out}"
            if act == "resize":
                out = self.resize(input_path, preset=preset, output_path=output_path)
                return f"[SUCCESS] Resized video ({preset}) saved to: {out}"
            if act == "extract_audio":
                out = self.extract_audio(input_path, audio_format=audio_format, output_path=output_path)
                return f"[SUCCESS] Extracted audio saved to: {out}"
            if act == "concat":
                out = self.concat(input_path, extra_paths=extra_paths or [], output_path=output_path)
                return f"[SUCCESS] Merged video saved to: {out}"
            if act == "compress":
                out = self.compress(input_path, crf=crf, output_path=output_path)
                return f"[SUCCESS] Compressed video (CRF {crf}) saved to: {out}"
            if act == "speed":
                out = self.change_speed(input_path, speed=speed, output_path=output_path)
                return f"[SUCCESS] Speed-adjusted video ({speed}x) saved to: {out}"
            if act == "caption":
                res = self.caption(input_path, burn_in=burn_in, output_path=output_path)
                if not res["segments"]:
                    return "[NOTICE] No speech detected for captioning."
                if res["video_path"]:
                    return f"[SUCCESS] Generated {res['segments']} caption segments.\nSRT: {res['srt_path']}\nCaptioned video: {res['video_path']}"
                return f"[SUCCESS] Generated {res['segments']} caption segments.\nSRT: {res['srt_path']}"
            return (
                f"[ERROR] Unknown video_edit action '{action}'. "
                "Use: info, trim, resize, extract_audio, concat, compress, speed, or caption."
            )
        except Exception as exc:
            return f"[ERROR] video_edit ({act}) failed: {redact_secrets(str(exc))}"
