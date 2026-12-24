"""
CYBERPONG: BIRUK vs. EZAN
High-octane Cyberpunk arcade Pong featuring an AI opponent with predictive physics,
neon vector visuals, and live voice banter powered by EZAN (Piper TTS).
"""

import sys
import os
import math
import random
import time
import queue
import threading
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame

# --- PALETTE & STYLING ---
COLOR_BG = (11, 14, 20)           # Deep Space Black
COLOR_GRID = (20, 27, 40)         # Subtle Cyber Grid
COLOR_NET = (30, 41, 59)          # Center Divider
COLOR_PLAYER = (0, 240, 255)      # Neon Cyan
COLOR_PLAYER_GLOW = (0, 180, 220)
COLOR_EZAN = (255, 74, 107)     # Neon Coral / Red
COLOR_EZAN_GLOW = (255, 30, 80)
COLOR_BALL = (255, 255, 255)      # Bright Core
COLOR_BALL_TRAIL = (0, 240, 255)
COLOR_TRAJECTORY = (255, 184, 0)  # Laser Amber Beam
COLOR_TEXT = (241, 245, 249)
COLOR_MUTED = (100, 116, 139)
COLOR_ACCENT = (0, 255, 163)      # Emerald Green

WIDTH = 1060
HEIGHT = 640
FPS = 60

# --- VOICE BANTER SYSTEM ---
class JarvisGameVoice:
    """Non-blocking background voice synthesis for Pygame."""

    def __init__(self, enabled: bool = True):
        self.enabled = enabled
        self._queue = queue.Queue()
        self._mouth = None
        self._last_speech_time = 0.0
        self._thread = None
        if self.enabled:
            self._thread = threading.Thread(target=self._worker, daemon=True)
            self._thread.start()

    def _worker(self):
        try:
            from core.mouth import JarvisMouth
            self._mouth = JarvisMouth()
        except Exception:
            self._mouth = None

        while True:
            text = self._queue.get()
            if text and self._mouth and self._mouth.voice:
                try:
                    list(self._mouth.speak(text))
                    self._mouth.wait_until_done()
                except Exception:
                    pass
            self._queue.task_done()

    def say(self, text: str, min_interval: float = 4.5):
        """Enqueue speech if cooldown has elapsed."""
        if not self.enabled:
            return
        now = time.time()
        if now - self._last_speech_time >= min_interval:
            self._last_speech_time = now
            self._queue.put(text)


VOICE_LINES = {
    "start": [
        "Tactical simulation online. Let us see how human reflexes match artificial intelligence, Biruk.",
        "Systems primed. Prepare yourself, Master Biruk.",
        "Initiating Cyberpong protocols. Good luck, sir."
    ],
    "jarvis_scores": [
        "Trajectory calculation confirmed. Point for EZAN.",
        "Clean deflection, sir. You will need higher velocity to breach my defense.",
        "Point registered. My predictive algorithms remain unyielding.",
        "Perhaps you should recalibrate your wrist angle, Master Biruk.",
        "Calculated. Point secured, sir."
    ],
    "player_scores": [
        "Impressive vector, Biruk! Recalibrating intercept dynamics.",
        "Well placed, sir. I won't let that angle slip again.",
        "Point to Master Biruk. Adapting neural defense.",
        "An unexpected spin. Commendable reflex, sir."
    ],
    "intense_rally": [
        "Ball velocity peaking! Focus, Master Biruk!",
        "Rally exceeding normal parameters. Spectacular pace, sir!",
        "Kinetic energy compounding. Keep up, Biruk!"
    ],
    "player_wins": [
        "Match point to Biruk! Exceptional performance, sir. You have outperformed my defensive network.",
        "Defeat registered. Outstanding reflexes, Master Biruk! You take the championship."
    ],
    "jarvis_wins": [
        "Match point concluded. Victory secured for EZAN. Excellent effort, sir, would you like a rematch?",
        "Simulation complete. EZAN victorious. A valiant battle, Master Biruk."
    ]
}


