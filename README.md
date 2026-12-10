# AI F1 Intelligence System: a pit wall for decisions

**Choose an F1 team and a real race. The race replays as it happened, the models
analyse it live and project every strategy option, and you make the calls.**

![The pit wall mid-race: timing tower, your two cars, lap times vs. the real race, track map and live telemetry](docs/images/pit-wall.jpg)

## Why this exists

On a Formula 1 pit wall, a handful of people watch a flood of live data
(timing, tyres, weather, rivals) and must make a call in seconds: *box now or
stay out?* The data and the models advise, but **a human decides**, and the
result is known within laps.

That pattern is not unique to racing. A logistics controller rerouting trucks,
an energy operator curtailing turbines and a plant manager scheduling
maintenance all follow the same loop:

```
 OBSERVE ──► DETECT ──► PREDICT ──► RECOMMEND ──► DECIDE ──► OUTCOME
 (stream)    (events)   (models)    (options +     (human)    (what happened vs.
                                     confidence)              what was predicted)
```

This project builds that loop as a **domain-agnostic decision engine**, and F1
is the first *domain pack* plugged into it. The F1 pack gives the engine real,
rich, publicly available data and an outcome you can check: the real race
result.

## What you can do

1. **Pick a race and a team.** Any season FastF1 covers, any team on the grid.
2. **Run the race.** It replays lap by lap at a speed you choose (up to 500×).
   The other 18 cars do exactly what they did in reality.
3. **Make the calls.** When something happens (a safety car, a rival pits, the
   pit window opens, tyres wear out), the race pauses and you get 2 to 4 options,
   each with a projected finishing position, a range and a confidence. Pick one,
   or make your own call: pit for any compound on any lap, push or save tyres.
4. **See your race diverge.** From your first call, your two cars run *your*
   strategy (ghost cars), and every chart shows your race against the real one.
5. **Get the debrief.** At the flag, your result is compared with what the real
   team did, and every prediction is scored against what actually happened.

<table>
<tr>
<td width="50%"><img src="docs/images/setup.jpg" alt="Setup: pick a season, race and team"><br><sub><b>Setup.</b> Pick a race and a team; ✓ marks races already downloaded.</sub></td>
<td width="50%"><img src="docs/images/decision.jpg" alt="A decision: three options with projected finishing positions"><br><sub><b>A call.</b> Each option shows its projected finish, the spread of 400 simulated races, and why.</sub></td>
</tr>
<tr>
<td colspan="2"><img src="docs/images/debrief.jpg" alt="Debrief: your result against the real team's"><br><sub><b>Debrief.</b> Following the recommendations in the 2024 Miami GP: Norris P1 (same as the real result), Piastri P2 instead of the real team's P13.</sub></td>
</tr>
</table>

## How it works

### Ghost cars

A replay is history: if you pit on lap 18 instead of lap 25, the real data no
longer describes your race. Simulating all 20 cars would take months and be
hard to make believable, so the platform uses **ghost cars**. The rest of the
field replays exactly. Your two cars mirror reality until your first call, then
switch to simulation.

