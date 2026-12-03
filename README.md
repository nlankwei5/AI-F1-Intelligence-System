# AI F1 Intelligence System: a pit wall for decisions

Choose an F1 team and a real race. The race replays as it happened, the models
analyse it live and project every strategy option, and **you make the calls**:
box now or stay out, which compound, push or save. Your two cars follow your
strategy ("ghost cars"), while the rest of the field replays history. At the
flag, a debrief compares your race with what the real team did and scores every
prediction.

The engine underneath is domain-agnostic. F1 is the first *domain pack*; the
same observe → detect → predict → recommend → decide → outcome loop fits
logistics, energy, manufacturing or finance telemetry.

See **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)** for the design, the models
and the tradeoffs.

## Stack

| Layer | Tech |
|---|---|
| API + WebSockets | Django 5, Django REST Framework, Channels (daphne) |
| Streaming | Kafka (Redpanda in dev) via aiokafka |
| Async jobs | Celery + Redis (AI briefings) |
| Data | FastF1 (timing, telemetry, weather, race control) |
| Models | NumPy: live tyre-degradation regression, plan optimiser, Monte Carlo projections |
| AI narration | OpenAI (`OPENAI_MODEL`, default `gpt-4o-mini`), optional |
| Database | PostgreSQL |
| Frontend | React + TypeScript (Vite), Recharts |

## Run it in Docker

Prerequisite: Docker. Optionally `cp .env.example .env` and set `OPENAI_API_KEY`.

```bash
make up          # or: docker compose --profile app up -d --build
```

Open **http://localhost:8080**. `make logs` follows the backend logs and `make down` stops the stack.

The stack runs these containers:

| Container | Role |
|---|---|
| `frontend` | nginx serving the React build; proxies `/api` and `/ws` to `web` |
| `web` | Django API + WebSockets (daphne) on :8000 |
| `worker` | Celery (AI briefings) |
| `runner` / `processor` | stream races through Kafka and run the decision loop |
| `migrate` | applies migrations once, before the others start |
| `postgres`, `redis`, `redpanda` | infrastructure |

Race data is cached in `./fastf1_cache`, which is mounted into the containers, so a race only downloads once.

### Race data needs an F1 TV account

Formula 1's live-timing archive, which FastF1 downloads races from, now refuses
requests without a signed-in F1 TV subscription (HTTP 401). Races already in
`fastf1_cache/` (marked **✓ downloaded** on the setup screen) replay without one.
To download others, put your account in `.env`:

```bash
F1_USERNAME=you@example.com
F1_PASSWORD=...
```

then run `make up` again. FastF1 signs in and keeps the token in a Docker volume.
Without an account, picking an undownloaded race fails with a message saying so.

## Run it locally (for development)

Prerequisites: Docker, Python 3.12+, Node 20+.

```bash
cp .env.example .env              # then edit; OPENAI_API_KEY is optional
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

`make pipeline` runs the runner and processor in one process.
`make pipeline ARGS=--memory` does the same without Kafka.

The first replay of a race downloads its data from FastF1 (about a minute). After that it's cached in `fastf1_cache/`.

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

The tests use a deterministic synthetic race, so they need no network or FastF1
data. They cover the strategy models, the ghost cars, detection and advice, and
the full runner → bus → processor → API loop, including state rebuild after a restart.

## Project layout

```
core/            settings, ASGI (HTTP + WS), Celery
engine/          domain-agnostic decision engine: models, runner, processor, bus, API
domains/f1/      F1 pack: FastF1 adapter, race state + ghost cars, strategy models, advisor
analytics/       AI briefings and strategist chat
ingestion/       car telemetry store and API
frontend/        React pit wall
docs/            architecture and tradeoffs
```