class Particle:
    """Sparks and explosion particles on ball impact."""
    def __init__(self, x, y, color):
        self.x = x
        self.y = y
        self.vx = random.uniform(-4, 4)
        self.vy = random.uniform(-4, 4)
        self.color = color
        self.radius = random.uniform(2, 4)
        self.life = random.randint(15, 30)
        self.max_life = self.life

    def update(self):
        self.x += self.vx
        self.y += self.vy
        self.vx *= 0.95
        self.vy *= 0.95
        self.life -= 1
        self.radius = max(0.5, self.radius * 0.94)

    def draw(self, surface):
        if self.life > 0:
            alpha = int((self.life / self.max_life) * 255)
            s = pygame.Surface((int(self.radius * 2), int(self.radius * 2)), pygame.SRCALPHA)
            c = (self.color[0], self.color[1], self.color[2], alpha)
            pygame.draw.circle(s, c, (int(self.radius), int(self.radius)), int(self.radius))
            surface.blit(s, (int(self.x - self.radius), int(self.y - self.radius)), special_flags=pygame.BLEND_ADD)


class CyberPongGame:
    def __init__(self):
        pygame.init()
        pygame.display.set_caption("CYBERPONG · BIRUK vs. EZAN")
        self.screen = pygame.display.set_mode((WIDTH, HEIGHT))
        self.clock = pygame.time.Clock()

        # Fonts
        self.font_large = pygame.font.SysFont("Inter, Noto Sans, Segoe UI, sans-serif", 54, bold=True)
        self.font_med = pygame.font.SysFont("Inter, Noto Sans, Segoe UI, sans-serif", 24, bold=True)
        self.font_small = pygame.font.SysFont("Inter, Noto Sans, Segoe UI, sans-serif", 15)

        # Voice system
        self.voice = JarvisGameVoice(enabled=True)

        # Game State
        self.reset_game()
        self.difficulty = 2  # 1: Casual, 2: Tactical, 3: Neural God
        self.show_trajectory = True
        self.game_over = False
        self.winner = ""

        # Initial speech
        self.voice.say(random.choice(VOICE_LINES["start"]))

    def reset_game(self):
        # Collections
        self.particles = []
        self.trail = []

        # Paddles
        self.p_width = 14
        self.p_height = 100

        self.player_x = 35
        self.player_y = HEIGHT // 2 - self.p_height // 2
        self.player_speed = 9

        self.jarvis_x = WIDTH - 35 - self.p_width
        self.jarvis_y = HEIGHT // 2 - self.p_height // 2
        self.jarvis_speed = 7.5

        # Ball
        self.ball_radius = 8
        self.reset_ball(direction=1)

        # Scores & Stats
        self.score_player = 0
        self.score_jarvis = 0
        self.rally_count = 0

    def reset_ball(self, direction=1):
        self.ball_x = WIDTH // 2
        self.ball_y = HEIGHT // 2
        base_speed = 7.0
        angle = random.uniform(-math.pi / 4, math.pi / 4)
        self.ball_vx = base_speed * math.cos(angle) * direction
        self.ball_vy = base_speed * math.sin(angle)
        self.trail.clear()
        self.rally_count = 0

    def calculate_jarvis_prediction(self):
        """Simulate ball bounce physics to predict exact y intercept on Jarvis paddle."""
        if self.ball_vx <= 0:
            return HEIGHT // 2, []  # Return to center while ball travels away

        sim_x = self.ball_x
        sim_y = self.ball_y
        sim_vx = self.ball_vx
        sim_vy = self.ball_vy

        points = [(int(sim_x), int(sim_y))]
        max_steps = 300

        for _ in range(max_steps):
            sim_x += sim_vx
            sim_y += sim_vy

            # Bounce off top or bottom wall
            if sim_y - self.ball_radius <= 0:
                sim_y = self.ball_radius
                sim_vy = -sim_vy
                points.append((int(sim_x), int(sim_y)))
            elif sim_y + self.ball_radius >= HEIGHT:
                sim_y = HEIGHT - self.ball_radius
                sim_vy = -sim_vy
                points.append((int(sim_x), int(sim_y)))

            # Reached Jarvis paddle line
            if sim_x >= self.jarvis_x:
                points.append((int(self.jarvis_x), int(sim_y)))
                return sim_y, points

        return sim_y, points

    def update_jarvis_ai(self):
        target_y, _ = self.calculate_jarvis_prediction()

        # Adjust AI behavior based on difficulty
        if self.difficulty == 1:
            # Casual: only tracks current ball position with jitter
            target = self.ball_y + random.uniform(-15, 15)
            spd = 5.2
        elif self.difficulty == 2:
            # Tactical: tracks predicted target with speed cap
            target = target_y
            spd = 7.2
        else:
            # Neural God Mode: intercepts with zero error
            target = target_y
            spd = 10.5

        # Move paddle toward target
        center_paddle = self.jarvis_y + self.p_height // 2
        if abs(center_paddle - target) > 8:
            if center_paddle < target:
                self.jarvis_y += min(spd, target - center_paddle)
            else:
                self.jarvis_y -= min(spd, center_paddle - target)

        # Clamp within screen bounds
        self.jarvis_y = max(10, min(HEIGHT - self.p_height - 10, self.jarvis_y))

    def create_sparks(self, x, y, color, count=18):
        for _ in range(count):
            self.particles.append(Particle(x, y, color))

    def update(self):
        if self.game_over:
            return

        # Player keyboard controls
        keys = pygame.key.get_pressed()
        if keys[pygame.K_w] or keys[pygame.K_UP]:
            self.player_y -= self.player_speed
        if keys[pygame.K_s] or keys[pygame.K_DOWN]:
            self.player_y += self.player_speed

        self.player_y = max(10, min(HEIGHT - self.p_height - 10, self.player_y))

        # Jarvis AI
        self.update_jarvis_ai()

        # Ball Motion
        self.ball_x += self.ball_vx
        self.ball_y += self.ball_vy

        # Trail recording
        self.trail.append((int(self.ball_x), int(self.ball_y)))
        if len(self.trail) > 14:
            self.trail.pop(0)

        # Wall Bounces (Top & Bottom)
        if self.ball_y - self.ball_radius <= 0:
            self.ball_y = self.ball_radius
            self.ball_vy = -self.ball_vy
            self.create_sparks(self.ball_x, 5, (0, 240, 255), 8)
        elif self.ball_y + self.ball_radius >= HEIGHT:
            self.ball_y = HEIGHT - self.ball_radius
            self.ball_vy = -self.ball_vy
            self.create_sparks(self.ball_x, HEIGHT - 5, (0, 240, 255), 8)

        # Collision: Player Paddle (Left)
        player_rect = pygame.Rect(self.player_x, self.player_y, self.p_width, self.p_height)
        ball_rect = pygame.Rect(self.ball_x - self.ball_radius, self.ball_y - self.ball_radius, self.ball_radius * 2, self.ball_radius * 2)

        if ball_rect.colliderect(player_rect) and self.ball_vx < 0:
            self.ball_x = self.player_x + self.p_width + self.ball_radius
            self.ball_vx = -self.ball_vx * 1.05  # Slight speed boost on hit
            # Angle variation based on where paddle was hit
            offset = (self.ball_y - (self.player_y + self.p_height / 2)) / (self.p_height / 2)
            self.ball_vy = offset * 6.5
            self.rally_count += 1
            self.create_sparks(self.player_x + self.p_width, self.ball_y, COLOR_PLAYER, 20)

            if self.rally_count == 6 or self.rally_count == 12:
                self.voice.say(random.choice(VOICE_LINES["intense_rally"]), min_interval=6.0)

        # Collision: Jarvis Paddle (Right)
        jarvis_rect = pygame.Rect(self.jarvis_x, self.jarvis_y, self.p_width, self.p_height)
        if ball_rect.colliderect(jarvis_rect) and self.ball_vx > 0:
            self.ball_x = self.jarvis_x - self.ball_radius
            self.ball_vx = -self.ball_vx * 1.05
            offset = (self.ball_y - (self.jarvis_y + self.p_height / 2)) / (self.p_height / 2)
            self.ball_vy = offset * 6.5
            self.rally_count += 1
            self.create_sparks(self.jarvis_x, self.ball_y, COLOR_EZAN, 20)

            if self.rally_count == 6 or self.rally_count == 12:
                self.voice.say(random.choice(VOICE_LINES["intense_rally"]), min_interval=6.0)

        # Scoring
        if self.ball_x < 0:
            # Jarvis Scores
            self.score_jarvis += 1
            self.create_sparks(20, self.ball_y, COLOR_EZAN, 35)
            if self.score_jarvis >= 7:
                self.game_over = True
                self.winner = "EZAN"
                self.voice.say(random.choice(VOICE_LINES["jarvis_wins"]), min_interval=1.0)
            else:
                self.voice.say(random.choice(VOICE_LINES["jarvis_scores"]))
                self.reset_ball(direction=-1)

        elif self.ball_x > WIDTH:
            # Player (Biruk) Scores
            self.score_player += 1
            self.create_sparks(WIDTH - 20, self.ball_y, COLOR_PLAYER, 35)
            if self.score_player >= 7:
                self.game_over = True
                self.winner = "BIRUK"
                self.voice.say(random.choice(VOICE_LINES["player_wins"]), min_interval=1.0)
            else:
                self.voice.say(random.choice(VOICE_LINES["player_scores"]))
                self.reset_ball(direction=1)

        # Update Particles
        for p in self.particles[:]:
            p.update()
            if p.life <= 0:
                self.particles.remove(p)

    def draw(self):
        self.screen.fill(COLOR_BG)

        # 1. Subtle Grid Lines
        for x in range(0, WIDTH, 60):
            pygame.draw.line(self.screen, COLOR_GRID, (x, 0), (x, HEIGHT), 1)
        for y in range(0, HEIGHT, 60):
            pygame.draw.line(self.screen, COLOR_GRID, (0, y), (WIDTH, y), 1)

        # 2. Center Net
        dash_len = 15
        gap = 10
        for y in range(10, HEIGHT - 10, dash_len + gap):
            pygame.draw.line(self.screen, COLOR_NET, (WIDTH // 2, y), (WIDTH // 2, y + dash_len), 2)

        # 3. Jarvis Trajectory Sight Beam (Amber laser)
        if self.show_trajectory and self.ball_vx > 0:
            _, points = self.calculate_jarvis_prediction()
            if len(points) >= 2:
                for i in range(len(points) - 1):
                    pygame.draw.line(self.screen, (100, 70, 0), points[i], points[i+1], 2)
                    pygame.draw.circle(self.screen, COLOR_TRAJECTORY, points[i+1], 3)

        # 4. Ball Motion Trail
        for i, (tx, ty) in enumerate(self.trail):
            alpha = int((i / len(self.trail)) * 140)
            r = int(self.ball_radius * (i / len(self.trail)))
            if r > 0:
                surf = pygame.Surface((r * 2, r * 2), pygame.SRCALPHA)
                pygame.draw.circle(surf, (0, 240, 255, alpha), (r, r), r)
                self.screen.blit(surf, (tx - r, ty - r), special_flags=pygame.BLEND_ADD)

        # 5. Ball
        ball_surf = pygame.Surface((self.ball_radius * 4, self.ball_radius * 4), pygame.SRCALPHA)
        # Glow halo
        pygame.draw.circle(ball_surf, (0, 240, 255, 60), (self.ball_radius * 2, self.ball_radius * 2), self.ball_radius * 2)
        # Core
        pygame.draw.circle(ball_surf, COLOR_BALL, (self.ball_radius * 2, self.ball_radius * 2), self.ball_radius)
        self.screen.blit(ball_surf, (int(self.ball_x - self.ball_radius * 2), int(self.ball_y - self.ball_radius * 2)), special_flags=pygame.BLEND_ADD)

        # 6. Paddles (with glowing neon borders)
        # Player (Left Cyan)
        p_surf = pygame.Surface((self.p_width + 12, self.p_height + 12), pygame.SRCALPHA)
        pygame.draw.rect(p_surf, (0, 240, 255, 50), (0, 0, self.p_width + 12, self.p_height + 12), border_radius=6)
        pygame.draw.rect(p_surf, COLOR_PLAYER, (6, 6, self.p_width, self.p_height), border_radius=4)
        self.screen.blit(p_surf, (self.player_x - 6, int(self.player_y - 6)), special_flags=pygame.BLEND_ADD)

        # Jarvis (Right Coral/Red)
        j_surf = pygame.Surface((self.p_width + 12, self.p_height + 12), pygame.SRCALPHA)
        pygame.draw.rect(j_surf, (255, 74, 107, 50), (0, 0, self.p_width + 12, self.p_height + 12), border_radius=6)
        pygame.draw.rect(j_surf, COLOR_EZAN, (6, 6, self.p_width, self.p_height), border_radius=4)
        self.screen.blit(j_surf, (self.jarvis_x - 6, int(self.jarvis_y - 6)), special_flags=pygame.BLEND_ADD)

        # 7. Particles
        for p in self.particles:
            p.draw(self.screen)

        # 8. Scoreboard & HUD Header
        p_score_txt = self.font_large.render(str(self.score_player), True, COLOR_PLAYER)
        j_score_txt = self.font_large.render(str(self.score_jarvis), True, COLOR_EZAN)
        self.screen.blit(p_score_txt, (WIDTH // 4, 30))
        self.screen.blit(j_score_txt, (3 * WIDTH // 4 - j_score_txt.get_width(), 30))

        # Names
        p_lbl = self.font_med.render("BIRUK (HUMAN)", True, COLOR_PLAYER)
        j_lbl = self.font_med.render("EZAN (NEURAL AI)", True, COLOR_EZAN)
        self.screen.blit(p_lbl, (self.player_x, 20))
        self.screen.blit(j_lbl, (self.jarvis_x - j_lbl.get_width() + self.p_width, 20))

        # Bottom HUD Info
        diff_names = {1: "CASUAL", 2: "TACTICAL", 3: "NEURAL GOD"}
        diff_txt = self.font_small.render(f"AI DIFFICULTY: [1-3]: {diff_names[self.difficulty]}", True, COLOR_ACCENT)
        traj_txt = self.font_small.render(f"[T] TRAJECTORY RAY: {'ON' if self.show_trajectory else 'OFF'}", True, COLOR_TRAJECTORY)
        help_txt = self.font_small.render("Controls: [W/S] or [UP/DOWN] Move Paddle | [ESC] Exit", True, COLOR_MUTED)

        self.screen.blit(diff_txt, (35, HEIGHT - 30))
        self.screen.blit(traj_txt, (280, HEIGHT - 30))
        self.screen.blit(help_txt, (WIDTH - help_txt.get_width() - 35, HEIGHT - 30))

        # Game Over Overlay
        if self.game_over:
            overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
            overlay.fill((0, 0, 0, 180))
            self.screen.blit(overlay, (0, 0))

            color = COLOR_PLAYER if self.winner == "BIRUK" else COLOR_EZAN
            win_txt = self.font_large.render(f"{self.winner} WINS THE TRIAL!", True, color)
            sub_txt = self.font_med.render("Press [SPACE] for a Rematch  |  [ESC] Exit", True, COLOR_TEXT)

            self.screen.blit(win_txt, (WIDTH // 2 - win_txt.get_width() // 2, HEIGHT // 2 - 50))
            self.screen.blit(sub_txt, (WIDTH // 2 - sub_txt.get_width() // 2, HEIGHT // 2 + 30))

        pygame.display.flip()

    def run(self):
        running = True
        while running:
            self.clock.tick(FPS)

            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.KEYDOWN:
                    if event.key in (pygame.K_ESCAPE, pygame.K_q):
                        running = False
                    elif event.key == pygame.K_t:
                        self.show_trajectory = not self.show_trajectory
                    elif event.key == pygame.K_1:
                        self.difficulty = 1
                    elif event.key == pygame.K_2:
                        self.difficulty = 2
                    elif event.key == pygame.K_3:
                        self.difficulty = 3
                    elif event.key == pygame.K_SPACE and self.game_over:
                        self.game_over = False
                        self.reset_game()
                        self.voice.say("Rematch initiated. Let us begin again, sir.")

            self.update()
            self.draw()

        pygame.quit()


def launch_game():
    game = CyberPongGame()
    game.run()


if __name__ == "__main__":
    launch_game()
