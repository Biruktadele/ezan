"""
EZAN // 2048 Cyberpunk Tactical Solver Server
Runs a local high-performance Web server & WebSocket bridge connecting the
browser frontend with the Expectimax AI solver and Piper TTS voice commentary.
"""

import sys
import os
import json
import time
import queue
import asyncio
import threading
import subprocess
from pathlib import Path
from typing import Dict, Any, Optional

# Add project root to sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from aiohttp import web
from games.ai_2048 import Solver2048, DIR_NAMES, DIR_ARROWS

WEB_DIR = Path(__file__).resolve().parent / "web_2048"


class JarvisGameVoice:
    """Non-blocking background voice synthesis for the 2048 tactical solver."""

    def __init__(self, enabled: bool = True):
        self.enabled = enabled
        self._queue = queue.Queue()
        self._mouth = None
        self._last_speech_time = 0.0
        self._spoken_milestones = set()
        self._current_transcript = "2048 tactical solver ready, Master Biruk. Awaiting command."

        if self.enabled:
            self._thread = threading.Thread(target=self._speech_worker, daemon=True)
            self._thread.start()

    def _get_mouth(self):
        if self._mouth is None:
            try:
                from core.mouth import JarvisMouth
                self._mouth = JarvisMouth()
            except Exception as e:
                print(f"[-] TTS initialization error: {e}")
                self._mouth = False
        return self._mouth

    def _speech_worker(self):
        while True:
            text = self._queue.get()
            if text is None:
                break
            try:
                mouth = self._get_mouth()
                if mouth:
                    mouth.speak(text)
            except Exception as e:
                print(f"[-] Voice error: {e}")
            finally:
                self._queue.task_done()

    def speak(self, text: str, force: bool = False, min_interval: float = 3.5):
        """Queue voice line if min_interval has passed or force is True."""
        if not self.enabled:
            return
        now = time.time()
        if force or (now - self._last_speech_time >= min_interval):
            self._last_speech_time = now
            self._current_transcript = text
            self._queue.put(text)

    def check_milestone(self, max_tile: int):
        """Vocal callouts for high-value tile milestones."""
        if max_tile in (128, 256, 512, 1024, 2048, 4096) and max_tile not in self._spoken_milestones:
            self._spoken_milestones.add(max_tile)
            announcements = {
                128: "Tile 128 synthesized, sir. Maintaining top row monotonicity.",
                256: "256 online. Primary corner anchor securely locked.",
                512: "Halfway to objective. 512 secured in the corner.",
                1024: "1024 achieved, Master Biruk! One merge away from 2048.",
                2048: "Target 2048 tile synthesized! Exceptional efficiency, sir.",
                4096: "Theoretical limit breached. 4096 unlocked!"
            }
            if max_tile in announcements:
                self.speak(announcements[max_tile], force=True)

    def reset(self):
        self._spoken_milestones.clear()
        self.speak("Grid reset. Rebuilding neural search matrix, sir.", force=True)

    @property
    def current_transcript(self) -> str:
        return self._current_transcript


class Game2048Server:
    def __init__(self, host: str = "127.0.0.1", port: int = 2048):
        self.host = host
        self.port = port
        self.solver = Solver2048(depth=2)
        self.voice = JarvisGameVoice(enabled=True)
        self.app = web.Application()
        self._init_routes()

    def _init_routes(self):
        self.app.router.add_get("/", self.handle_index)
        self.app.router.add_get("/style.css", self.handle_css)
        self.app.router.add_get("/game.js", self.handle_js)
        self.app.router.add_get("/ws", self.handle_ws)

    async def handle_index(self, request):
        return web.FileResponse(WEB_DIR / "index.html")

    async def handle_css(self, request):
        return web.FileResponse(WEB_DIR / "style.css")

    async def handle_js(self, request):
        return web.FileResponse(WEB_DIR / "game.js")

    async def handle_ws(self, request):
        ws = web.WebSocketResponse()
        await ws.prepare(request)

        # Initial greeting
        self.voice.speak("2048 tactical solver online, sir. Standing by for auto-solve.", min_interval=0.0)

        async for msg in ws:
            if msg.type == web.WSMsgType.TEXT:
                try:
                    data = json.loads(msg.data)
                    msg_type = data.get("type", "")

                    if msg_type == "reset":
                        self.voice.reset()

                    elif msg_type == "voice_on":
                        self.voice.enabled = True
                    elif msg_type == "voice_off":
                        self.voice.enabled = False

                    elif msg_type in ("step", "evaluate", "hint"):
                        board = data.get("board", [])
                        max_tile = data.get("maxTile", 2)

                        # Check milestones
                        self.voice.check_milestone(max_tile)

                        # Evaluate AI
                        best_move, confidence = self.solver.get_best_move(board)
                        strategy = self.solver.get_tactical_phase(board)

                        # Context voice hints
                        if msg_type == "hint" and best_move is not None:
                            move_name = DIR_NAMES[best_move]
                            arrow = DIR_ARROWS[best_move]
                            hint_msg = f"Advise moving {move_name} {arrow}. {strategy}."
                            self.voice.speak(hint_msg, force=True)

                        resp = {
                            "bestMove": best_move,
                            "confidence": confidence,
                            "strategy": strategy,
                            "voiceText": self.voice.current_transcript
                        }
                        await ws.send_str(json.dumps(resp))

                    elif msg_type == "speak":
                        phrase = data.get("phrase", "")
                        if phrase:
                            self.voice.speak(phrase, force=True)

                except Exception as e:
                    print(f"[-] WS handling error: {e}")

        return ws


def launch_game(port: int = 2048, open_browser: bool = True):
    """Entry point to launch the 2048 Cyberpunk Tactical Solver."""
    print("=" * 60)
    print("  EZAN // Cyberpunk 2048 Tactical Solver")
    print(f"  Target URL: http://127.0.0.1:{port}")
    print("=" * 60)

    server = Game2048Server(port=port)

    # Spawn Chrome in a separate thread once server is ready
    if open_browser:
        def open_chrome_delayed():
            time.sleep(1.0)
            url = f"http://127.0.0.1:{port}"
            # Try app window mode first for native cyberpunk feel
            chrome_candidates = [
                ["google-chrome", f"--app={url}"],
                ["google-chrome", url],
                ["xdg-open", url]
            ]
            for cmd in chrome_candidates:
                try:
                    subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    print(f"[+] Launched browser interface ({cmd[0]}).")
                    break
                except FileNotFoundError:
                    continue

        threading.Thread(target=open_chrome_delayed, daemon=True).start()

    # Run aiohttp server
    web.run_app(server.app, host="127.0.0.1", port=port, print=None)


if __name__ == "__main__":
    launch_game()