A simulated lap starts from the real lap (so it inherits real fuel burn, track
evolution and rain) and adds only what your choices change: tyre compound and
age, pit-stop loss (cheaper under a safety car), push or save pace, and traffic
(a car can't pass without enough pace). With no calls made, the ghosts finish
exactly where the real cars did.

### The models

| Model | What it does |
|---|---|
| Tyre degradation | Learns each compound's wear live from this race, starting from sensible priors |
| Pit loss | Learns the time a stop costs at this circuit from the stops it sees |
| Plan optimiser | Finds the best 0, 1 or 2-stop plan from here, under the two-compound rule |
| Race projection | Simulates the rest of the race 400 times per option (tyre wear, pace, safety cars, traffic) to give a finishing-position distribution |
| Detectors | Decide when a call is needed: safety car, rain, rival stops, pit window, tyre wear |

Projections only use what is known at the current lap; they never peek ahead
in the replay.

### Where the AI fits

The AI never produces numbers. Every figure comes from the models. A language
model turns them into a short briefing for each call and answers "ask the
strategist" questions about the live race. **The app isn't tied to one AI
vendor**: OpenAI, Anthropic, a local model through Ollama, or any
OpenAI-compatible service (Groq, OpenRouter, Google Gemini and others) is a
configuration change. With no provider set, the app uses templated text and
works the same.

### Architecture

```
FastF1 race data
      │  domain pack adapter: one message per lap + car telemetry
      ▼
Runner ──── Kafka (Redpanda): f1.step, f1.telemetry ────► Processor
(paces the replay: speed,                                 (applies decisions, runs models,
 pause, back-pressure)                                     detects, recommends, persists)
                                                                │
                                Postgres ◄──────────────────────┤
                                    ▲                           │ WebSocket push
                                    │                           ▼
Celery worker (AI briefings) ──► Django API + Channels ◄──► React pit wall
```

- **engine/** knows nothing about F1: sessions, events, recommendations,
  decisions, outcomes, the runner, the processor and the API. A new domain
  implements one interface (`DomainPack`).
- **Ordered and recoverable:** the runner never sends lap N before the
  processor has finished lap N−1, and a restarted processor rebuilds its state
  from the saved log, so nothing is lost if a process dies.

Full design, tradeoffs and limitations: **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)**.
The Word version, [docs/Pit_Wall_Architecture_and_Decisions.docx](docs/Pit_Wall_Architecture_and_Decisions.docx),
also explains why each technology was chosen and the software-engineering
topics the project covers.

## Stack

| Layer | Tech |
|---|---|
| API + WebSockets | Django 5, Django REST Framework, Channels (daphne) |
| Streaming | Kafka (Redpanda) via aiokafka |
| Async jobs | Celery + Redis (AI briefings) |
| Data | FastF1 (timing, telemetry, weather, race control) |
| Models | NumPy: live tyre-degradation regression, plan optimiser, Monte Carlo projections |
| AI narration | Any LLM provider (OpenAI, Anthropic, Ollama, OpenAI-compatible), optional |
| Database | PostgreSQL |
| Frontend | React + TypeScript (Vite), Recharts, served by nginx |
| Deployment | Docker Compose |

## Run it in Docker

Prerequisite: Docker. Optionally `cp .env.example .env` and fill in the keys
described below.

```bash
make up          # or: docker compose --profile app up -d --build
```

Open **http://localhost:8080**. `make logs` follows the backend logs and
`make down` stops everything.

| Container | Role |
|---|---|
| `frontend` | nginx serving the React build; proxies `/api` and `/ws` to `web` |
| `web` | Django API + WebSockets (daphne) on :8000 |
| `worker` | Celery (AI briefings) |
| `runner` / `processor` | stream races through Kafka and run the decision loop |
| `migrate` | applies migrations once, before the others start |
| `postgres`, `redis`, `redpanda` | infrastructure |

Race data is cached in `./fastf1_cache`, which is mounted into the containers,
so a race only downloads once.

### Race data needs an F1 TV account

Formula 1's live-timing archive, which FastF1 downloads races from, now refuses
requests without a signed-in F1 TV subscription (HTTP 401). Races already in
`fastf1_cache/` (marked **✓ downloaded** on the setup screen) replay without
one. To download others, put your account in `.env`:

```bash
F1_USERNAME=you@example.com
F1_PASSWORD=...
```

then run `make up` again. FastF1 signs in and keeps the token in a Docker
volume. Without an account, picking an undownloaded race fails with a message
saying so.

### AI briefings: choose any provider

Set the provider in `.env`. Without one (or if a call fails), briefings and
answers fall back to templated text.

| Provider | `.env` |
|---|---|
| None (default) | `LLM_PROVIDER=none` |
| OpenAI | `LLM_PROVIDER=openai`, `LLM_API_KEY=sk-...` (model defaults to `gpt-4o-mini`) |
| Anthropic | `LLM_PROVIDER=anthropic`, `LLM_API_KEY=sk-ant-...` (model defaults to `claude-haiku-5-5`) |
| Ollama (local, free) | `LLM_PROVIDER=ollama`, `LLM_MODEL=llama3.2`; in Docker also `LLM_BASE_URL=http://host.docker.internal:11434/v1` |
| Any OpenAI-compatible API | `LLM_PROVIDER=openai-compatible`, `LLM_BASE_URL=...`, `LLM_MODEL=...`, `LLM_API_KEY=...` |

Base URLs for the OpenAI-compatible option include Groq
(`https://api.groq.com/openai/v1`), OpenRouter (`https://openrouter.ai/api/v1`)
and Google Gemini (`https://generativelanguage.googleapis.com/v1beta/openai/`).
`LLM_MODEL` overrides any provider's default model. The older
`OPENAI_API_KEY` / `OPENAI_MODEL` settings still work.

A provider with a different API is one small class in
[analytics/llm.py](analytics/llm.py): subclass `Provider`, implement
`complete()`, and call `register()`.

## Run it locally (for development)

Prerequisites: Docker, Python 3.12+, Node 20+.

```bash
cp .env.example .env
python -m venv venv && venv/bin/pip install -r requirements.txt
(cd frontend && npm install)

make infra                        # Postgres :5433, Redis :6379, Redpanda :9092
make migrate
```

Then run each of these in its own terminal:

```bash
make web          # API + WebSockets on :8000
make worker       # Celery (AI briefings)
make runner       # streams races onto Kafka
make processor    # consumes Kafka, runs the decision loop
make frontend     # http://localhost:5173
```

`make pipeline` runs the runner and processor in one process;
`make pipeline ARGS=--memory` does it without Kafka.

## API

| Endpoint | Purpose |
|---|---|
| `GET /api/v1/f1/seasons/`, `races/?year=`, `teams/?year=&round=` | Setup catalog |
| `POST /api/v1/sessions/` `{domain, config: {year, round, team}, speed, pause_on_decision}` | Start a session |
| `GET /api/v1/sessions/{id}/` | State, snapshot, entities |
| `POST /api/v1/sessions/{id}/control/` `{action: pause\|resume\|speed\|stop\|pause_on_decision}` | Replay control |
| `POST /api/v1/sessions/{id}/decide/` `{recommendation, option_key}` or `{entity, action}` | Make a call |
| `GET /api/v1/sessions/{id}/events/ · recommendations/ · decisions/ · debrief/` | History |
| `GET /api/v1/f1/sessions/{id}/laps/` | Your laps vs. the real ones |
| `GET\|POST /api/v1/sessions/{id}/ask/` | Ask the strategist |
| `GET /api/v1/TelemetryData/?session_id=&driver_name=&lap=` | Car telemetry |
| `WS /ws/sessions/{id}/` | Live feed: `status`, `snapshot`, `lap`, `event`, `recommendation`, `decision`, `briefing`, `telemetry`, `debrief` |

## Tests

```bash
make test
```

The tests use a deterministic synthetic race, so they need no network or race
data. They cover the strategy models, the ghost cars, detection and advice, and
the full runner → bus → processor → API loop, including state rebuild after a
restart.

## Known limitations

- Other cars don't react to your strategy (no rival covers your undercut).
- The track map shows the real cars' positions; your strategy changes timing, not the racing line.
- Penalties aren't modelled.
- Prediction ranges are scored in every debrief, but one race isn't enough to tune them.
- The Docker setup is for development: debug mode is on and admin pages are unstyled.

## Roadmap

1. **Calibration:** aggregate debrief scores across sessions and tune the models.
2. **Reactive rivals:** cars near yours respond to your undercuts.
3. **A second domain pack** (for example a delivery fleet) to prove the engine beyond F1.
4. **Production hardening:** authentication, multi-user sessions, production settings.

## Project layout

```
core/            settings, ASGI (HTTP + WebSockets), Celery
engine/          domain-agnostic decision engine: models, runner, processor, bus, API
domains/f1/      F1 pack: FastF1 adapter, race state + ghost cars, strategy models, advisor
analytics/       AI briefings and strategist chat
ingestion/       car telemetry store and API
frontend/        React pit wall (+ Dockerfile, nginx config)
docs/            architecture, Word document, screenshots
```
