"""
Autonomous Robotic Observer & Cognitive Heartbeat Module
Transforms JARVIS into a living, proactive, intelligent robot:
1. Real-Time Presence & Arrival Sensing (Autonomous Spoken Greetings)
2. Interactive Object Perception (Cell phone, Cup, Book, Bottle)
3. Dynamic Gaze & Head Position Tracking for the Arc Reactor HUD
4. Cognitive Heartbeat (Session duration, thermal alerts, circadian awareness)
"""

import time
import threading
from typing import List, Dict, Any, Optional, Callable
from pathlib import Path


class RobotObserver:
    """
    Autonomous perception daemon that processes live visual and system inputs
    to proactively interact with Biruk like an embodied intelligent companion.
    """

    # Interactive objects that trigger intelligent conversational observations
    WATCHED_OBJECTS = {
        "cell phone": {
            "remarks": [
                "I notice your smartphone, sir. Need me to check any notifications or run a mobile sync?",
                "Screen time alert, sir. Don't let mobile notifications distract you from your main mission.",
                "Mobile device detected. I am standing by if you need anything synchronized."
            ],
            "cooldown": 240  # 4 minutes
        },
        "cup": {
            "remarks": [
                "Staying hydrated, sir? Excellent habit.",
                "A coffee or tea break, sir? A well-fueled mind builds great software.",
                "Beverage detected. Remember that hydration optimizes cognitive performance, sir."
            ],
            "cooldown": 300  # 5 minutes
        },
        "bottle": {
            "remarks": [
                "Hydration confirmed, sir. Excellent habit.",
                "Water bottle in view. Keeping your neural synapses properly hydrated, I see."
            ],
            "cooldown": 300
        },
        "book": {
            "remarks": [
                "I see you have reading material at the desk, sir. Shall I ingest any pages into memory?",
                "Literature detected. Let me know if you would like me to summarize any chapters into our knowledge base."
            ],
            "cooldown": 300
        }
    }

    def __init__(
        self,
        mouth=None,
        tools=None,
        on_gaze_updated: Optional[Callable[[float, float], None]] = None,
        on_presence_changed: Optional[Callable[[str], None]] = None,
        on_remark_spoken: Optional[Callable[[str], None]] = None,
        enabled: bool = True
    ):
        self.mouth = mouth
        self.tools = tools
        self.on_gaze_updated = on_gaze_updated
        self.on_presence_changed = on_presence_changed
        self.on_remark_spoken = on_remark_spoken
        self.enabled = enabled

        # Presence State Machine
        self.is_present = False
        self.presence_state = "AWAY"  # "AWAY", "ARRIVED", "PRESENT"
        self.frames_person_seen = 0
        self.frames_person_lost = 0
        self.last_greeting_time = 0.0
        self.session_arrival_time = time.time()
        self.last_work_reminder_time = time.time()

        # Smoothed Gaze Target Coordinates (-1.0 to +1.0)
        self.gaze_x = 0.0
        self.gaze_y = 0.0
        self.smooth_factor = 0.22

        # Object tracking timestamps for cooldowns
        self.object_last_noticed: Dict[str, float] = {}
        self.object_candidate_counts: Dict[str, int] = {}

        # Last thermal alert timestamp
        self.last_thermal_alert_time = 0.0

        # Facial Biometric Memory
        try:
            from core.face_memory import FaceMemory
            self.face_memory = FaceMemory()
        except Exception:
            self.face_memory = None
        self.current_identity = "UNKNOWN"

        # Heartbeat Thread
        self._running = True
        self._heartbeat_thread = threading.Thread(target=self._heartbeat_loop, daemon=True)
        self._heartbeat_thread.start()

    def process_vision_frame(self, detections: List[Dict[str, Any]]):
        """
        Invoked on each video frame from the camera stream worker.
        Tracks Biruk's presence, head position, and handheld objects.
        """
        if not self.enabled:
            return

        now = time.time()
        person_box = None
        current_frame_objects = set()

        for d in detections:
            lbl = d.get("label", "").lower()
            if lbl == "person":
                person_box = d
            elif lbl in self.WATCHED_OBJECTS:
                current_frame_objects.add(lbl)

        # 1. Update Person Presence & Gaze
        if person_box is not None:
            self.frames_person_seen += 1
            self.frames_person_lost = 0

            # Calculate center offset if coordinates are provided
            coords = person_box.get("coords")  # [cx, cy, w, h] normalized
            if coords and len(coords) >= 4:
                raw_dx = (coords[0] - 0.5) * 2.0
                raw_dy = (coords[1] - 0.5) * 2.0
                # Exponential smoothing
                self.gaze_x += (raw_dx - self.gaze_x) * self.smooth_factor
                self.gaze_y += (raw_dy - self.gaze_y) * self.smooth_factor
            else:
                self.gaze_x *= 0.95
                self.gaze_y *= 0.95

            # Emit smoothed gaze to Arc Reactor HUD
            if self.on_gaze_updated:
                self.on_gaze_updated(self.gaze_x, self.gaze_y)

            # Person confirmed present (after at least 3 consistent frames)
            if self.frames_person_seen >= 3 and not self.is_present:
                self.is_present = True
                self.session_arrival_time = now
                self.presence_state = "ARRIVED"
                if self.on_presence_changed:
                    self.on_presence_changed("PRESENT")
                self._trigger_arrival_greeting(now)
            elif self.is_present:
                self.presence_state = "PRESENT"

        else:
            self.frames_person_lost += 1
            if self.frames_person_lost >= 6:
                self.frames_person_seen = 0
                if self.is_present:
                    self.is_present = False
                    self.presence_state = "AWAY"
                    if self.on_presence_changed:
                        self.on_presence_changed("AWAY")
                # Reset gaze gently to center
                self.gaze_x *= 0.85
                self.gaze_y *= 0.85
                if self.on_gaze_updated:
                    self.on_gaze_updated(self.gaze_x, self.gaze_y)

        # 2. Check for Handheld / Interactive Objects
        if self.is_present:
            self._evaluate_objects(current_frame_objects, now)

    def _trigger_arrival_greeting(self, now: float):
        """Speak a personalized, situational greeting when Biruk sits down."""
        # Minimum 60-second cooldown between arrival greetings
        if now - self.last_greeting_time < 60:
            return

        self.last_greeting_time = now

        # Determine time-of-day greeting
        hour = time.localtime(now).tm_hour
        if 5 <= hour < 12:
            time_greeting = "Good morning, Biruk."
        elif 12 <= hour < 17:
            time_greeting = "Good afternoon, sir."
        elif 17 <= hour < 22:
            time_greeting = "Good evening, Biruk."
        else:
            time_greeting = "Good evening, sir. Working late tonight, I see."

        # Determine identity from biometric face memory if camera frame is available
        face_name = "Biruk"
        shm_file = Path("/dev/shm/jarvis_live_camera.jpg")
        if shm_file.exists() and self.face_memory:
            try:
                import cv2
                live_img = cv2.imread(str(shm_file))
                if live_img is not None:
                    recs = self.face_memory.recognize_faces(live_img)
                    if recs and recs[0]["recognized"]:
                        face_name = recs[0]["name"]
                        self.current_identity = face_name
                    elif recs:
                        face_name = "VISITOR"
                        self.current_identity = "VISITOR"
            except Exception:
                pass

        if face_name == "VISITOR":
            greeting_text = (
                f"{time_greeting} Visual sensors detect an unregistered visitor at the workstation. "
                f"Sir, should I enroll this individual's face into memory?"
            )
        else:
            greeting_text = (
                f"{time_greeting} Facial biometrics confirmed, Commander {face_name}. "
                f"All systems are online and standing by for your command."
            )

        self._speak_proactive(greeting_text)

    def _evaluate_objects(self, detected_objects: set, now: float):
        """Observe objects held or placed in front of camera and react naturally."""
        for obj_name, config in self.WATCHED_OBJECTS.items():
            if obj_name in detected_objects:
                self.object_candidate_counts[obj_name] = self.object_candidate_counts.get(obj_name, 0) + 1

                # Require object to be stably seen for >= 4 frames
                if self.object_candidate_counts[obj_name] >= 4:
                    last_time = self.object_last_noticed.get(obj_name, 0.0)
                    if now - last_time >= config["cooldown"]:
                        self.object_last_noticed[obj_name] = now
                        import random
                        remark = random.choice(config["remarks"])
                        self._speak_proactive(remark)
                        break
            else:
                self.object_candidate_counts[obj_name] = max(0, self.object_candidate_counts.get(obj_name, 0) - 1)

    def _heartbeat_loop(self):
        """Background 30-second cognitive heartbeat for proactive system & work monitoring."""
        while self._running:
            time.sleep(30)
            if not self.enabled:
                continue

            now = time.time()

            # 1. Continuous Work Session Monitor
            if self.is_present:
                work_duration_mins = (now - self.session_arrival_time) / 60.0
                time_since_reminder = (now - self.last_work_reminder_time) / 60.0

                # Notify after 60 and 120 minutes of continuous presence
                if work_duration_mins >= 60 and time_since_reminder >= 45:
                    self.last_work_reminder_time = now
                    msg = (
                        f"Sir, you have been focused at the workstation for over {int(work_duration_mins)} minutes. "
                        f"Remember to rest your eyes and stay hydrated."
                    )
                    self._speak_proactive(msg)

            # 2. Hardware Thermal Watchdog (RTX 4070)
            if self.tools and (now - self.last_thermal_alert_time > 300):
                try:
                    status = self.tools.get_system_status()
                    gpu = status.get("gpu", {})
                    temp = gpu.get("temperature_c")
                    if temp and isinstance(temp, (int, float)) and temp >= 78:
                        self.last_thermal_alert_time = now
                        alert_msg = f"Thermal warning, sir: RTX 4070 temperature has reached {int(temp)} degrees Celsius."
                        self._speak_proactive(alert_msg)
                except Exception:
                    pass

    def _speak_proactive(self, text: str):
        """Speak a proactive remark if mouth is available and not currently occupied."""
        if not self.mouth or not getattr(self.mouth, "voice", None):
            return

        # Avoid speaking over active user voice query or LLM synthesis
        if getattr(self.mouth, "is_speaking", False):
            return

        if self.on_remark_spoken:
            self.on_remark_spoken(text)

        # Non-blocking voice playback
        self.mouth.speak(text, block=False)

    def stop(self):
        """Stop background heartbeat thread cleanly."""
        self._running = False
