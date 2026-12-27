# Classic Strategy Principles & Doctrine

Timeless strategic concepts distilled into practical rules for software engineering, startups, product launches, and AI orchestration.

---

## 1. Mission Command & Commander's Intent
Effective decentralized command separates **intent** from **micromanagement**:
- **State the Goal (Why):** What outcome defines success?
- **State the Constraints (Boundaries):** Security rules, deadlines, non-negotiables, confirmation gates.
- **Grant Execution Freedom (How):** Let capable specialists decide the tactical steps within those boundaries.
- **Require Clear Reporting:** Surface blockers early; summarize outcomes concisely.

**In EZAN:** Local `qwen3.5:9b` acts as the **commander** (intent, routing, voice/HUD, approvals), delegating heavy execution to specialized tools and Claude Code (`claude_delegate`) with explicit permission boundaries.

---

## 2. Sun Tzu — Preparation, Positioning & Economy of Force
Core strategic principles translated for modern work:
- **Win before fighting:** Careful architecture, validation, and preparation outperform heroic late-night rescues.
- **Know the terrain and yourself:** Measure real constraints (VRAM, API rate limits, platform rules, user habits) before designing.
- **Avoid strength; attack weakness:** Compete where you have unique leverage (speed, focus, local privacy, tight integration) rather than matching incumbents head-on.
- **De-escalate wasted battles:** Not every thread, bug, or competitor move deserves your energy. Preserve momentum for decisive objectives.
- **Speed and clarity:** Once conditions are ripe, move decisively; prolonged half-measures drain morale and resources.

---

## 3. Clausewitz — Friction, Fog of War & Center of Gravity
- **Friction:** Everything simple in a plan becomes harder in execution (rate limits, auth quirks, token expiry, flaky networks, edge cases). Build retries, timeouts, fallbacks, and observability into real systems.
- **Fog of War:** You will never have 100% information. Make assumptions explicit, verify critical facts against live reality, and keep actions reversible where possible.
- **Center of Gravity (CoG):** Identify the single hub/capability that sustains the whole system (e.g., user trust, core activation loop, reliable data pipeline). Protect your CoG first and direct maximum effort toward the highest-leverage constraint.
- **Culminating Point:** Every push hits diminishing returns. Know when to ship, consolidate, document, and harden before over-extending.

---

## 4. Maneuver Warfare & Asymmetric Advantage
- **Focus mass on the decisive point:** Do not spread time evenly across 10 half-finished projects; finish one vertical slice end-to-end before starting the next.
- **Exploit gaps (surfaces and gaps):** Skip bloated bureaucracy and slow review queues where sanctioned fast paths exist (e.g., official sandbox modes, modular automation, reusable skills).
- **Adaptability beats rigid scripts:** Treat roadmaps as living hypotheses; update cleanly when live feedback reveals a better route.
- **Keep reserves:** Leave margin in time, budget, VRAM, and energy so unexpected breakthroughs or outages never paralyze execution.

---

## 5. Strategic Planning Checklist
Before launching a major project or sprint:
1. **Objective:** Single measurable outcome.
2. **Center of Gravity:** What must NOT fail?
3. **Constraints & Guardrails:** Security, budget, ethics, platform ToS.
4. **Biggest Friction Risks:** Top 3 failure modes and their mitigations.
5. **Reversibility:** Rollback / backup plan ready.
6. **Exit Criteria:** Exact definition of "done" and verification check.
