# Architecture

## What the system is

A decision-support platform modelled on an F1 pit wall. A stream of real-world
data is turned into events, predictions and options. **A human makes the call**,
and the system tracks what happened afterwards.

```
 OBSERVE ──► DETECT ──► PREDICT ──► RECOMMEND ──► DECIDE ──► OUTCOME
 (stream)    (events)   (models)    (options +     (you)      (what happened vs.
                                     confidence)              what was predicted)
```

The loop is domain-agnostic. F1 is the first **domain pack**. A logistics pack
(trucks, reroute/refuel), an energy pack (turbines, curtail/maintain) or a
manufacturing pack would plug into the same engine.

In the F1 pack you pick a season, a race and a team. The race replays as it
happened, and your two cars run on your calls.

## Components

```
┌────────────────────────── DOMAIN PACK: F1 (domains/f1) ───────────────────────────┐
│ adapter.py      FastF1 race ──► timed messages (lap timing for the whole field,   │
│                 race control, weather; telemetry for your two cars)               │
│ state.py        race state + ghost cars                                           │
│ strategy/       tyre model · pit-loss model · plan optimiser · Monte Carlo        │
│ detectors.py    SC/VSC, rain, rival stops, pit window, tyre wear ──► triggers     │
│ advisor.py      trigger ──► 2-4 options with projected finishing positions        │
│ pack.py         wires the above into the engine's DomainPack interface            │
└───────────────┬───────────────────────────────────────────────────────────────────┘
                │ messages
                ▼
   ┌─ engine/runner.py ─┐  Kafka (Redpanda)   ┌─ engine/processor.py ───────────────┐
   │ paces the stream   │  f1.step            │ applies decisions, runs the pack,   │
   │ speed / pause /    │ ──────────────────► │ persists, expires stale options,    │
   │ back-pressure      │  f1.telemetry       │ pauses for decisions, pushes live   │
   └────────────────────┘  key = session id   └──────────┬──────────────────────────┘
                                                         │
        ┌──────────────── Postgres ──────────────────────┴───────┐
        │ engine: Session, Entity, StepRecord (raw log), Event,  │
        │         Recommendation, Decision, Outcome              │
        │ f1:     LapRecord, GhostLap   ingestion: TelemetryData │
        │ analytics: Briefing                                    │
        └──────────────┬─────────────────────────────────────────┘
                       │
   ┌── Django + DRF + Channels (core/, engine/views.py) ──┐   ┌── Celery ─────────────────┐
   │ REST: sessions, control, decide, debrief, catalog    │   │ analytics.generate_       │
   │ WS:   /ws/sessions/<id>/  (Redis channel layer)      │   │ briefing: one LLM call    │
   └───────────────────────────┬──────────────────────────┘   │ per recommendation        │
                               │                              └───────────────────────────┘
                               ▼
                 React pit wall (frontend/): setup · pit wall · debrief
```

### The engine (`engine/`), domain-agnostic

| Piece | Responsibility |
|---|---|
| `packs.py` | The contract a domain implements: `stream`, `new_state`, `process_step`, `validate_action`, `apply_decision`, `persist_step`, `handle_aux`, `finalize` |
| `runner.py` | Picks up queued sessions and plays the adapter onto the bus at `delay / speed`. It holds while a session is paused or waiting on a decision. **Back-pressure**: step N is never sent until the processor has finished step N-1. After a restart it resumes active sessions. |
| `bus.py` | `KafkaBus` (aiokafka). `MemoryBus` for tests and `run_pipeline --memory`. |
| `processor.py` | A single ordered worker per process. For each step it applies pending decisions, calls the pack, persists the results and pushes them over WebSockets. **Rebuild**: in-memory state is a pure function of the step log plus the decisions, so a restarted processor replays `StepRecord`s to recover. |
| `services.py` / `views.py` | Session lifecycle, controls, decisions (from a recommendation or a manual call), debrief |

### The F1 pack, and the key design decision: ghost cars

A replay is history, so if you pit on lap 18 instead of lap 25, the real data no
longer describes your race. The options considered:

| Option | Verdict |
|---|---|
| Score decisions but leave the race unchanged | Decisions would be meaningless |
| Full 20-car simulator | Months of work, and hard to make credible |
| **Ghost cars (chosen)** | The other 18 cars replay exactly. Your two cars **mirror** reality until you make a call, then they are **simulated** |

Simulated lap time:

```
lap = field_ref(lap)                 the real lap's pace on a 'zero-effect' tyre:
                                     fuel burn, track evolution, rain, all from reality
    + driver_offset                  that driver's pace vs. the field (learned)
    + tyre.effect(compound, age)     learned live
    + pace mode                      push −0.25s & 1.35× wear · save +0.35s & 0.65× wear
    + pit loss on the in-lap         green / ×0.55 under SC / ×0.65 under VSC; +3s double-stack
then  traffic                        can't pass the car ahead without ≥0.8s/lap of pace
      SC bunching                    full SC only (a VSC freezes gaps)
      neutralised laps               the real car's own SC/VSC lap if it's normal,
                                     else the field median (don't inherit damage)
```

Because every term is anchored to a real lap, the ghost inherits everything that
actually happened in the race. Only your choices differ.

### Models

| Model | Method |
|---|---|
| Tyre degradation | Pooled **within-stint** regression of (lap time − field median) on tyre age, so driver and car pace cancel out. Shrunk towards compound priors (60 laps of weight) |
| Compound offsets | Within-driver differences between compounds, shrunk to priors |
| Tyre cliff | `0.02·(age − life)²` past a life that scales with observed wear, bounded to 0.6–1.5× the prior |
| Pit loss | Circuit prior, refined by observed green-flag stops (in-lap + out-lap − expected) |
| Plan optimiser | Searches every 0/1/2-stop plan (lap × compound) with prefix sums, under the two-dry-compound rule |
| Projection | Monte Carlo: 400 races per option, **common random numbers** across options. Draws tyre-wear multipliers, per-car pace, lap noise and safety cars (circuit rate). Cars owed a stop take a cheap SC stop, the field bunches, traffic blocks small pace edges. Output: finishing-position distribution, P10–P90, P(gain), P(lose) |
| Confidence | Share of simulations where the recommended option finishes at least as well as every alternative |
| Recommendation | Lowest expected position + 0.02 × expected race-time delta (time breaks near-ties) |

The projection only uses information available at the current lap; it never reads ahead in the replay.

### Where the LLM fits

The LLM never produces numbers. Projections, gaps and tyre figures come from the
models and are passed in as structured context. The LLM is behind a small
provider interface (`analytics/llm.py`): OpenAI, Anthropic, Ollama or any
OpenAI-compatible service is chosen with `LLM_PROVIDER`, and new providers are a
subclass plus `register()`. The LLM writes a three-sentence
briefing per recommendation (Celery) and answers "ask the strategist" questions
grounded in the live state. Without an API key, or if a call fails, both fall
back to templated text, so the platform works with no LLM at all.

## Tradeoffs

| Decision | Choice | Cost |
|---|---|---|
| Granularity | Lap-level timing for the whole field is the main stream; car telemetry is secondary | Within-lap events (e.g. an SC called mid-lap) are seen at the lap boundary |
| Batching | One step message per lap for the whole field | Back-markers' lap N arrives with the leader's (≈1 lap of look-ahead for lapped cars) |
| Transport | Kafka via Redpanda (one container) | More infrastructure than Redis Streams; buys the multi-industry throughput story. `--memory` mode needs no broker |
| Replay process | Dedicated runner, not Celery | One more process to run; a replay is a long, pausable stream, not a job |
| State | In memory, rebuilt from the step log | A rebuild replays the whole session (cheap: ~0.6s for a full race) |
| Realtime | Channels WebSockets over Redis | SSE would be simpler but one-way |
| Storage | Generic engine tables + typed per-domain tables | Two places to look; keeps the core reusable and the high-volume data queryable |
| Generality | Pack interface extracted now, with a single implementation | Validate it with a second domain before adding more abstraction |
| AI vendor | Provider interface; the app never imports a vendor SDK outside `analytics/llm.py` | Features unique to one vendor (tools, structured output) aren't used |

## Known limitations

- The other cars don't react to your strategy (no rival covering your undercut).
- The track map shows the real cars' positions; your strategy changes timing, not the racing line.
- Penalties aren't modelled: the "real" result is the official classification, while ghost positions come from timing.
- The projection's own calibration is scored per session in the debrief. One race isn't enough to tune it, and ranges were too narrow in early runs. Track this across sessions.
- Rain is modelled crudely (dry tyres +6s/lap on a wet track and inters +3.5s/lap on a dry one; the current weather is assumed to persist).

## Roadmap

1. **Calibration**: aggregate the debrief scores across sessions and tune the noise terms against them.
2. **Reactive rivals**: let cars near yours respond to undercuts with the same optimiser.
3. **Second domain pack**: e.g. a synthetic delivery fleet, to prove the engine is industry-agnostic.
4. **Auth and multi-user sessions**; a production ASGI server; TimescaleDB if telemetry volume grows.
