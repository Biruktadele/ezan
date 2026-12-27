# Expert Video Editing Playbook (Remotion, Kdenlive/MLT & FFmpeg)

Professional editorial, motion-graphics, color-grading, audio-mastering, and pacing standards for EZAN's Hybrid AI Video Studio.

---

## 1. Story, Hook & Retention Pacing
- **First 2–3 Seconds (The Hook):** Open on the strongest visual or clearest value proposition — never a slow fade-in from black or empty logo wait.
- **Visual Beat Changes:** Change framing, motion direction, cut, or B-roll every **2–4 seconds** in short-form vertical video (9:16), and every **4–7 seconds** in 16:9 explainers.
- **Cut on Action / Beat:** Place cuts on motion peaks, sentence finishes, or percussive music beats.
- **Kill Dead Air:** Trim filler pauses > 0.4s in talking-head/social edits; keep natural breaths where emotional weight matters.
- **Show, Don't Repeat:** Never put the exact same sentence in `headline`, `subheadline`, AND `caption` at once. Each element should add new meaning or stay blank.

---

## 2. Typography Restraint Rule (CRITICAL — EZAN Default)
- **Clean First:** Default to clean, legible modern sans-serif (`font_asset_id = ""`, system/Inter) unless the project genuinely calls for stylized display typography.
- **Use Fancy Fonts ONLY When Justified:**
  - *Gaming / Pixel:* `PressStart2P`
  - *Cyber / Futuristic Hardware:* `Orbitron` or `Syne`
  - *High-Energy Sports / Launch Poster:* `BebasNeue` or `Anton`
  - *Luxury / Editorial / Documentary:* `PlayfairDisplay` or `Cinzel`
  - *Playful / Comic / Street:* `Bangers`, `PermanentMarker`, or `Pacifico`
- **No Unnecessary Text:** If the image or video already speaks for itself (or already contains embedded text/logos), keep captions minimal or empty so the visual stays uncluttered and cinematic.
- **Readable Sizing & Safe Zones:** Keep 9:16 captions inside the central vertical band (avoid bottom 20% UI icons and top 12% status bars on TikTok/Reels). Max 2 lines, 3–7 words per beat.

---

## 3. Remotion Motion Graphics & Spring Physics
- **Frame-Accurate Only:** Drive every animation from `useCurrentFrame()` and `useVideoConfig()` — never CSS transitions or Tailwind `animate-*` classes.
- **Staggered Overlapping Action:** Avoid landing every element on frame 0 (looks robotic). Stagger sibling entrances by **3–6 frames**.
- **Physical Spring Tuning:**
  - *Snappy UI / Caption:* `mass: 0.6, stiffness: 160, damping: 16, overshootClamping: true`
  - *Cinematic Heavy Settle:* `mass: 1.8, stiffness: 90, damping: 18`
- **Smooth Ken Burns:** Use eased progress (`Easing.inOut(Easing.cubic)`) with restrained scale (`1.0 → 1.08` or `1.08 → 1.0`), never jerky linear zooms or excessive panning.
- **Restraint Over Gimmicks:** Use at most one accent color, subtle vignette gradients for contrast, and 0–1 transparent overlay only when it matches the mood.

---

## 4. Kdenlive / MLT Timeline & Color Standards
- **MLT XML Order:** Always declare every `<producer>` before any `<playlist>` referencing it, and include `<playlist id="main_bin">` matching `<mlt producer="main_bin">`.
- **Track Stack (Bottom → Top):** Primary Video/Images → B-Roll / Overlays → Captions / Titles → Music Bed → Timed SFX.
- **Color Correction Hierarchy (Use Scopes!):**
  1. Exposure & White Balance (Waveform + RGB Parade).
  2. Contrast (Lift / Gamma / Gain or curves).
  3. Creative Grade / 3D LUT (Vectorscope — protect skin tones on the skin-tone line!).
- **Adaptive Media Handling:** Even with only 1–2 images, alternate Ken Burns direction (`in → pan → out`), pair subtle whoosh/pop SFX on cuts, and keep duration crisp (`8–12s`).

---

## 5. FFmpeg Production & Audio Mastering
- **Two-Pass Loudness Normalization (`loudnorm`):**
  - Target `-14 LUFS` (YouTube / Reels / TikTok) or `-16 LUFS` (podcasts/mobile), True Peak `-1.5 dBTP`.
- **Smooth Transitions (`xfade`):**
  - Always normalize all input clips to matching resolution, FPS, and `format=yuv420p` before `xfade`.
  - `offset = clip1_duration - transition_duration`.
- **3D LUT Application (`lut3d`):**
  - Use `interpolation=tetrahedral` for smooth cinematic gradients: `-vf "lut3d=file.cube:interp=tetrahedral"`.
- **Sound Design Balance:**
  - Dialogue: `0 dB` lead (`-14 LUFS` integrated)
  - Music bed: `-14 dB` to `-18 dB` under voice (ducked when speaking)
  - SFX transitions (whoosh/pop/hit): `-8 dB` to `-12 dB`, sparse and beat-locked
- **Delivery Encoding:** `libx264 -preset medium -crf 18 -pix_fmt yuv420p -movflags +faststart`, AAC `192–320 kbps`.
