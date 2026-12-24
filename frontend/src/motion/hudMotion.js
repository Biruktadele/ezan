/**
 * Centralized motion design tokens for Framer Motion.
 * Matches CSS tokens in index.css (--ease-hud, --dur-fast, --dur-base, --dur-slow).
 */
export const HUD_EASE = [0.22, 1, 0.36, 1];

export const HUD_TRANSITIONS = {
  micro: { duration: 0.14, ease: HUD_EASE },
  component: { duration: 0.22, ease: HUD_EASE },
  panel: { duration: 0.3, ease: HUD_EASE },
  expand: { duration: 0.2, ease: HUD_EASE },
};

export const PANEL_ENTER_LEFT = {
  initial: { opacity: 0, x: -10 },
  animate: { opacity: 1, x: 0 },
  transition: HUD_TRANSITIONS.panel,
};

export const PANEL_ENTER_RIGHT = {
  initial: { opacity: 0, x: 10 },
  animate: { opacity: 1, x: 0 },
  transition: HUD_TRANSITIONS.panel,
};

export const CONSOLE_OVERLAY = {
  initial: { opacity: 0, y: 14, scale: 0.985 },
  animate: { opacity: 1, y: 0, scale: 1 },
  exit: { opacity: 0, y: 10, scale: 0.985 },
  transition: HUD_TRANSITIONS.component,
};

export const MESSAGE_ENTER = {
  initial: { opacity: 0, y: 6 },
  animate: { opacity: 1, y: 0 },
  transition: HUD_TRANSITIONS.micro,
};
