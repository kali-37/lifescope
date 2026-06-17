# LifeScope: The Human ↔ Machine Model

*A synthesis of six web-grounded research dossiers (Vedic philosophy, Ayurveda/dinacharya,
chronobiology, flow/dopamine/burnout neuroscience, sedentary-body physiology, calm-tech/behavior
design), fused into a concrete, measurable model and hardened by an adversarial critique pass.
This is the conceptual spec the implementation plan builds from.*

> **Note on the webcam.** The research below was deliberately grounded in *what the system can
> see today* and therefore treats webcam presence as a not-yet-built **Tier-B** sensor. We **are**
> adding the webcam (local OpenCV Haar face-presence, frames never sent to AI). When built, the
> Tier-B "Embodiment" signals (sitting bout, microbreak cadence) flip from latent (weight 0) to
> live — no model rewrite, exactly as the tiered design intends. Until then, the **snapshot-gap =
> away-from-screen** signal gives us a zero-cost baseline for free.

---

## 0. Ground truth (what the system can actually see)

**Per-snapshot row** (`snapshots`, one row per monitor per fixed interval):
`{timestamp, date, hour, monitor_index, activity, category∈{deep_work, learning, distraction,
communication, break}, dopamine_level∈{low, medium, high}, focus_score∈0..100, app_name, details,
discipline_alert∈{0,1}, tags(JSON[]), interval_minutes, session_id}`

**Sessions** `{session_id, started_at, ended_at, total_snaps}`.

**Screen-state gate** (`activity.py` → `ActivityGate.current_state` → `ScreenState`):
`ACTIVE / IDLE / LOCKED / DISPLAY_OFF`. Capture happens only in `ACTIVE`/`IDLE`. A **gap in the
snapshot stream** (no rows for ≥ 2 expected intervals) is a first-class signal: the person was
away from the screen.

---

## 1. The reframe

Every productivity tracker puts "productive" and "unproductive" at opposite ends of one axis. That
axis is wrong. A machine is *maximally* productive — it holds one load at constant duty cycle until
it fails, never tips into anxiety, never recovers. If "more uninterrupted output" were the goal, a
four-hour unbroken coding marathon would be a triumph and the machine would be the ideal human. The
Gita (6.16–6.17) says the opposite: yoga belongs to neither the one who overworks nor the one who is
slothful, but to the one who is *measured* — `yuktahara-viharasya` — in work, recreation, food, and
sleep.

**The Machine pole is not productivity. It is unbroken grind, chronotype violation, cheap-dopamine
looping, and effort that is never recovered.** Modern science names the same failure modes:
Kleitman's ultradian trough overridden, Ericsson's ceiling on real daily focus, Maslach's exhaustion
from unrecovered stress, Lembke's dopamine see-saw crashing below baseline, Biswas's sedentary risk
that bends on the *duration of the unbroken sit*.

**The Human pole is not rest instead of work — it is *sattva*:** rhythmic, recovered, balanced
engagement that includes both clear focused deep work and genuine restorative rest. Not all
stillness is equal and not all activity is equal — a break spent doomscrolling (tamasic) restores
nothing; it is the machine's crash phase in the costume of a break. A long flow state, by contrast,
is human flourishing, not a fault.

So the verdict is liberating, not puritanical: **deep work is good, even beautiful, when it is
rhythmic and recovered.** The failure is not the work; it is losing the rhythm *to* the work —
grinding past the trough as focus erodes, working into your own biological night, refusing the
recovery that is the structural other half of effort. **Long legitimate flow is rewarded, not
punished;** a marathon is flagged only when corroborating machine-signatures (eroding focus, rising
alerts, dopamine drift) show the work has curdled into grind.

LifeScope's job: detect **which of four states** a stretch of time occupies — *sattvic focus,
sattvic rest, rajasic grind, tamasic loop* — and nudge, calmly and rarely, back toward rhythm.

> **Privacy footer.** LifeScope analyzes screenshots via a vision-model API — screen contents leave
> your machine each interval. The webcam is local-only (presence boolean, frames never transmitted).
> Mitigations are first-class: a per-`app_name` capture **blocklist**, a documented API destination,
> an optional local-model backend, and `SAVE_SCREENSHOTS` retention control. No copy claims a
> locality the data flow doesn't have.

