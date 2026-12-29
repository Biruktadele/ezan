"""
Tools Module (The Hands)
Autonomous execution capabilities for JARVIS on Arch Linux.
Provides system inspection, shell command execution, and file operations.
"""

import os
import sys
import shutil
import subprocess
from pathlib import Path
from typing import Dict, Any, List

from config import BASE_DIR
from core.security import (
    clamp_int,
    redact_secrets,
    validate_file_path,
    validate_process_name,
    validate_terminal_command,
)

# Retained for backwards compatibility / introspection
BLOCKED_PATTERNS = [
    "rm -rf /",
    "rm -rf /*",
    ":(){ :|:& };:",
    "mkfs",
    "> /dev/sda",
    "> /dev/nvme",
    "dd if=/dev/zero",
    "chmod -R 777 /",
    "shutdown",
    "reboot",
    "poweroff"
]


class JarvisTools:
    def __init__(self, workspace_dir: Path = BASE_DIR, session_memory=None):
        self.workspace_dir = Path(workspace_dir)
        self._eyes = None
        self._face_memory = None
        self._session_memory = session_memory
        self._browser = None
        self._skill_registry = None
        self._delegator = None
        self._vault = None
        self._monitor = None
        self._comms = None
        self._video_editor = None
        self._telegram = None
        self._gmail = None
        self._discord = None
        self._instagram = None
        self._tiktok = None
        self._reddit = None
        self._claude = None
        self._video_studio = None

    @property
    def video_editor(self):
        """Lazy-loaded VideoEditor for local FFmpeg + faster-whisper video editing."""
        if self._video_editor is None:
            from core.video_editor import VideoEditor
            self._video_editor = VideoEditor(base_dir=self.workspace_dir)
        return self._video_editor

    def video_edit(
        self,
        action: str,
        input_path: str,
        output_path: str = "",
        start: str = "",
        end: str = "",
        preset: str = "vertical",
        audio_format: str = "mp3",
        extra_paths: list | None = None,
        crf: int = 28,
        speed: float = 1.5,
        reencode: bool = False,
        burn_in: bool = True,
    ) -> str:
        return self.video_editor.execute_action(
            action=action,
            input_path=input_path,
            output_path=output_path,
            start=start,
            end=end,
            preset=preset,
            audio_format=audio_format,
            extra_paths=extra_paths,
            crf=crf,
            speed=speed,
            reencode=reencode,
            burn_in=burn_in,
        )

    @property
    def comms(self):
        """Lazy-loaded CommsManager for IMAP/SMTP email & draft-first DM handling."""
        if self._comms is None:
            from core.comms import CommsManager
            self._comms = CommsManager()
        return self._comms

    def triage_inbox(self, limit: int = 10, unread_only: bool = False, search_query: str = "", folder: str = "INBOX") -> str:
        return self.comms.triage_inbox(limit=limit, unread_only=unread_only, search_query=search_query, folder=folder)

    def read_email(self, uid: str, folder: str = "INBOX") -> str:
        return self.comms.read_email(uid=uid, folder=folder)

    def draft_message(
        self,
        channel: str,
        recipient: str,
        body: str,
        subject: str = "",
        cc: str = "",
        platform: str = "",
        reply_to_uid: str = "",
    ) -> str:
        return self.comms.draft_message(
            channel=channel,
            recipient=recipient,
            body=body,
            subject=subject,
            cc=cc,
            platform=platform,
            reply_to_uid=reply_to_uid,
        )

    def manage_drafts(self, action: str = "list", draft_id: str = "", channel: str = "", confirm: bool = False) -> str:
        return self.comms.manage_drafts(action=action, draft_id=draft_id, channel=channel, confirm=confirm)

    def triage_dms(self, platform: str = "all", limit: int = 10) -> str:
        return self.comms.triage_dms(platform=platform, limit=limit)

    @property
    def telegram(self):
        """Lazy-loaded secure TelegramSuite for full personal Telegram session control."""
        if self._telegram is None:
            from core.telegram_suite import TelegramSuite
            self._telegram = TelegramSuite(base_dir=self.workspace_dir)
        return self._telegram

    def telegram_control(
        self,
        action: str,
        chat: str = "",
        text: str = "",
        query: str = "",
        message_id: Optional[int] = None,
        target_chat: str = "",
        file_path: str = "",
        emoji: str = "",
        chat_type: str = "all",
        unread_only: bool = False,
        archived: bool = False,
        limit: int = 15,
        reply_to: Optional[int] = None,
        schedule_time: str = "",
        mute_hours: int = 0,
        revoke: bool = True,
        notify: bool = False,
        confirm: bool = False,
    ) -> str:
        return self.telegram.execute(
            action=action,
            chat=chat,
            text=text,
            query=query,
            message_id=message_id,
            target_chat=target_chat,
            file_path=file_path,
            emoji=emoji,
            chat_type=chat_type,
            unread_only=unread_only,
            archived=archived,
            limit=limit,
            reply_to=reply_to,
            schedule_time=schedule_time,
            mute_hours=mute_hours,
            revoke=revoke,
            notify=notify,
            confirm=confirm,
        )

    @property
    def gmail(self):
        """Lazy-loaded secure GmailSuite for full IMAP/SMTP Gmail control."""
        if self._gmail is None:
            from core.gmail_suite import GmailSuite
            self._gmail = GmailSuite(base_dir=self.workspace_dir)
        return self._gmail

    def gmail_control(
        self,
        action: str,
        to: str = "",
        cc: str = "",
        bcc: str = "",
        subject: str = "",
        body: str = "",
        uid: str = "",
        folder: str = "INBOX",
        target_folder: str = "",
        query: str = "",
        unread_only: bool = False,
        reply_all: bool = False,
        attachment_name: str = "",
        attachment_paths: Optional[List[str]] = None,
        limit: int = 10,
        confirm: bool = False,
    ) -> str:
        return self.gmail.execute(
            action=action,
            to=to,
            cc=cc,
            bcc=bcc,
            subject=subject,
            body=body,
            uid=uid,
            folder=folder,
            target_folder=target_folder,
            query=query,
            unread_only=unread_only,
            reply_all=reply_all,
            attachment_name=attachment_name,
            attachment_paths=attachment_paths,
            limit=limit,
            confirm=confirm,
        )

    @property
    def discord(self):
        """Lazy-loaded secure DiscordSuite for official Discord Bot API v10 control."""
        if self._discord is None:
            from core.discord_suite import DiscordSuite
            self._discord = DiscordSuite(base_dir=self.workspace_dir)
        return self._discord

    def discord_control(
        self,
        action: str,
        guild_id: str = "",
        channel_id: str = "",
        message_id: str = "",
        user_id: str = "",
        text: str = "",
        title: str = "",
        embed_description: str = "",
        file_path: str = "",
        emoji: str = "",
        limit: int = 15,
        reply_to: str = "",
        confirm: bool = False,
    ) -> str:
        return self.discord.execute(
            action=action,
            guild_id=guild_id,
            channel_id=channel_id,
            message_id=message_id,
            user_id=user_id,
            text=text,
            title=title,
            embed_description=embed_description,
            file_path=file_path,
            emoji=emoji,
            limit=limit,
            reply_to=reply_to,
            confirm=confirm,
        )

    @property
    def instagram(self):
        """Lazy-loaded secure InstagramSuite for official Meta Instagram Graph API v21.0."""
        if self._instagram is None:
            from core.instagram_suite import InstagramSuite
            self._instagram = InstagramSuite()
        return self._instagram

    def instagram_control(
        self,
        action: str,
        recipient_id: str = "",
        media_id: str = "",
        comment_id: str = "",
        text: str = "",
        caption: str = "",
        image_url: str = "",
        video_url: str = "",
        carousel_urls: Optional[List[str]] = None,
        limit: int = 10,
        confirm: bool = False,
    ) -> str:
        return self.instagram.execute(
            action=action,
            recipient_id=recipient_id,
            media_id=media_id,
            comment_id=comment_id,
            text=text,
            caption=caption,
            image_url=image_url,
            video_url=video_url,
            carousel_urls=carousel_urls,
            limit=limit,
            confirm=confirm,
        )

    @property
    def tiktok(self):
        """Lazy-loaded secure TikTokSuite for official TikTok Open API v2."""
        if self._tiktok is None:
            from core.tiktok_suite import TikTokSuite
            self._tiktok = TikTokSuite(base_dir=self.workspace_dir)
        return self._tiktok

    def tiktok_control(
        self,
        action: str,
        title: str = "",
        file_path: str = "",
        video_url: str = "",
        privacy_level: str = "SELF_ONLY",
        publish_id: str = "",
        disable_comment: bool = False,
        disable_duet: bool = False,
        disable_stitch: bool = False,
        limit: int = 10,
        confirm: bool = False,
    ) -> str:
        return self.tiktok.execute(
            action=action,
            title=title,
            file_path=file_path,
            video_url=video_url,
            privacy_level=privacy_level,
            publish_id=publish_id,
            disable_comment=disable_comment,
            disable_duet=disable_duet,
            disable_stitch=disable_stitch,
            limit=limit,
            confirm=confirm,
        )

    @property
    def reddit(self):
        """Lazy-loaded secure RedditSuite for official Reddit OAuth2 REST API."""
        if self._reddit is None:
            from core.reddit_suite import RedditSuite
            self._reddit = RedditSuite()
        return self._reddit

    def reddit_control(
        self,
        action: str,
        subreddit: str = "",
        title: str = "",
        text: str = "",
        url: str = "",
        thing_id: str = "",
        to_user: str = "",
        subject: str = "",
        query: str = "",
        sort: str = "hot",
        inbox_filter: str = "unread",
        direction: int = 1,
        flair_id: str = "",
        nsfw: bool = False,
        spoiler: bool = False,
        limit: int = 10,
        confirm: bool = False,
    ) -> str:
        return self.reddit.execute(
            action=action,
            subreddit=subreddit,
            title=title,
            text=text,
            url=url,
            thing_id=thing_id,
            to_user=to_user,
            subject=subject,
            query=query,
            sort=sort,
            inbox_filter=inbox_filter,
            direction=direction,
            flair_id=flair_id,
            nsfw=nsfw,
            spoiler=spoiler,
            limit=limit,
            confirm=confirm,
        )

    @property
    def claude(self):
        """Lazy-loaded secure ClaudeBridge for Commander -> Claude Code delegation."""
        if self._claude is None:
            from core.claude_bridge import ClaudeBridge
            self._claude = ClaudeBridge(base_dir=self.workspace_dir)
        return self._claude

    def claude_delegate(
        self,
        prompt: str,
        mode: str = "read",
        cwd: str = "",
        model: str = "",
        timeout: int = 120,
        confirm: bool = False,
    ) -> str:
        return self.claude.delegate(
            prompt=prompt,
            mode=mode,
            cwd=cwd,
            model=model,
            timeout=timeout,
            confirm=confirm,
        )

    @property
    def video_studio(self):
        """Lazy-loaded Option C AI Video Studio (FFmpeg + Gemini + Kdenlive + Remotion)."""
        if self._video_studio is None:
            from core.video_studio import VideoStudio
            self._video_studio = VideoStudio(base_dir=self.workspace_dir)
        return self._video_studio

    def video_studio_run(
        self,
        action: str,
        input_path: str = "",
        extra_paths: Optional[List[str]] = None,
        goal: str = "",
        template_id: str = "",
        plan_id: str = "",
        asset_type: str = "",
        mood: str = "",
        tags: str = "",
        license_info: str = "owned",
        title: str = "",
        headline: str = "",
        subheadline: str = "",
        cta_text: str = "",
        accent_color: str = "#00E5FF",
        feedback: str = "",
        quality: str = "preview",
        audio_path: str = "",
    ) -> str:
        return self.video_studio.execute(
            action=action,
            input_path=input_path,
            extra_paths=extra_paths,
            goal=goal,
            template_id=template_id,
            plan_id=plan_id,
            asset_type=asset_type,
            mood=mood,
            tags=tags,
            license_info=license_info,
            title=title,
            headline=headline,
            subheadline=subheadline,
            cta_text=cta_text,
            accent_color=accent_color,
            feedback=feedback,
            quality=quality,
            audio_path=audio_path,
        )

    @property
    def vault(self):
        """Lazy-loaded ObsidianVault for sandboxed Markdown notes access."""
        if self._vault is None:
            from core.notes import ObsidianVault
            self._vault = ObsidianVault()
        return self._vault

    @property
    def monitor(self):
        """Lazy-loaded JarvisMonitorDaemon for health alerts & reminders."""
        if self._monitor is None:
            from core.daemon import JarvisMonitorDaemon
            self._monitor = JarvisMonitorDaemon()
        return self._monitor

    @property
    def delegator(self):
        """Lazy-loaded TaskDelegator for parallel sub-worker orchestration."""
        if self._delegator is None:
            from core.delegation import TaskDelegator
            self._delegator = TaskDelegator(tools_executor=self.execute, max_workers=3)
        return self._delegator

    @property
    def skill_registry(self):
        """Lazy-loaded SkillRegistry for declarative custom skills."""
        if self._skill_registry is None:
            from core.skill_registry import SkillRegistry
            self._skill_registry = SkillRegistry()
        return self._skill_registry

    @property
    def browser(self):
        """Lazy-loaded JarvisBrowser instance for headless web research."""
        if self._browser is None:
            from core.browser import JarvisBrowser
            self._browser = JarvisBrowser()
        return self._browser

    @property
    def eyes(self):
        """Lazy-loaded Eyes instance to prevent overhead on startup."""
        if self._eyes is None:
            from core.eyes import JarvisEyes
            self._eyes = JarvisEyes()
        return self._eyes

    @property
    def face_memory(self):
        """Lazy-loaded FaceMemory instance for biometric identity recognition."""
        if self._face_memory is None:
            from core.face_memory import FaceMemory
            self._face_memory = FaceMemory()
        return self._face_memory

    @property
    def session_memory(self):
        """Lazy-loaded SessionMemoryManager for episodic memory & session checkpoints."""
        if self._session_memory is None:
            from core.session_memory import SessionMemoryManager
            self._session_memory = SessionMemoryManager()
        return self._session_memory

    def remember_memory(self, fact: str, category: str = "fact") -> str:
        """Store an important fact, preference, or milestone into long-term episodic memory."""
        ep_id = self.session_memory.record_episode(content=fact, kind=category or "fact", importance=1.2)
        if not ep_id:
            return "[ERROR] Cannot store an empty memory."
        return f"[SUCCESS] Stored in episodic memory ({ep_id}): {fact}"

    def recall_memories(self, query: str, top_k: int = 5) -> str:
        """Search long-term episodic memories and past session summaries."""
        memories = self.session_memory.recall_episodes(query=query, top_k=top_k)
        if not memories:
            # Fallback to listing recent episodes if query matched nothing
            recent = self.session_memory.list_episodes(limit=top_k)
            if not recent:
                return "No episodic memories recorded yet."
            lines = ["No exact match; most recent episodic memories:"]
            for m in recent:
                lines.append(f"- [{m['kind']}] {m['content']}")
            return "\n".join(lines)
        lines = [f"Recalled {len(memories)} relevant episodic memory(ies):"]
        for m in memories:
            lines.append(f"- [{m['kind']}] {m['content']} (id: {m['episode_id']})")
        return "\n".join(lines)

    def list_past_sessions(self, limit: int = 10) -> str:
        """List saved conversation session checkpoints."""
        import time
        sessions = self.session_memory.list_sessions(limit=limit)
        if not sessions:
            return "No saved conversation sessions found."
        lines = ["Saved Conversation Sessions:"]
        for s in sessions:
            ts = time.strftime("%Y-%m-%d %H:%M", time.localtime(s["updated_at"]))
            lines.append(
                f"- {s['session_id']} | \"{s['title']}\" | {s['turn_count']} turns | ~{s['token_estimate']} tok | {ts}"
            )
        return "\n".join(lines)

    def git_auto_commit(
        self,
        repo_path: str = ".",
        dry_run: bool = True,
        stage_all: bool = True,
    ) -> str:
        """Inspect Git diff and synthesize a Conventional Commit (dry-run preview by default)."""
        from core.dev_skills import git_auto_commit as _git_auto_commit
        return _git_auto_commit(
            repo_path=repo_path,
            dry_run=dry_run,
            stage_all=stage_all,
            base_dir=self.workspace_dir,
        )

    def review_code(self, target_path: str = ".", mode: str = "diff") -> str:
        """Review a file or Git diff for bugs, security risks, and edge cases."""
        from core.dev_skills import review_code as _review_code
        return _review_code(
            target_path=target_path,
            mode=mode,
            base_dir=self.workspace_dir,
        )

    def browse_url(self, url: str, extract: str = "text", screenshot: bool = False) -> str:
        """Fetch and read a webpage headlessly via Playwright."""
        return self.browser.browse_url(url=url, extract=extract, screenshot=screenshot)

    def web_search(self, query: str, max_results: int = 5) -> str:
        """Search the web headlessly and return top titles, URLs, and snippets."""
        return self.browser.web_search(query=query, max_results=max_results)

    def list_custom_skills(self) -> str:
        """List all installed custom skills discovered under skills/."""
        return self.skill_registry.list_skills()

    def run_custom_skill(self, skill_name: str, arguments: Dict[str, Any] = None) -> str:
        """Run an installed custom skill by name with optional JSON arguments."""
        return self.skill_registry.run_skill(skill_name=skill_name, arguments=arguments)

    def delegate_task(
        self,
        role: str = "research",
        task: str = "",
        target: str = "",
        subtasks: List[Dict[str, Any]] = None,
    ) -> str:
        """Delegate a single task or parallel workflow to specialized JARVIS sub-workers."""
        if subtasks:
            return self.delegator.run_workflow(subtasks=subtasks)
        return self.delegator.delegate(role=role, task=task, target=target)

    def search_notes(self, query: str, limit: int = 6) -> str:
        """Search Biruk's Obsidian vault by title or note body."""
        return self.vault.search_notes(query=query, limit=limit)

    def read_note(self, note_path: str) -> str:
        """Read a Markdown note from Biruk's Obsidian vault."""
        return self.vault.read_note(note_path=note_path)

    def append_note(self, note_path: str, content: str, heading: str = "") -> str:
        """Append a timestamped entry to an Obsidian vault note."""
        return self.vault.append_note(note_path=note_path, content=content, heading=heading)

    def manage_reminder(
        self,
        action: str = "list",
        message: str = "",
        in_minutes: float = None,
        at_time: str = "",
        reminder_id: str = "",
    ) -> str:
        """Add, list, or remove scheduled JARVIS reminders."""
        act = (action or "list").strip().lower()
        store = self.monitor.reminders
        if act == "add":
            try:
                entry = store.add_reminder(message=message, in_minutes=in_minutes, at_time=at_time or None)
                return f"Reminder scheduled ({entry['id']}): **{entry['message']}** at `{entry['due_at']}`."
            except Exception as exc:
                return f"[ERROR] Could not schedule reminder: {exc}"
        if act == "remove":
            ok = store.remove_reminder(reminder_id)
            return f"Removed reminder `{reminder_id}`." if ok else f"Reminder `{reminder_id}` not found."
        items = store.list_reminders()
        if not items:
            return "No active reminders scheduled."
        lines = ["Active reminders:"]
        for it in items:
            lines.append(f"- `{it['id']}` — **{it['message']}** (due `{it['due_at']}`)")
        return "\n".join(lines)

    def get_proactive_alerts(self, notify: bool = False) -> str:
        """Check live system health thresholds (Ollama, GPU temp/VRAM, CPU/RAM/Disk, battery)."""
        alerts = self.monitor.check_once(notify=notify)
        if not alerts:
            return "All monitored systems are healthy (Ollama, RTX 4070, CPU, RAM, disk, battery)."
        lines = ["Active proactive alerts:"]
        for a in alerts:
            lines.append(f"- **{a['title']}** ({a['level']}): {a['message']}")
        return "\n".join(lines)

    def remember_face(self, name: str = "Biruk", title: str = "Commander") -> str:
        """Enroll the current face in front of the camera into persistent face memory."""
        success, frame, msg = self.eyes.capture_camera_frame()
        if not success or frame is None:
            return f"[ERROR] Could not access camera frame: {msg}"

        res = self.face_memory.enroll_face(name=name, frame=frame, title=title)
        if res["success"]:
            return f"[SUCCESS] {res['message']} (Samples in database: {res['samples_count']})"
        else:
            return f"[ERROR] {res['message']}"

    def list_known_faces(self) -> str:
        """List all identities currently stored in biometric face memory."""
        faces = self.face_memory.list_known_faces()
        if not faces:
            return "No faces currently registered in face memory."
        lines = ["Registered Facial Biometric Profiles:"]
        for f in faces:
            lines.append(f"- {f['name']} ({f['title']}) · Samples: {f['samples_count']} · Enrolled: {f['enrolled_at']}")
        return "\n".join(lines)

    def git_auto_commit(
        self,
        repo_path: str = ".",
        dry_run: bool = True,
        stage_all: bool = True,
    ) -> str:
        """Inspect Git diff and synthesize a Conventional Commit (dry-run preview by default)."""
        from core.dev_skills import git_auto_commit as _git_auto_commit
        return _git_auto_commit(
            repo_path=repo_path,
            dry_run=dry_run,
            stage_all=stage_all,
            base_dir=self.workspace_dir,
        )

    def review_code(self, target_path: str = ".", mode: str = "diff") -> str:
        """Review a file or Git diff for bugs, security risks, and edge cases."""
        from core.dev_skills import review_code as _review_code
        return _review_code(
            target_path=target_path,
            mode=mode,
            base_dir=self.workspace_dir,
        )

    def browse_url(self, url: str, extract: str = "text", screenshot: bool = False) -> str:
        """Fetch and read a webpage headlessly via Playwright."""
        return self.browser.browse_url(url=url, extract=extract, screenshot=screenshot)

    def web_search(self, query: str, max_results: int = 5) -> str:
        """Search the web headlessly and return top titles, URLs, and snippets."""
        return self.browser.web_search(query=query, max_results=max_results)

    def list_custom_skills(self) -> str:
        """List all installed custom skills discovered under skills/."""
        return self.skill_registry.list_skills()

    def run_custom_skill(self, skill_name: str, arguments: Dict[str, Any] = None) -> str:
        """Run an installed custom skill by name with optional JSON arguments."""
        return self.skill_registry.run_skill(skill_name=skill_name, arguments=arguments)

    def forget_face(self, name: str) -> str:
        """Remove a face from biometric memory."""
        if self.face_memory.forget_face(name):
            return f"[SUCCESS] Removed biometric profile for '{name}'."
        return f"[ERROR] Identity '{name}' was not found in face registry."

    def see_camera(self, device_index: int = 0, question: str = "") -> str:
        """Capture a webcam frame and run YOLO object detection, pose analysis, and visual Q&A."""
        return self.eyes.see_camera(device_index=device_index, question=question)

    def see_screen(self) -> str:
        """Capture the desktop screen and run YOLO visual inspection."""
        return self.eyes.see_screen()

    def get_system_status(self) -> Dict[str, Any]:
        """Inspect GPU, RAM, Disk, and CPU statistics."""
        status = {}

        # 1. GPU Inspection (NVIDIA RTX 4070)
        try:
            gpu_cmd = [
                "nvidia-smi",
                "--query-gpu=name,memory.total,memory.used,memory.free,temperature.gpu,utilization.gpu",
                "--format=csv,noheader,nounits"
            ]
            res = subprocess.run(gpu_cmd, capture_output=True, text=True, timeout=5)
            if res.returncode == 0 and res.stdout.strip():
                parts = [p.strip() for p in res.stdout.strip().split(",")]
                if len(parts) >= 6:
                    status["gpu"] = {
                        "model": parts[0],
                        "memory_total_mb": int(round(float(parts[1]))),
                        "memory_used_mb": int(round(float(parts[2]))),
                        "memory_free_mb": int(round(float(parts[3]))),
                        "temperature_c": round(float(parts[4]), 1),
                        "utilization_pct": int(round(float(parts[5]))),
                    }
        except Exception as e:
            status["gpu_error"] = str(e)

        # 2. RAM Inspection
        try:
            import psutil
            mem = psutil.virtual_memory()
            status["ram"] = {
                "total_gb": round(mem.total / (1024 ** 3), 2),
                "used_gb": round(mem.used / (1024 ** 3), 2),
                "available_gb": round(mem.available / (1024 ** 3), 2),
                "percent_used": mem.percent
            }
        except ImportError:
            # Fallback to free -m if psutil is not installed
            res = subprocess.run(["free", "-m"], capture_output=True, text=True, timeout=5)
            status["ram_raw"] = res.stdout.strip()

        # 3. Disk Inspection
        try:
            total, used, free = shutil.disk_usage(str(self.workspace_dir))
            status["disk"] = {
                "total_gb": round(total / (1024 ** 3), 2),
                "used_gb": round(used / (1024 ** 3), 2),
                "free_gb": round(free / (1024 ** 3), 2),
                "percent_used": round((used / total) * 100, 1)
            }
        except Exception as e:
            status["disk_error"] = str(e)

        # 4. CPU Load
        try:
            load1, load5, load15 = os.getloadavg()
            status["cpu_load"] = {"1min": load1, "5min": load5, "15min": load15}
        except Exception:
            pass

        return status

    def run_terminal_command(self, command: str) -> str:
        """Run a shell command on Arch Linux safely with validation, redaction, timeout, and output capture."""
        is_safe, reason = validate_terminal_command(command)
        if not is_safe:
            return f"[SAFETY ERROR] Command blocked for safety: {reason}."

        cmd_clean = command.strip()

        try:
            result = subprocess.run(
                cmd_clean,
                shell=True,
                cwd=str(self.workspace_dir),
                capture_output=True,
                text=True,
                timeout=30
            )

            stdout = redact_secrets(result.stdout.strip())
            stderr = redact_secrets(result.stderr.strip())
            code = result.returncode

            output_lines = [f"Exit Code: {code}"]
            if stdout:
                output_lines.append(f"STDOUT:\n{stdout}")
            if stderr:
                output_lines.append(f"STDERR:\n{stderr}")
            if not stdout and not stderr:
                output_lines.append("(No output produced)")

            full_output = "\n".join(output_lines)
            # Truncate if very large
            if len(full_output) > 4000:
                full_output = full_output[:4000] + "\n...[Output truncated at 4000 chars]"
            return full_output

        except subprocess.TimeoutExpired:
            return "[ERROR] Command timed out after 30 seconds."
        except Exception as e:
            return f"[ERROR] Failed to execute command: {str(e)}"

    def list_directory(self, path: str = ".") -> str:
        """List files and folders in a specified directory."""
        ok, target, err = validate_file_path(path, self.workspace_dir, mode="list")
        if not ok or target is None:
            return f"[SAFETY ERROR] {err}"
        if not target.exists():
            return f"[ERROR] Directory does not exist: {path}"
        if not target.is_dir():
            return f"[ERROR] Path is not a directory: {path}"

        items = []
        try:
            for entry in sorted(target.iterdir()):
                item_type = "DIR " if entry.is_dir() else "FILE"
                size = f"{entry.stat().st_size} B" if entry.is_file() else "-"
                items.append(f"{item_type:4} | {size:>10} | {entry.name}")
            return "\n".join(items) if items else "(Empty directory)"
        except Exception as e:
            return f"[ERROR] Could not list directory: {e}"

    def read_file(self, path: str, max_lines: int = 150) -> str:
        """Read content of a text file with path checks and secret redaction."""
        ok, target, err = validate_file_path(path, self.workspace_dir, mode="read")
        if not ok or target is None:
            return f"[SAFETY ERROR] {err}"
        if not target.exists():
            return f"[ERROR] File does not exist: {path}"
        if not target.is_file():
            return f"[ERROR] Target is not a file: {path}"

        safe_max = clamp_int(max_lines, default=150, min_val=1, max_val=1000)
        try:
            with open(target, "r", encoding="utf-8", errors="replace") as f:
                lines = [f.readline() for _ in range(safe_max)]
                content = "".join(lines)
                if f.readline():  # If there is more content
                    content += f"\n... [Truncated after {safe_max} lines]"
                return redact_secrets(content)
        except Exception as e:
            return f"[ERROR] Failed reading file: {e}"

    def write_file(self, path: str, content: str) -> str:
        """Write text content to a file with system-directory and credential-file guards."""
        ok, target, err = validate_file_path(path, self.workspace_dir, mode="write")
        if not ok or target is None:
            return f"[SAFETY ERROR] {err}"
        if not isinstance(content, str):
            return "[ERROR] File content must be a string."
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            with open(target, "w", encoding="utf-8") as f:
                f.write(content)
            return f"[SUCCESS] File written successfully: {path} ({len(content)} characters)"
        except Exception as e:
            return f"[ERROR] Failed writing file: {e}"

    def open_application(self, app_name: str) -> str:
        """
        Intelligently open any desktop application on Arch Linux / Hyprland.
        Resolves common aliases, .desktop entries (with fuzzy typo matching), and spawns detached.
        """
        import difflib
        import shlex
        import time

        name_clean = app_name.strip().lower()

        # Known common aliases
        ALIAS_MAP = {
            "obsidian": "obsidian",
            "notes": "obsidian",
            "code": "code",
            "vs code": "code",
            "vscode": "code",
            "editor": "code",
            "chrome": "google-chrome",
            "google chrome": "google-chrome",
            "chromium": "chromium",
            "firefox": "firefox",
            "browser": "chromium" if shutil.which("chromium") else "google-chrome",
            "terminal": "kitty",
            "kitty": "kitty",
            "btop": "kitty -e btop",
            "task manager": "kitty -e btop",
            "files": "thunar",
            "file manager": "thunar",
            "thunar": "thunar",
            "telegram": "telegram-desktop",
            "discord": "discord",
            "spotify": "spotify",
            "vlc": "vlc",
            "blender": "blender",
            "calculator": "gnome-calculator",
            "pong": f"{sys.executable} games/cyber_pong.py",
            "cyberpong": f"{sys.executable} games/cyber_pong.py",
            "game": f"{sys.executable} games/cyber_pong.py",
            "2048": f"{sys.executable} games/game_2048.py",
            "play 2048": f"{sys.executable} games/game_2048.py",
            "online game": f"{sys.executable} games/game_2048.py",
            "online games": f"{sys.executable} games/game_2048.py",
        }

        cmd_to_run = ALIAS_MAP.get(name_clean)

        # Check if direct binary exists in PATH
        if not cmd_to_run and shutil.which(name_clean):
            cmd_to_run = name_clean

        # Build .desktop index (stem & Name=) for exact, substring, and fuzzy matching
        desktop_entries = {}
        if not cmd_to_run:
            desktop_dirs = [
                Path("/usr/share/applications"),
                Path.home() / ".local/share/applications",
            ]
            for d in desktop_dirs:
                if not d.exists():
                    continue
                for f in d.glob("*.desktop"):
                    stem = f.stem.lower()
                    desktop_entries[stem] = f"gtk-launch {f.name}"
                    try:
                        for line in f.read_text(encoding="utf-8", errors="ignore").splitlines():
                            if line.startswith("Name="):
                                disp = line.split("=", 1)[1].strip().lower()
                                if disp:
                                    desktop_entries[disp] = f"gtk-launch {f.name}"
                                break
                    except Exception:
                        pass

            # Exact or substring match in .desktop entries
            for key, launch_cmd in desktop_entries.items():
                if name_clean == key or name_clean in key:
                    cmd_to_run = launch_cmd
                    break

        # Fuzzy match against aliases and .desktop names (handles typos like "obsidina" / "obisdin")
        if not cmd_to_run:
            all_candidates = {**{k: v for k, v in ALIAS_MAP.items()}, **desktop_entries}
            matches = difflib.get_close_matches(name_clean, list(all_candidates.keys()), n=1, cutoff=0.62)
            if matches:
                cmd_to_run = all_candidates[matches[0]]

        if not cmd_to_run:
            return f"[ERROR] Could not find installed application matching '{app_name}'."

        # Parse command into argv list (shell=False eliminates shell injection)
        try:
            argv = shlex.split(cmd_to_run)
        except ValueError as e:
            return f"[ERROR] Invalid launch command for '{app_name}': {e}"
        if not argv:
            return f"[ERROR] Empty launch command for '{app_name}'."
        exe_token = argv[0]
        if not Path(exe_token).exists() and not shutil.which(exe_token):
            return f"[ERROR] Application executable '{exe_token}' for '{app_name}' is not installed."

        try:
            # Spawn detached on Wayland/Hyprland session without invoking a shell
            proc = subprocess.Popen(
                argv,
                shell=False,
                cwd=str(self.workspace_dir),
                start_new_session=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
            )
            time.sleep(0.15)
            ret = proc.poll()
            if ret is not None and ret != 0:
                return f"[ERROR] '{app_name}' exited immediately with code {ret} (Command: {cmd_to_run})."

            # Send native Hyprland desktop alert
            try:
                subprocess.run(
                    ["hyprctl", "notify", "1", "3000", "rgb(00ffa3)", f"EZAN: Launched {app_name}, sir!"],
                    capture_output=True,
                    timeout=2,
                )
            except Exception:
                pass

            return f"[SUCCESS] Launched application: {app_name} (Command: {cmd_to_run})"
        except Exception as e:
            return f"[ERROR] Failed to open {app_name}: {e}"

    def list_open_windows(self) -> str:
        """List all currently active windows and workspaces on Hyprland."""
        try:
            import json
            res = subprocess.run(["hyprctl", "clients", "-j"], capture_output=True, text=True, timeout=3)
            if res.returncode == 0 and res.stdout.strip():
                clients = json.loads(res.stdout)
                lines = []
                for c in clients:
                    title = c.get("title", "Untitled")
                    cls = c.get("class", "Unknown")
                    ws = c.get("workspace", {}).get("name", "?")
                    lines.append(f"- [{cls}] '{title}' (Workspace {ws})")
                return "Active Desktop Windows:\n" + ("\n".join(lines) if lines else "(No windows open)")
            return "[NOTICE] No active windows detected."
        except Exception as e:
            return f"[ERROR] Could not query desktop windows: {e}"

    def close_application(self, app_name: str) -> str:
        """Close an application by process name with safety guards."""
        ok, err = validate_process_name(app_name)
        if not ok:
            return f"[SAFETY ERROR] {err}"
        name_clean = app_name.strip()
        try:
            res = subprocess.run(["pkill", "-f", "--", name_clean], capture_output=True, text=True, timeout=3)
            if res.returncode == 0:
                return f"[SUCCESS] Sent terminate signal to application matching '{name_clean}'."
            return f"[NOTICE] No running application matched '{name_clean}'."
        except Exception as e:
            return f"[ERROR] Failed to close {name_clean}: {e}"

    def execute(self, tool_name: str, arguments: Dict[str, Any]) -> str:
        """Dispatch a tool call by name with sanitized dictionary arguments."""
        if not isinstance(arguments, dict):
            arguments = {}
        if tool_name == "get_system_status":
            import json
            return json.dumps(self.get_system_status(), indent=2)
        elif tool_name == "run_terminal_command":
            cmd = arguments.get("command", "")
            return self.run_terminal_command(cmd)
        elif tool_name == "list_directory":
            p = arguments.get("path", ".")
            return self.list_directory(p)
        elif tool_name == "read_file":
            p = arguments.get("path", "")
            max_l = clamp_int(arguments.get("max_lines", 150), default=150, min_val=1, max_val=1000)
            return self.read_file(p, max_lines=max_l)
        elif tool_name == "write_file":
            p = arguments.get("path", "")
            c = arguments.get("content", "")
            return self.write_file(p, c)
        elif tool_name == "see_camera":
            dev_idx = clamp_int(arguments.get("device_index", 0), default=0, min_val=0, max_val=16)
            q = arguments.get("question", "")
            return self.see_camera(device_index=dev_idx, question=q)
        elif tool_name == "see_screen":
            return self.see_screen()
        elif tool_name == "open_application":
            app = arguments.get("app_name", "")
            return self.open_application(app)
        elif tool_name == "list_open_windows":
            return self.list_open_windows()
        elif tool_name == "close_application":
            app = arguments.get("app_name", "")
            return self.close_application(app)
        elif tool_name == "remember_face":
            name = arguments.get("name", "Biruk")
            title = arguments.get("title", "Commander")
            return self.remember_face(name=name, title=title)
        elif tool_name == "list_known_faces":
            return self.list_known_faces()
        elif tool_name == "forget_face":
            name = arguments.get("name", "")
            return self.forget_face(name=name)
        elif tool_name == "remember_memory":
            fact = arguments.get("fact", "")
            category = arguments.get("category", "fact")
            return self.remember_memory(fact=fact, category=category)
        elif tool_name == "recall_memories":
            query = arguments.get("query", "")
            top_k = clamp_int(arguments.get("top_k", 5), default=5, min_val=1, max_val=20)
            return self.recall_memories(query=query, top_k=top_k)
        elif tool_name == "list_past_sessions":
            limit = clamp_int(arguments.get("limit", 10), default=10, min_val=1, max_val=50)
            return self.list_past_sessions(limit=limit)
        elif tool_name == "git_auto_commit":
            repo_path = arguments.get("repo_path", ".")
            dry_run = bool(arguments.get("dry_run", True))
            stage_all = bool(arguments.get("stage_all", True))
            return self.git_auto_commit(repo_path=repo_path, dry_run=dry_run, stage_all=stage_all)
        elif tool_name == "review_code":
            target_path = arguments.get("target_path", ".")
            mode = arguments.get("mode", "diff")
            return self.review_code(target_path=target_path, mode=mode)
        elif tool_name == "browse_url":
            url = arguments.get("url", "")
            extract = arguments.get("extract", "text")
            screenshot = bool(arguments.get("screenshot", False))
            return self.browse_url(url=url, extract=extract, screenshot=screenshot)
        elif tool_name == "web_search":
            query = arguments.get("query", "")
            max_results = clamp_int(arguments.get("max_results", 5), default=5, min_val=1, max_val=15)
            return self.web_search(query=query, max_results=max_results)
        elif tool_name == "list_custom_skills":
            return self.list_custom_skills()
        elif tool_name == "run_custom_skill":
            skill_name = arguments.get("skill_name", "")
            skill_args = arguments.get("arguments")
            return self.run_custom_skill(skill_name=skill_name, arguments=skill_args if isinstance(skill_args, dict) else {})
        elif tool_name == "delegate_task":
            role = arguments.get("role", "research")
            task = arguments.get("task", "")
            target = arguments.get("target", "")
            subtasks = arguments.get("subtasks")
            return self.delegate_task(role=role, task=task, target=target, subtasks=subtasks)
        elif tool_name == "search_notes":
            return self.search_notes(query=arguments.get("query", ""), limit=clamp_int(arguments.get("limit", 6), default=6, min_val=1, max_val=30))
        elif tool_name == "read_note":
            return self.read_note(note_path=arguments.get("note_path", ""))
        elif tool_name == "append_note":
            return self.append_note(
                note_path=arguments.get("note_path", ""),
                content=arguments.get("content", ""),
                heading=arguments.get("heading", ""),
            )
        elif tool_name == "manage_reminder":
            return self.manage_reminder(
                action=arguments.get("action", "list"),
                message=arguments.get("message", ""),
                in_minutes=arguments.get("in_minutes"),
                at_time=arguments.get("at_time", ""),
                reminder_id=arguments.get("reminder_id", ""),
            )
        elif tool_name == "get_proactive_alerts":
            return self.get_proactive_alerts(notify=bool(arguments.get("notify", False)))
        elif tool_name == "triage_inbox":
            return self.triage_inbox(
                limit=clamp_int(arguments.get("limit", 10), default=10, min_val=1, max_val=30),
                unread_only=bool(arguments.get("unread_only", False)),
                search_query=arguments.get("search_query", ""),
                folder=arguments.get("folder", "INBOX"),
            )
        elif tool_name == "read_email":
            return self.read_email(uid=str(arguments.get("uid", "")), folder=arguments.get("folder", "INBOX"))
        elif tool_name == "draft_message":
            return self.draft_message(
                channel=arguments.get("channel", "email"),
                recipient=arguments.get("recipient", ""),
                body=arguments.get("body", ""),
                subject=arguments.get("subject", ""),
                cc=arguments.get("cc", ""),
                platform=arguments.get("platform", ""),
                reply_to_uid=str(arguments.get("reply_to_uid", "")),
            )
        elif tool_name == "manage_drafts":
            return self.manage_drafts(
                action=arguments.get("action", "list"),
                draft_id=arguments.get("draft_id", ""),
                channel=arguments.get("channel", ""),
                confirm=bool(arguments.get("confirm", False)),
            )
        elif tool_name == "triage_dms":
            return self.triage_dms(
                platform=arguments.get("platform", "all"),
                limit=clamp_int(arguments.get("limit", 10), default=10, min_val=1, max_val=30),
            )
        elif tool_name == "telegram_control":
            raw_mid = arguments.get("message_id")
            raw_rto = arguments.get("reply_to")
            return self.telegram_control(
                action=arguments.get("action", "list_chats"),
                chat=str(arguments.get("chat", "") or ""),
                text=str(arguments.get("text", "") or ""),
                query=str(arguments.get("query", "") or ""),
                message_id=int(raw_mid) if raw_mid not in (None, "") else None,
                target_chat=str(arguments.get("target_chat", "") or ""),
                file_path=str(arguments.get("file_path", "") or ""),
                emoji=str(arguments.get("emoji", "") or ""),
                chat_type=str(arguments.get("chat_type", "all") or "all"),
                unread_only=bool(arguments.get("unread_only", False)),
                archived=bool(arguments.get("archived", False)),
                limit=clamp_int(arguments.get("limit", 15), default=15, min_val=1, max_val=50),
                reply_to=int(raw_rto) if raw_rto not in (None, "") else None,
                schedule_time=str(arguments.get("schedule_time", "") or ""),
                mute_hours=clamp_int(arguments.get("mute_hours", 0), default=0, min_val=0, max_val=8760),
                revoke=bool(arguments.get("revoke", True)),
                notify=bool(arguments.get("notify", False)),
                confirm=bool(arguments.get("confirm", False)),
            )
        elif tool_name == "gmail_control":
            atts = arguments.get("attachment_paths")
            return self.gmail_control(
                action=arguments.get("action", "triage"),
                to=str(arguments.get("to", "") or ""),
                cc=str(arguments.get("cc", "") or ""),
                bcc=str(arguments.get("bcc", "") or ""),
                subject=str(arguments.get("subject", "") or ""),
                body=str(arguments.get("body", "") or ""),
                uid=str(arguments.get("uid", "") or ""),
                folder=str(arguments.get("folder", "INBOX") or "INBOX"),
                target_folder=str(arguments.get("target_folder", "") or ""),
                query=str(arguments.get("query", "") or ""),
                unread_only=bool(arguments.get("unread_only", False)),
                reply_all=bool(arguments.get("reply_all", False)),
                attachment_name=str(arguments.get("attachment_name", "") or ""),
                attachment_paths=atts if isinstance(atts, list) else None,
                limit=clamp_int(arguments.get("limit", 10), default=10, min_val=1, max_val=30),
                confirm=bool(arguments.get("confirm", False)),
            )
        elif tool_name == "discord_control":
            return self.discord_control(
                action=arguments.get("action", "whoami"),
                guild_id=str(arguments.get("guild_id", "") or ""),
                channel_id=str(arguments.get("channel_id", "") or ""),
                message_id=str(arguments.get("message_id", "") or ""),
                user_id=str(arguments.get("user_id", "") or ""),
                text=str(arguments.get("text", "") or ""),
                title=str(arguments.get("title", "") or ""),
                embed_description=str(arguments.get("embed_description", "") or ""),
                file_path=str(arguments.get("file_path", "") or ""),
                emoji=str(arguments.get("emoji", "") or ""),
                limit=clamp_int(arguments.get("limit", 15), default=15, min_val=1, max_val=50),
                reply_to=str(arguments.get("reply_to", "") or ""),
                confirm=bool(arguments.get("confirm", False)),
            )
        elif tool_name == "instagram_control":
            urls = arguments.get("carousel_urls")
            return self.instagram_control(
                action=arguments.get("action", "whoami"),
                recipient_id=str(arguments.get("recipient_id", "") or ""),
                media_id=str(arguments.get("media_id", "") or ""),
                comment_id=str(arguments.get("comment_id", "") or ""),
                text=str(arguments.get("text", "") or ""),
                caption=str(arguments.get("caption", "") or ""),
                image_url=str(arguments.get("image_url", "") or ""),
                video_url=str(arguments.get("video_url", "") or ""),
                carousel_urls=urls if isinstance(urls, list) else None,
                limit=clamp_int(arguments.get("limit", 10), default=10, min_val=1, max_val=25),
                confirm=bool(arguments.get("confirm", False)),
            )
        elif tool_name == "tiktok_control":
            return self.tiktok_control(
                action=arguments.get("action", "whoami"),
                title=str(arguments.get("title", "") or ""),
                file_path=str(arguments.get("file_path", "") or ""),
                video_url=str(arguments.get("video_url", "") or ""),
                privacy_level=str(arguments.get("privacy_level", "SELF_ONLY") or "SELF_ONLY"),
                publish_id=str(arguments.get("publish_id", "") or ""),
                disable_comment=bool(arguments.get("disable_comment", False)),
                disable_duet=bool(arguments.get("disable_duet", False)),
                disable_stitch=bool(arguments.get("disable_stitch", False)),
                limit=clamp_int(arguments.get("limit", 10), default=10, min_val=1, max_val=20),
                confirm=bool(arguments.get("confirm", False)),
            )
        elif tool_name == "reddit_control":
            return self.reddit_control(
                action=arguments.get("action", "whoami"),
                subreddit=str(arguments.get("subreddit", "") or ""),
                title=str(arguments.get("title", "") or ""),
                text=str(arguments.get("text", "") or ""),
                url=str(arguments.get("url", "") or ""),
                thing_id=str(arguments.get("thing_id", "") or ""),
                to_user=str(arguments.get("to_user", "") or ""),
                subject=str(arguments.get("subject", "") or ""),
                query=str(arguments.get("query", "") or ""),
                sort=str(arguments.get("sort", "hot") or "hot"),
                inbox_filter=str(arguments.get("inbox_filter", "unread") or "unread"),
                direction=clamp_int(arguments.get("direction", 1), default=1, min_val=-1, max_val=1),
                flair_id=str(arguments.get("flair_id", "") or ""),
                nsfw=bool(arguments.get("nsfw", False)),
                spoiler=bool(arguments.get("spoiler", False)),
                limit=clamp_int(arguments.get("limit", 10), default=10, min_val=1, max_val=25),
                confirm=bool(arguments.get("confirm", False)),
            )
        elif tool_name == "claude_delegate":
            return self.claude_delegate(
                prompt=str(arguments.get("prompt", "") or ""),
                mode=str(arguments.get("mode", "read") or "read"),
                cwd=str(arguments.get("cwd", "") or ""),
                model=str(arguments.get("model", "") or ""),
                timeout=clamp_int(arguments.get("timeout", 120), default=120, min_val=15, max_val=300),
                confirm=bool(arguments.get("confirm", False)),
            )
        elif tool_name == "video_studio":
            extra = arguments.get("extra_paths")
            return self.video_studio_run(
                action=arguments.get("action", "status"),
                input_path=str(arguments.get("input_path", "") or ""),
                extra_paths=extra if isinstance(extra, list) else None,
                goal=str(arguments.get("goal", "") or ""),
                template_id=str(arguments.get("template_id", "") or ""),
                plan_id=str(arguments.get("plan_id", "") or ""),
                asset_type=str(arguments.get("asset_type", "") or ""),
                mood=str(arguments.get("mood", "") or ""),
                tags=str(arguments.get("tags", "") or ""),
                license_info=str(arguments.get("license_info", "owned") or "owned"),
                title=str(arguments.get("title", "") or ""),
                headline=str(arguments.get("headline", "") or ""),
                subheadline=str(arguments.get("subheadline", "") or ""),
                cta_text=str(arguments.get("cta_text", "") or ""),
                accent_color=str(arguments.get("accent_color", "#00E5FF") or "#00E5FF"),
                feedback=str(arguments.get("feedback", "") or ""),
                quality=str(arguments.get("quality", "preview") or "preview"),
                audio_path=str(arguments.get("audio_path", "") or ""),
            )
        elif tool_name == "video_edit":
            extra = arguments.get("extra_paths")
            return self.video_edit(
                action=arguments.get("action", "info"),
                input_path=arguments.get("input_path", ""),
                output_path=arguments.get("output_path", ""),
                start=str(arguments.get("start", "")),
                end=str(arguments.get("end", "")),
                preset=arguments.get("preset", "vertical"),
                audio_format=arguments.get("audio_format", "mp3"),
                extra_paths=extra if isinstance(extra, list) else None,
                crf=clamp_int(arguments.get("crf", 28), default=28, min_val=18, max_val=35),
                speed=float(arguments.get("speed", 1.5) or 1.5),
                reencode=bool(arguments.get("reencode", False)),
                burn_in=bool(arguments.get("burn_in", True)),
            )
        else:
            return f"[ERROR] Unknown tool: {tool_name}"

    SUPPORTED_TOOLS = {
        "run_terminal_command",
        "get_system_status",
        "list_directory",
        "read_file",
        "write_file",
        "see_camera",
        "see_screen",
        "open_application",
        "list_open_windows",
        "close_application",
        "remember_face",
        "list_known_faces",
        "forget_face",
        "remember_memory",
        "recall_memories",
        "list_past_sessions",
        "git_auto_commit",
        "review_code",
        "browse_url",
        "web_search",
        "list_custom_skills",
        "run_custom_skill",
        "delegate_task",
        "search_notes",
        "read_note",
        "append_note",
        "manage_reminder",
        "get_proactive_alerts",
        "triage_inbox",
        "read_email",
        "draft_message",
        "manage_drafts",
        "triage_dms",
        "telegram_control",
        "gmail_control",
        "discord_control",
        "instagram_control",
        "tiktok_control",
        "reddit_control",
        "claude_delegate",
        "video_studio",
        "video_edit",
    }


