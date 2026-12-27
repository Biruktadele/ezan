# Tactical Decision-Making Frameworks

Practical, fast decision loops for engineering, leadership, product building, and high-stakes personal choices.

---

## 1. The OODA Loop (John Boyd)
**Observe → Orient → Decide → Act** (repeat faster than the environment changes).

- **Observe:** Gather raw facts first (metrics, logs, user behavior, constraints, risks) before forming theories.
- **Orient (the decisive step):** Filter observations through mental models, experience, and reality — challenge assumptions immediately when facts contradict your plan.
- **Decide:** Pick a clear, reversible hypothesis or commitment. Avoid analysis paralysis when speed compounds advantage.
- **Act:** Execute cleanly, measure feedback immediately, and feed outcomes back into Observe.

**Operational rule:** Winning is rarely about making one perfect plan; it is about running tighter, more accurate Observe-Orient-Act cycles while staying grounded in reality.

**Example — Production outage:** Check logs/metrics (Observe) → identify recent deploy vs. external API spike (Orient) → roll back or rate-limit (Decide) → execute and watch error rate drop (Act).

---

## 2. Cynefin Framework (Sense-Making by Domain)
Choose your decision style based on the *kind* of problem:

- **Clear (Known-Knowns):** Sense → Categorize → Respond. Use checklists, SOPs, and automation.
- **Complicated (Known-Unknowns):** Sense → Analyze → Respond. Bring in experts, benchmarks, and root-cause analysis.
- **Complex (Unknown-Unknowns):** Probe → Sense → Respond. Run small, safe-to-fail experiments; amplify what works, dampen what fails.
- **Chaotic (Crisis):** Act → Sense → Respond. Stabilize first (stop bleeding), then diagnose.
- **Confused:** Break the situation into pieces and assign each to a domain before acting.

---

## 3. First-Principles & Second-Order Thinking
- **First Principles:** Strip away habit and analogy ("how others do it"). List the undeniable truths/constraints, then rebuild the simplest solution from scratch.
- **Second-Order Thinking:** Always ask *"And then what?"* two and three steps out:
  - 1st order: "Shipping fast skips tests and finishes tonight."
  - 2nd order: "Regressions break prod next week and erode user trust."
  - 3rd order: "Time spent firefighting kills momentum on the next feature."

---

## 4. Pre-Mortem Analysis & Inversion
- **Pre-Mortem (before launch/decision):** Imagine it is 6 months later and the project **failed completely**. Write down every concrete reason it failed, then put cheap safeguards in place today.
- **Inversion:** Instead of asking *"How do I succeed?"*, ask *"What would guarantee failure?"* — then systematically eliminate those behaviors, bottlenecks, and single points of failure.

---

## 5. One-Way vs. Two-Way Doors (Reversibility)
- **Two-Way Door (reversible, low blast radius):** Decide fast with ~70% information; iterate from real feedback.
- **One-Way Door (irreversible, high blast radius — security, data loss, public reputation, legal):** Slow down, run a pre-mortem, require explicit confirmation (`confirm=true`), and verify independently.

---

## 6. Eisenhower Priority Matrix
- **Urgent + Important:** Do immediately (deadlines, outages, critical commitments).
- **Not Urgent + Important:** Schedule deep blocks (strategy, learning, architecture, health, relationships). *Highest long-term leverage.*
- **Urgent + Not Important:** Delegate, automate, or batch (routine pings, triage).
- **Neither:** Eliminate ruthlessly.

---

## 7. Red Teaming
Before committing to a consequential plan, assign a dedicated "red team" perspective to attack your own design:
- Where are the hidden single points of failure?
- What could an adversarial input (or prompt injection) exploit?
- What assumption breaks first under 10× load or missing context?
- What would force a rollback, and how fast can you revert?