---

## 2. The Human ↔ Machine Index (HMI)

A single signed score **HMI ∈ [−100, +100]**, centered at 0. Negative = Machine pole; Positive =
Human pole. Chart orientation: `< Machine ——|—— Human >`.

### 2.1 Computation — coverage + graceful degradation

Each available signal produces a normalized component `sᵢ ∈ [−1, +1]`. Weights renormalize over
only the signals whose data source is present, so a sensor-absent build is *normal*, not broken:

```
present  = { i : signal i has data this period }
HMI      = 100 × clamp( Σ_{i∈present} (wᵢ / Σ_{j∈present} wⱼ) × sᵢ , −1, +1 )
coverage = Σ_{i∈present} wᵢ        (of the full 1.00 weight budget)
```

The needle always ships with a **coverage %** and confidence band. Below ~50% coverage the UI shows
a translucent needle and headline "partial reading."

**Degraded-mode contract:**

| Sensor state | Effect |
|---|---|
| `DISPLAY_OFF`/`LOCKED` (snapshot gap) | Treated as away-from-screen → candidate restorative rest / break. Not penalized. |
| Daemon off / long gap | Period excluded from grind counters; counted as neither work nor rest. |
| Tier-B signals absent | Weight 0, renormalized out; Embodiment sub-score low-confidence or hidden. |
| App on capture-blocklist | No snapshot; interval excluded, never inferred as idle work. |
| Multi-monitor | Collapse to one logical timeline per tick: max focus_score / dominant category across monitors. |

### 2.2 Input signals

**Tier A — computable now** (snapshots + timestamps + screen-gate only):

| # | Signal | Grounding | Pole | Rule → `s` (−1…+1) | `w` |
|---|--------|-----------|------|--------------------|-----|
| 1 | **Unbroken-grind duration (flow-protected)** — longest continuous `deep_work`/`learning` run, no snapshot gap | Rajas; BRAC ~90-min trough; Ericsson | Machine *only if grind, not flow* | Base `+1` if ≤ 75 min, `0` at ~90, → `−1` by ≥130 min. **Flow gate:** negative term × grind-factor `g∈[0,1]` from focus decline + rising alerts + dopamine drift. Stable focus, no alerts → `g≈0` → ~`0` (flow, protected). Eroding + alerts → `g≈1` → full penalty. | **0.20** |
| 2 | **Chronotype-relative late-work** — demanding work inside the user's personal biological-night window | Dinacharya; SCN/cortisol; social jetlag | Machine | Window learned from personal sleep midpoint; cold-start 23:00–05:00, config-overridable. `+1` none in-window → `−1` at ≥90 min. Penalizes **midpoint variance** (social jetlag), not absolute hour — a stable late chronotype isn't punished. | **0.14** |
| 5 | **Cheap-dopamine ratio (two-factor)** — high-dopamine non-restorative ÷ genuine focus | Tamas; Lembke | Machine | Counts as cheap-dopamine **only if** `dopamine=high` **AND NOT** (`category∈{deep_work,learning}` OR `focus>55`) — exempts a focused lecture. `+1` at ≤0.1; `0` ~0.4; `−1` at ≥1.0. | **0.13** |
| 9 | **Focus-with-recovery (the hinge)** — intense blocks followed by a low-load gap vs. back-to-back | Flow recovery; yukta rhythm | The hinge | `+1` if intense blocks matched by recovery; `−1` if back-to-back. A snapshot gap after a deep block = genuine recovery. | **0.13** |
| 10 | **Sleep-window regularity** — nightly gap between last & first snapshot; scored on regularity not duration | Sleep-regularity-index | Human | `+1` stable midpoint; `−1` high variance. Proxy, labeled. | **0.08** |
| 11 | **Attention-residue cost of nudges** — switches induced by a mistimed nudge | Leroy residue | Machine (cost) | `0` until `nudges` table exists; then small `−` per residue event, floored. | **0.04** |

**Tier B — `needs-sensor`** (weight 0 until built; renormalized out). *Webcam build moves 3,4,6 live:*