# Ollama JSON Tool Schemas
AVAILABLE_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "run_terminal_command",
            "description": "Execute any bash shell or terminal command on the Arch Linux system. ALWAYS call this tool whenever the user asks to run a command, launch an application, check processes, or perform terminal tasks.",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {
                        "type": "string",
                        "description": "The exact shell command to execute."
                    }
                },
                "required": ["command"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_system_status",
            "description": "Inspect the local system hardware metrics, including NVIDIA RTX 4070 GPU VRAM, temperature, GPU utilization, RAM usage, and disk space. ALWAYS call this when asked about GPU or hardware status.",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "list_directory",
            "description": "List files and subdirectories at a given workspace relative path. Defaults to current project root '.' if no path is given. ALWAYS use this when asked what files or folders exist.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Path of directory to list (default is '.')."
                    }
                },
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read the contents of a local file in the project workspace.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Relative path to the file."
                    },
                    "max_lines": {
                        "type": "integer",
                        "description": "Maximum number of lines to read (default 150)."
                    }
                },
                "required": ["path"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Create or overwrite a file with specific text content.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Relative path of the file to write."
                    },
                    "content": {
                        "type": "string",
                        "description": "Text content to write."
                    }
                },
                "required": ["path", "content"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "see_camera",
            "description": "Capture an image snapshot from the local webcam (/dev/video0) and run real-time YOLO object, person, face/pose, and visual analysis. ALWAYS call this tool whenever Biruk asks what he is wearing, if he is wearing glasses/eyeglasses, who is in the room, what is in front of the laptop, or to inspect physical items.",
            "parameters": {
                "type": "object",
                "properties": {
                    "question": {
                        "type": "string",
                        "description": "Optional specific visual question to answer about the camera view (e.g. 'is Biruk wearing eyeglasses', 'what is Biruk holding', 'describe the person in front of the camera')."
                    },
                    "device_index": {
                        "type": "integer",
                        "description": "Camera device index (default 0 for /dev/video0)."
                    }
                },
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "see_screen",
            "description": "Capture the desktop screen and run real-time YOLO visual inspection. ALWAYS call this tool whenever Biruk asks what is on his screen, to check his desktop, or inspect active visual windows.",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "open_application",
            "description": "Launch and open any LOCAL desktop application on Arch Linux / Hyprland (e.g. Obsidian, Blender, Google Chrome, VS Code, Kitty, Spotify). Handles typos via fuzzy matching. ALWAYS call this tool (NEVER browse_url or web_search) whenever Biruk says open/launch/start an app.",
            "parameters": {
                "type": "object",
                "properties": {
                    "app_name": {
                        "type": "string",
                        "description": "The common name or binary of the application to launch (e.g. 'obsidian', 'chrome', 'code', 'kitty')."
                    }
                },
                "required": ["app_name"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "list_open_windows",
            "description": "Query all currently running desktop applications, window titles, and workspace numbers on Hyprland. Call this when asked what apps or windows are open.",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "close_application",
            "description": "Close or terminate a running desktop application by name or window class.",
            "parameters": {
                "type": "object",
                "properties": {
                    "app_name": {
                        "type": "string",
                        "description": "The name or process of the application to close."
                    }
                },
                "required": ["app_name"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "remember_face",
            "description": "Enroll and memorize the face currently visible in front of the webcam into persistent biometric memory. ALWAYS call this tool when Biruk commands you to remember his face, learn someone's face, or register a new identity.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {
                        "type": "string",
                        "description": "The name of the person (default: 'Biruk')."
                    },
                    "title": {
                        "type": "string",
                        "description": "The person's title or role (e.g. 'Commander', 'Guest', 'Colleague')."
                    }
                },
                "required": ["name"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "list_known_faces",
            "description": "Query all currently enrolled biometric facial profiles in memory. Call this tool when asked who you know, who is registered, or to list known faces.",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "forget_face",
            "description": "Erase a person's biometric face profile from memory by name.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {
                        "type": "string",
                        "description": "The name of the identity to forget."
                    }
                },
                "required": ["name"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "remember_memory",
            "description": "Persistently store an important fact, user preference, project decision, or personal note into long-term episodic memory across restarts.",
            "parameters": {
                "type": "object",
                "properties": {
                    "fact": {
                        "type": "string",
                        "description": "The concise fact or memory to store."
                    },
                    "category": {
                        "type": "string",
                        "description": "Category such as 'fact', 'preference', 'project', or 'milestone'."
                    }
                },
                "required": ["fact"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "recall_memories",
            "description": "Search long-term episodic memory and past conversation summaries for facts, preferences, or prior discussions.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "What to search for in episodic memory."
                    },
                    "top_k": {
                        "type": "integer",
                        "description": "Maximum number of memories to return (default 5)."
                    }
                },
                "required": ["query"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "list_past_sessions",
            "description": "List saved multi-turn conversation session checkpoints with titles, turn counts, and timestamps.",
            "parameters": {
                "type": "object",
                "properties": {
                    "limit": {
                        "type": "integer",
                        "description": "Maximum number of sessions to list (default 10)."
                    }
                },
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "git_auto_commit",
            "description": "Inspect Git status and diff in a repository, generate a Conventional Commit message, and optionally stage and commit changes. Uses dry_run=true by default to preview safely.",
            "parameters": {
                "type": "object",
                "properties": {
                    "repo_path": {
                        "type": "string",
                        "description": "Path to the Git repository (defaults to '.')."
                    },
                    "dry_run": {
                        "type": "boolean",
                        "description": "If true (default), only preview the proposed commit message without committing; set false to stage and commit."
                    },
                    "stage_all": {
                        "type": "boolean",
                        "description": "Whether to stage all changes via 'git add -A' when dry_run is false (default true)."
                    }
                },
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "review_code",
            "description": "Perform an automated senior code review on a file or Git diff, checking for bugs, security risks, and edge cases.",
            "parameters": {
                "type": "object",
                "properties": {
                    "target_path": {
                        "type": "string",
                        "description": "Path to a file or Git repository to review (defaults to '.')."
                    },
                    "mode": {
                        "type": "string",
                        "description": "Review mode: 'diff' (working changes), 'staged', 'last_commit', or 'file'."
                    }
                },
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": "Search the web autonomously using a headless browser and return titles, URLs, and snippets.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "The search query string."
                    },
                    "max_results": {
                        "type": "integer",
                        "description": "Maximum number of search results to return (default 5)."
                    }
                },
                "required": ["query"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "browse_url",
            "description": "Open a webpage URL in a headless Chromium browser and extract its readable text or links (optionally capturing a screenshot). Do NOT use this to launch local desktop apps (use open_application instead).",
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {
                        "type": "string",
                        "description": "HTTP or HTTPS URL to fetch and read."
                    },
                    "extract": {
                        "type": "string",
                        "description": "Extraction mode: 'text' (default) or 'links'."
                    },
                    "screenshot": {
                        "type": "boolean",
                        "description": "Whether to save a screenshot under data/snapshots/ (default false)."
                    }
                },
                "required": ["url"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "list_custom_skills",
            "description": "List all custom declarative skills installed in the skills/ directory and their parameters.",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "run_custom_skill",
            "description": "Execute a custom skill from the skills/ directory by name.",
            "parameters": {
                "type": "object",
                "properties": {
                    "skill_name": {
                        "type": "string",
                        "description": "The name of the installed custom skill to run (e.g. 'repo_health')."
                    },
                    "arguments": {
                        "type": "object",
                        "description": "Optional dictionary of arguments matching the skill manifest."
                    }
                },
                "required": ["skill_name"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "delegate_task",
            "description": "Delegate a specialized task or parallel multi-step workflow to EZAN sub-workers (research, code, system) and return a merged report.",
            "parameters": {
                "type": "object",
                "properties": {
                    "role": {
                        "type": "string",
                        "description": "Single worker role: 'research', 'code', or 'system'."
                    },
                    "task": {
                        "type": "string",
                        "description": "Task description or search query for the worker."
                    },
                    "target": {
                        "type": "string",
                        "description": "Optional file/repo path or focused query target."
                    },
                    "subtasks": {
                        "type": "array",
                        "description": "Optional list of {role, task, target} objects to execute in parallel.",
                        "items": {"type": "object"}
                    }
                },
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "search_notes",
            "description": "Search Biruk's Obsidian journal vault by note title or content. Supports plain keywords or 'OR' separated terms (e.g. 'birthday OR birth day').",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search keyword or phrase."},
                    "limit": {"type": "integer", "description": "Max notes to return (default 6)."}
                },
                "required": ["query"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "read_note",
            "description": "Read a Markdown note from Biruk's Obsidian vault by relative path or fuzzy title.",
            "parameters": {
                "type": "object",
                "properties": {
                    "note_path": {"type": "string", "description": "Relative path or filename of the Obsidian note."}
                },
                "required": ["note_path"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "append_note",
            "description": "Append a timestamped note or task inside Biruk's Obsidian vault (never outside the vault).",
            "parameters": {
                "type": "object",
                "properties": {
                    "note_path": {"type": "string", "description": "Relative path of the target .md note."},
                    "content": {"type": "string", "description": "Markdown text to append."},
                    "heading": {"type": "string", "description": "Optional Markdown heading to insert under."}
                },
                "required": ["note_path", "content"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "manage_reminder",
            "description": "Add, list, or remove scheduled reminders that trigger native desktop notifications.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "description": "'list' (default), 'add', or 'remove'."},
                    "message": {"type": "string", "description": "Reminder message when action='add'."},
                    "in_minutes": {"type": "number", "description": "Minutes from now when action='add'."},
                    "at_time": {"type": "string", "description": "Optional HH:MM or ISO time when action='add'."},
                    "reminder_id": {"type": "string", "description": "Reminder ID when action='remove'."}
                },
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_proactive_alerts",
            "description": "Run a health check across Ollama, RTX 4070 thermals/VRAM, CPU/RAM/disk, battery, and due reminders.",
            "parameters": {
                "type": "object",
                "properties": {
                    "notify": {"type": "boolean", "description": "Whether to also send desktop notifications (default false)."}
                },
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "triage_inbox",
            "description": "List, search, and prioritize recent or unread emails from Biruk's IMAP inbox (e.g. Gmail). Never modifies or sends mail.",
            "parameters": {
                "type": "object",
                "properties": {
                    "limit": {"type": "integer", "description": "Max emails to return (default 10, max 30)."},
                    "unread_only": {"type": "boolean", "description": "If true, only list unread emails."},
                    "search_query": {"type": "string", "description": "Optional text search filter."},
                    "folder": {"type": "string", "description": "Mailbox folder (default 'INBOX')."}
                },
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "read_email",
            "description": "Read the full plain-text content of an email by numeric UID returned from triage_inbox.",
            "parameters": {
                "type": "object",
                "properties": {
                    "uid": {"type": "string", "description": "Numeric IMAP UID of the email."},
                    "folder": {"type": "string", "description": "Mailbox folder (default 'INBOX')."}
                },
                "required": ["uid"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "draft_message",
            "description": "Save a pending email or DM draft locally (draft-first safety; NEVER sends externally).",
            "parameters": {
                "type": "object",
                "properties": {
                    "channel": {"type": "string", "description": "'email' or 'dm'."},
                    "recipient": {"type": "string", "description": "Email address or DM handle."},
                    "body": {"type": "string", "description": "Message body text."},
                    "subject": {"type": "string", "description": "Email subject line (for channel='email')."},
                    "cc": {"type": "string", "description": "Optional comma-separated Cc emails."},
                    "platform": {"type": "string", "description": "Optional DM platform label (e.g. 'telegram', 'instagram', 'discord')."},
                    "reply_to_uid": {"type": "string", "description": "Optional IMAP UID being replied to."}
                },
                "required": ["channel", "recipient", "body"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "manage_drafts",
            "description": "List, delete, or send saved email/DM drafts. Sending requires explicit user confirmation (confirm=true).",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "description": "'list' (default), 'send', or 'delete'."},
                    "draft_id": {"type": "string", "description": "Draft ID (e.g. 'drf_1234abcd') for send/delete."},
                    "channel": {"type": "string", "description": "Optional filter: 'email' or 'dm'."},
                    "confirm": {"type": "boolean", "description": "Must be true ONLY after Biruk explicitly approves sending."}
                },
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "triage_dms",
            "description": "Read recent incoming Telegram (personal account or Bot API) and/or Instagram (official Graph API) DMs with sender IDs so replies can be drafted safely via draft_message.",
            "parameters": {
                "type": "object",
                "properties": {
                    "platform": {"type": "string", "description": "'all' (default), 'telegram', or 'instagram'."},
                    "limit": {"type": "integer", "description": "Max DMs per platform (default 10, max 30)."}
                },
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "video_edit",
            "description": "Edit local video/audio files using FFmpeg and faster-whisper (info, trim, resize 9:16/1:1/16:9/720p, extract_audio, concat, compress, speed, or auto-caption with optional burn-in). Never overwrites the source file.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "description": "'info', 'trim', 'resize', 'extract_audio', 'concat', 'compress', 'speed', or 'caption'."},
                    "input_path": {"type": "string", "description": "Path to the input video or audio file."},
                    "output_path": {"type": "string", "description": "Optional output file path (defaults to suffixed sibling file)."},
                    "start": {"type": "string", "description": "Start timestamp for trim (seconds or HH:MM:SS)."},
                    "end": {"type": "string", "description": "Optional end timestamp for trim (seconds or HH:MM:SS)."},
                    "preset": {"type": "string", "description": "Resize preset: 'vertical' (9:16/reel/tiktok), 'square' (1:1), 'landscape' (16:9), or '720p'."},
                    "audio_format": {"type": "string", "description": "Audio format for extract_audio: 'mp3' or 'wav'."},
                    "extra_paths": {"type": "array", "items": {"type": "string"}, "description": "Additional clip paths to append for concat."},
                    "crf": {"type": "integer", "description": "H.264 CRF quality for compress (18–35, default 28)."},
                    "speed": {"type": "number", "description": "Playback speed factor for speed action (0.25–4.0, default 1.5)."},
                    "reencode": {"type": "boolean", "description": "Re-encode for frame-accurate trim (default false)."},
                    "burn_in": {"type": "boolean", "description": "Burn generated SRT captions onto video (default true)."}
                },
                "required": ["action", "input_path"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "telegram_control",
            "description": "Control Biruk's personal Telegram account securely (MTProto session). Read actions execute immediately: whoami, list_chats, read_history, search_messages, search_chats, chat_info, list_members, list_scheduled, download_media. Mutating/outbound actions REQUIRE confirm=true after user approval: send, send_media, post, edit, delete, forward, react, mark_read, pin, unpin, archive, unarchive, mute, unmute, schedule, join_chat, leave_chat. Blocks leaking .env/.session/key files.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "description": "Telegram action name (see tool description)."},
                    "chat": {"type": "string", "description": "Target chat ('me', '@username', or numeric ID e.g. '-100...')."},
                    "text": {"type": "string", "description": "Message text, caption, or edited content (max 4096 chars)."},
                    "query": {"type": "string", "description": "Search query for search_messages or search_chats."},
                    "message_id": {"type": "integer", "description": "Message ID for edit, delete, forward, react, pin, unpin, or download_media."},
                    "target_chat": {"type": "string", "description": "Destination chat for forward."},
                    "file_path": {"type": "string", "description": "Local media/file path for send_media, post, or schedule (max 50 MB; sensitive files blocked)."},
                    "emoji": {"type": "string", "description": "Reaction emoji for react (empty clears reaction)."},
                    "chat_type": {"type": "string", "description": "Filter for list_chats: 'all', 'user', 'group', 'channel', or 'bot'."},
                    "unread_only": {"type": "boolean", "description": "Only return unread chats for list_chats."},
                    "archived": {"type": "boolean", "description": "List archived chats when true."},
                    "limit": {"type": "integer", "description": "Max results (1-50, default 15)."},
                    "reply_to": {"type": "integer", "description": "Optional message ID to reply to."},
                    "schedule_time": {"type": "string", "description": "Future time for schedule: '+10m', '+2h', '+1d', or ISO 8601."},
                    "mute_hours": {"type": "integer", "description": "Hours to mute (0 = indefinite)."},
                    "revoke": {"type": "boolean", "description": "Delete for everyone when true (default true)."},
                    "notify": {"type": "boolean", "description": "Notify members when pinning (default false)."},
                    "confirm": {"type": "boolean", "description": "Must be true (after explicit user approval) for any mutating/outbound/destructive action."}
                },
                "required": ["action"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "gmail_control",
            "description": "Control Biruk's Gmail account securely (IMAP/SMTP App Password). Read actions execute immediately: whoami, list_folders, triage, search, read, download_attachment. Mutating/outbound actions REQUIRE confirm=true after user approval: send, reply (threaded), forward, mark_read, mark_unread, star, unstar, archive, move, trash. Blocks attaching .env/.session/key files and CRLF header injection.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "description": "Gmail action name (see tool description)."},
                    "to": {"type": "string", "description": "Recipient email(s), comma-separated."},
                    "cc": {"type": "string", "description": "Optional CC email(s), comma-separated."},
                    "bcc": {"type": "string", "description": "Optional BCC email(s), comma-separated."},
                    "subject": {"type": "string", "description": "Email subject line."},
                    "body": {"type": "string", "description": "Email body or forward note."},
                    "uid": {"type": "string", "description": "Numeric email UID from triage/search."},
                    "folder": {"type": "string", "description": "IMAP folder/label (default 'INBOX')."},
                    "target_folder": {"type": "string", "description": "Destination folder/label for move."},
                    "query": {"type": "string", "description": "Search text query."},
                    "unread_only": {"type": "boolean", "description": "Filter unread emails only."},
                    "reply_all": {"type": "boolean", "description": "Include CC recipients on reply."},
                    "attachment_name": {"type": "string", "description": "Optional attachment filename substring for download_attachment."},
                    "attachment_paths": {"type": "array", "items": {"type": "string"}, "description": "Local file paths to attach (max 25 MB each; sensitive files blocked)."},
                    "limit": {"type": "integer", "description": "Max emails to return (1-30, default 10)."},
                    "confirm": {"type": "boolean", "description": "Must be true (after explicit user approval) for any mutating/outbound/destructive action."}
                },
                "required": ["action"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "discord_control",
            "description": "Control Biruk's Discord bot securely (official REST API v10). Read actions execute immediately: whoami (includes invite URL), list_guilds, list_channels, read_messages, get_message, list_threads, list_members. Mutating/outbound actions REQUIRE confirm=true after user approval: send, send_file, post_webhook, edit, delete, react, pin, unpin, create_thread, send_dm. Blocks uploading .env/.session/key files.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "description": "Discord action name (see tool description)."},
                    "guild_id": {"type": "string", "description": "Numeric Discord server (guild) ID."},
                    "channel_id": {"type": "string", "description": "Numeric Discord channel ID."},
                    "message_id": {"type": "string", "description": "Numeric Discord message ID."},
                    "user_id": {"type": "string", "description": "Numeric Discord user ID (for send_dm)."},
                    "text": {"type": "string", "description": "Message text or caption (max 2000 chars)."},
                    "title": {"type": "string", "description": "Optional embed title or thread name."},
                    "embed_description": {"type": "string", "description": "Optional embed description."},
                    "file_path": {"type": "string", "description": "Local file path for send_file (max 10 MB; sensitive files blocked)."},
                    "emoji": {"type": "string", "description": "Reaction emoji for react."},
                    "limit": {"type": "integer", "description": "Max items to return (1-50, default 15)."},
                    "reply_to": {"type": "string", "description": "Optional message ID to reply to."},
                    "confirm": {"type": "boolean", "description": "Must be true (after explicit user approval) for any mutating/outbound/destructive action."}
                },
                "required": ["action"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "instagram_control",
            "description": "Control Biruk's Instagram Business/Creator account securely (official Meta Graph API v21.0). Read actions execute immediately: whoami, list_dms, list_posts, list_comments. Mutating/outbound actions REQUIRE confirm=true after user approval: send_dm, publish_photo, publish_reel, publish_carousel, reply_comment, delete_comment. Media URLs must be public HTTPS.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "description": "Instagram action name (see tool description)."},
                    "recipient_id": {"type": "string", "description": "Numeric Instagram-scoped user ID (IGSID) for send_dm."},
                    "media_id": {"type": "string", "description": "Numeric Instagram media ID for list_comments."},
                    "comment_id": {"type": "string", "description": "Numeric Instagram comment ID for reply_comment/delete_comment."},
                    "text": {"type": "string", "description": "DM or comment reply text."},
                    "caption": {"type": "string", "description": "Post/Reel/Carousel caption (max 2200 chars)."},
                    "image_url": {"type": "string", "description": "Public HTTPS image URL for publish_photo."},
                    "video_url": {"type": "string", "description": "Public HTTPS video URL for publish_reel."},
                    "carousel_urls": {"type": "array", "items": {"type": "string"}, "description": "2-10 public HTTPS image/video URLs for publish_carousel."},
                    "limit": {"type": "integer", "description": "Max items to return (1-25, default 10)."},
                    "confirm": {"type": "boolean", "description": "Must be true (after explicit user approval) for any mutating/outbound/destructive action."}
                },
                "required": ["action"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "tiktok_control",
            "description": "Control Biruk's TikTok account securely (official Open API v2 OAuth). Read actions execute immediately: whoami, list_videos, post_status. Upload/publish actions REQUIRE confirm=true after user approval: upload_draft (Inbox draft, works pre-audit), publish_video (Direct Post, defaults to SELF_ONLY).",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "description": "TikTok action name (see tool description)."},
                    "title": {"type": "string", "description": "Video caption/title (max 2200 chars)."},
                    "file_path": {"type": "string", "description": "Local video path (.mp4/.mov/.webm, max 250 MB)."},
                    "video_url": {"type": "string", "description": "Public HTTPS video URL (alternative to file_path)."},
                    "privacy_level": {"type": "string", "description": "'SELF_ONLY' (default), 'MUTUAL_FOLLOW_FRIENDS', 'FOLLOWER_OF_CREATOR', or 'PUBLIC_TO_EVERYONE'."},
                    "publish_id": {"type": "string", "description": "Publish ID returned by upload_draft/publish_video for post_status."},
                    "disable_comment": {"type": "boolean", "description": "Disable comments on Direct Post."},
                    "disable_duet": {"type": "boolean", "description": "Disable duets on Direct Post."},
                    "disable_stitch": {"type": "boolean", "description": "Disable stitches on Direct Post."},
                    "limit": {"type": "integer", "description": "Max videos to return (1-20, default 10)."},
                    "confirm": {"type": "boolean", "description": "Must be true (after explicit user approval) for upload_draft or publish_video."}
                },
                "required": ["action"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "reddit_control",
            "description": "Control Biruk's Reddit account securely (official OAuth2 API). Read actions execute immediately: whoami, list_inbox, list_subreddit, get_post, search, my_posts. Mutating/outbound actions REQUIRE confirm=true after user approval: post_text, post_link, comment, send_dm, reply_dm, edit, delete, vote, mark_read.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "description": "Reddit action name (see tool description)."},
                    "subreddit": {"type": "string", "description": "Subreddit name without r/ (e.g. 'Python')."},
                    "title": {"type": "string", "description": "Post title (max 300 chars)."},
                    "text": {"type": "string", "description": "Post body, comment, or DM text."},
                    "url": {"type": "string", "description": "Public HTTPS URL for post_link."},
                    "thing_id": {"type": "string", "description": "Reddit fullname e.g. 't3_abc123' (post), 't1_xyz' (comment), 't4_msg' (DM)."},
                    "to_user": {"type": "string", "description": "Recipient username (without u/) for send_dm."},
                    "subject": {"type": "string", "description": "DM subject line for send_dm."},
                    "query": {"type": "string", "description": "Search query for search."},
                    "sort": {"type": "string", "description": "'hot', 'new', 'top', or 'rising'."},
                    "inbox_filter": {"type": "string", "description": "'unread', 'all', 'messages', or 'comments'."},
                    "direction": {"type": "integer", "description": "Vote direction: 1 (up), 0 (clear), -1 (down)."},
                    "flair_id": {"type": "string", "description": "Optional flair ID when posting."},
                    "nsfw": {"type": "boolean", "description": "Mark post NSFW."},
                    "spoiler": {"type": "boolean", "description": "Mark post spoiler."},
                    "limit": {"type": "integer", "description": "Max results (1-25, default 10)."},
                    "confirm": {"type": "boolean", "description": "Must be true (after explicit user approval) for any mutating/outbound/destructive action."}
                },
                "required": ["action"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "claude_delegate",
            "description": "Delegate heavy coding, multi-file refactoring, deep architecture analysis, debugging, or complex writing tasks to local Claude Code CLI (EZAN acts as commander). mode='read' (default) runs safely in read-only plan mode. mode='execute' (allows file edits) REQUIRES confirm=true after explicit user approval.",
            "parameters": {
                "type": "object",
                "properties": {
                    "prompt": {"type": "string", "description": "Clear task brief for Claude Code."},
                    "mode": {"type": "string", "description": "'read' (default, read-only plan/analysis) or 'execute' (file edits, requires confirm=true)."},
                    "cwd": {"type": "string", "description": "Optional project directory path (defaults to EZAN workspace)."},
                    "model": {"type": "string", "description": "Optional Claude model override (e.g. 'sonnet', 'opus')."},
                    "timeout": {"type": "integer", "description": "Timeout in seconds (15-300, default 120)."},
                    "confirm": {"type": "boolean", "description": "Must be true (after explicit user approval) when mode='execute'."}
                },
                "required": ["prompt"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "video_studio",
            "description": "Hybrid AI Video Studio (FFmpeg + OpenCV 30fps frame-exact analysis + Gemini native MP4 Style Cloning + Gemini Omni 1.2 Flash cloud 3D video clip generation + original soundtrack extract/silent edit/FFmpeg merge + live Kdenlive + live Remotion Studio + inline MP4 preview & revision). Actions: status, list_templates, list_effects, list_assets, add_asset, extract_audio, merge_audio, clone_style, list_styles, plan_from_style, prepare_proxy, plan_edit, revise_plan, render_preview, list_plans, build_kdenlive, open_kdenlive, sync_remotion, open_remotion_studio, detect_objects, cutout_subject, remove_object, track_subject, analyze_surfaces, extract_components, track_anchor, generate_motion_clip, auto_enhance_motion.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "description": "Video studio action name (see tool description)."},
                    "input_path": {"type": "string", "description": "Primary source video, image, or asset file path."},
                    "audio_path": {"type": "string", "description": "Optional extracted original soundtrack WAV/MP3 path (for merge_audio or silent render_preview + FFmpeg mux)."},
                    "extra_paths": {"type": "array", "items": {"type": "string"}, "description": "Additional video/image paths for mixed or image-only storyboards."},
                    "goal": {"type": "string", "description": "Editing goal for Gemini planner (plan_edit)."},
                    "feedback": {"type": "string", "description": "Revision instructions for updating an existing edit plan (revise_plan)."},
                    "quality": {"type": "string", "description": "'preview' (fast inline HUD MP4) or 'final' (full 1080p CRF 18)."},
                    "template_id": {"type": "string", "description": "'auto' (recommended — AI chooses best base template & FX from full library), or override 'viral_reel', 'tech_explainer', 'promo_card'."},
                    "plan_id": {"type": "string", "description": "Saved edit plan ID (optional — defaults to latest)."},
                    "asset_type": {"type": "string", "description": "Asset category: 'sfx', 'music', 'lut', 'logo', or 'overlay'."},
                    "mood": {"type": "string", "description": "Asset mood tag (e.g. 'energetic', 'calm', 'tech')."},
                    "tags": {"type": "string", "description": "Comma-separated tags for add_asset."},
                    "license_info": {"type": "string", "description": "Asset license note (default 'owned')."},
                    "title": {"type": "string", "description": "Optional project title override."},
                    "headline": {"type": "string", "description": "Optional headline override."},
                    "subheadline": {"type": "string", "description": "Optional subheadline override."},
                    "cta_text": {"type": "string", "description": "Call-to-action badge text."},
                    "accent_color": {"type": "string", "description": "Accent hex color (default '#00E5FF')."}
                },
                "required": ["action"]
            }
        }
    }
]