| # | Signal | Requires | Pole | `w` (latent) |
|---|--------|----------|------|------|
| 3 | Microbreak cadence | real break/away events (webcam) | Human | 0.06 |
| 4 | Sitting bout / interruption | webcam presence / IMU | Machine | 0.06 |
| 6 | Restorative-content presence | calm/nature tag validation | Human | 0.05 |
| 7 | Movement adherence | movement input / health import | Human | 0.05 |
| 8 | Water adherence | hydration input | Human | 0.04 |

Tier-A weights sum to 0.72 and renormalize to 1.00 when Tier B is absent. Front-loaded on the two
best-evidenced signatures (flow-protected grind #1 + recovery hinge #9).

**Anti-gaming gate:** a `focus_score` pinned at 100 for hours is neither auto-rewarded nor
auto-punished. Read through Signal 1's grind-factor: pinned-high **with rising alerts/dopamine
drift** = anxious hypervigilance → penalized; pinned-high **stable, no alerts, bounded by a recovery
gap** = protected flow.

### 2.3–2.6 Robustness
- **Off-screen exercise caveat:** runs-10k-then-codes looks identical to pure-sedentary. Embodiment
  is screen/presence-only and low-confidence, never a headline, until a manual "I moved" toggle /
  health import supplies data.
- **Personalization & cold-start:** every threshold ships as a population default, then a 1–2 week
  calibration sets personal percentiles and learns the sleep midpoint/chronotype.
- **Four-state classifier** (drives reframe copy + crash surfacing):

  | | Low/med dopamine | High dopamine |
  |---|---|---|
  | High, stable focus (>55, low variance, no alerts) | **Sattvic focus** (flow, protected) | borderline; `learning`→sattvic else watch |
  | Low focus | **Sattvic rest** if gap/`break`+low-dopamine; else idle drift | **Tamasic loop** (cheap-dopamine scroll) |
  | High focus + eroding + alerts (g→1) | **Rajasic grind** | Rajasic grind tipping to crash |

- **Validation/falsifiability:** ship a 1-tap daily energy/mood check; validate HMI by correlating
  it against self-reported energy and next-day focus. Part of v1, not optional.

---

## 3. Sub-scores (each in [−100,+100], own coverage %)

- **A. RHYTHM** — *oscillating, or flatlined?* Signals 1, 9. Drives the "running flat-out" reframe.
- **B. EMBODIMENT** — *a body, or just a terminal?* Signals 4, 7, 8 (Tier B). Low-confidence /
  hidden until webcam + movement inputs exist.
- **C. ATTENTION-QUALITY** — *flow vs fragmentation vs cheap loop?* Signal 5 + context-switch rate +
  focus variance.
- **D. RECOVERY** — *real rest, or theater?* Signals 9, 10 + inferred restorative rest (gap +
  last-category + low-dopamine). Pseudo-break (`break`+`dopamine=high`) excluded.
- **E. BALANCE / RESTRAINT** — *a whole life, or pure artha?* Signal 2, 10 + Purushartha wheel
  (kama ← live `communication` category). Observation, never verdict; user-mutable.

---

## 4. Nudge philosophy & rules

**Core principle (Calm Tech + Fogg B=MAP + SDT):** success is not obedience rate — it is how rarely
the system must interrupt to be useful. A nudge that lands mid-flow and is dismissed fails twice.

**P0 prerequisite — `nudges` table** (fatigue/snooze/residue inert until populated):
```sql
CREATE TABLE IF NOT EXISTS nudges (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    fired_at       DATETIME NOT NULL,
    type           TEXT NOT NULL,
    trigger_signal TEXT,
    outcome        TEXT,            -- shown | snoozed | declined | completed | suppressed
    snooze_until   DATETIME,
    session_id     TEXT NOT NULL
);
```

**When NOT to nudge:** during detected flow (queue, release at next gap/switch/block-end); within a
≥20-min cooldown; above ≤1–2 nudges/hour (batch rest into digest); when a type's decline rate climbs.

**When to nudge:** on detected break-readiness — snapshot-gap (return-from-away), category/app switch,
end of deep block, or falling focus. Never the wall clock.

**Tone (SDT):** one line ≤~12 words, one sub-30s action, "you could…" not "you must…"; lint out
controlling words; mix in competence affirmations; always a remembered snooze/decline.

**Escalation:** peripheral glyph → in-context toast at next boundary → (health-critical only) one
gentle modal.

**Nudge types** (trigger → suppress-if → ≤12-word action):

| Nudge | Trigger | Suppress if | Action |
|-------|---------|-------------|--------|
| Step-away break | deep block ≥~85 min & grind-factor rising, at switch/gap | flow (g≈0) & block <110 min | "~90 min in — step away a few minutes?" |
| Movement *(webcam)* | sitting ≥30 min | just moved | "Stand up — 10 squats or a lap?" |
| Hydration *(Tier B)* | ~45–60 min dry, bundled w/ movement | logged recently | "Grab some water while you're up." |
| Breath pause | long high-input stretch, no shift | in protected flow | "60 seconds of slow breathing?" |
| No-phone / restorative | Signal 5 rising OR grind→loop crash | genuine rest already present | "Real break beats the scroll — fancy a walk?" |
| Wind-down | demanding work past personal cutoff | in flow → digest-only; max 1/night | "Late one. Wind down when you're ready." |
| Crash-pattern surface | grind block → tamasic-loop block | — | digest-only, never a popup |
| Eye-rest 20-20-20 | continuous screen presence | — | passive peripheral timer only |

**Bundling:** pair movement + hydration + distance-gaze + breath into one "step away, drink, look
far, breathe" micro-recovery — interruption cost paid once.

---

## 5. Markdown prompt files (`lifescope/prompts/`)

```
prompts/
  _voice.md        # shared guardrails — included in every generation (most important file)
  _context.md      # runtime variables the model may reference
  _examples.md     # few-shot good/bad pairs
  nudges/  step_away.md  breath.md  restorative_break.md  wind_down.md
           movement.md  hydration.md     # rendered only when Tier-B sources exist
  digests/ session_digest.md  weekly_balance.md
```

`_voice.md` hard rules: max 12 words, one line, one sub-30s action; autonomy-supportive; BANNED
{must, should, have to, failed, lazy, don't, need to}; no guilt/streak-broken language; dosha/prana/
kosha are orienting metaphor only (never a medical claim); never claim local-only. Tone: warm ·
brief · unhurried · occasionally affirming. Session digest keeps a positive:corrective ratio ≥ 2:1.

---

## 6. Ancient ↔ Modern ↔ Signal

> **Provenance disclaimer.** The left column is contemplative *orientation only*. Every measurable
> signal stands on the modern-science column alone; no dashboard string asserts a contemplative
> concept *is* a physiological mechanism.

| Ancient (orientation) | Modern science (the ground) | Measurable signal | Drives |
|---|---|---|---|
| Rajas — the grind | BRAC trough; vigilance decrement; Ericsson | Longest deep run × grind-factor | Signal 1 · Rhythm · Step-away |
| Tamas — numb loop | Dopamine downregulation (Lembke) | `dopamine=high` AND NOT (focus>55/learning) | Signal 5 · Attention-Quality |
| Sattva — focus AND rest | Flow channel (Csikszentmihalyi) | focus 65–90 stable, low switching | HMI center · 4-state classifier |
| Yukta-vihara | Microbreak meta-analysis; flow recovery | intense-block-then-gap | Signal 9 · Recovery |
| Dinacharya (loosely) | Circadian gating; social jetlag | demanding work vs personal night window | Signal 2 · Balance · wind-down |
| 20-20-20 (modern footing) | Digital eye-strain evidence | continuous screen presence | passive eye-rest timer |
| Asana — steady seat | Sedentary risk (Biswas); Dunstan | *(Tier B — sitting source)* | Embodiment |
| Prana / pranayama | Slow breathing → lower stress | long stretch, no shift | Breath-pause |
| Ushapan — hydration | Mild-dehydration cognition | *(Tier B — hydration input)* | Hydration |
| NEAT / movement | Levine NEAT; Ekelund offset | *(Tier B — movement input)* | Embodiment |
| Purusharthas | Maslach burnout; meaning research | weekly 4-quadrant wheel; kama ← communication | Balance · weekly digest |
| Nishkama karma | Anxious overwork → burnout | high effort + alerts + zero recovery | burnout early-warning |
| Periphery / re-centering | Calm Tech; Fogg; SDT; interruption cost | peripheral:interrupting ratio; residue cost | nudge engine · Signal 11 |

*Full source list (≈70 references) preserved in the research workflow output.*
