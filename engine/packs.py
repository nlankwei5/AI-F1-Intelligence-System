"""
The contract between the domain-agnostic engine and a domain pack.

A pack supplies four things:
  1. an adapter   - `stream()` turns a data source into timed messages
  2. a state      - `new_state()` / `process_step()` turn messages into features,
                    events and recommendations
  3. actions      - `validate_action()` / `apply_decision()` let a human change
                    the course of the session
  4. a debrief    - `finalize()` scores decisions against what happened

The engine owns everything else: transport, pacing, persistence, realtime push,
decision bookkeeping and the API. Adding an industry = writing a new pack.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterator


@dataclass
class Message:
    """One message from a pack's adapter.

    channel: "step" messages advance the session and are processed in order;
             any other channel (e.g. "telemetry") is auxiliary, high-volume data.
    delay:   domain-time seconds to wait before sending (divided by session speed).
    payload: must contain "type"; "step" messages must contain "step".
    """

    channel: str
    payload: dict
    delay: float = 0.0


@dataclass
class EntitySpec:
    key: str
    label: str = ""
    controlled: bool = False
    meta: dict = field(default_factory=dict)


@dataclass
class EventSpec:
    kind: str
    title: str
    severity: str = "info"
    entity: str | None = None
    detail: str = ""
    payload: dict = field(default_factory=dict)


@dataclass
class RecommendationSpec:
    entity: str
    kind: str
    title: str
    summary: str
    options: list[dict]
    recommended_key: str
    confidence: float
    expires_in: int = 2
    event_index: int | None = None  # index into StepResult.events that triggered it


@dataclass
class OutcomeSpec:
    actual: dict
    within_prediction: bool | None
    summary: str


@dataclass
class StepResult:
    snapshot: dict = field(default_factory=dict)
    events: list[EventSpec] = field(default_factory=list)
    recommendations: list[RecommendationSpec] = field(default_factory=list)
    entities: list[EntitySpec] = field(default_factory=list)
    meta: dict = field(default_factory=dict)
    title: str | None = None
    total_steps: int | None = None
    pushes: list[tuple[str, Any]] = field(default_factory=list)
    finished: bool = False


class DomainPack:
    name: str = ""
    channels: tuple[str, ...] = ("step",)
    # Who the AI narrator plays, e.g. "race strategist on a Formula 1 pit wall".
    ai_role: str = "decision analyst"

    # --- configuration -------------------------------------------------------
    def validate_config(self, config: dict) -> dict:
        """Return a normalised config or raise ValueError."""
        raise NotImplementedError

    def title_for(self, config: dict) -> str:
        return self.name

    # --- adapter ---------------------------------------------------------------
    def stream(self, session) -> Iterator[Message]:
        raise NotImplementedError

    # --- state machine ---------------------------------------------------------
    def new_state(self, session) -> Any:
        raise NotImplementedError

    def process_step(self, state, payload: dict, live: bool = True) -> StepResult:
        """live=False while rebuilding state after a restart: update state, skip expensive outputs."""
        raise NotImplementedError

    def persist_step(self, session, state, payload: dict) -> None:
        """Optional: write typed, queryable rows for a live step (not called on rebuild)."""

    def handle_aux(self, session, channel: str, payload: dict) -> list[tuple[str, Any]]:
        """Persist/transform auxiliary data; return realtime pushes."""
        return []

    # --- decisions -------------------------------------------------------------
    def validate_action(self, session, entity, action: dict) -> dict:
        """Return a normalised action or raise ValueError."""
        raise NotImplementedError

    def apply_decision(self, state, decision) -> list[EventSpec]:
        raise NotImplementedError

    # --- end of session --------------------------------------------------------
    def finalize(self, state, decisions) -> tuple[dict, dict[str, OutcomeSpec]]:
        """Return (debrief, {decision_id: OutcomeSpec})."""
        return {}, {}


_registry: dict[str, DomainPack] = {}


def register(pack: DomainPack) -> None:
    _registry[pack.name] = pack


def get_pack(name: str) -> DomainPack:
    try:
        return _registry[name]
    except KeyError:
        raise ValueError(f"Unknown domain '{name}'. Available: {sorted(_registry)}") from None


def all_packs() -> dict[str, DomainPack]:
    return dict(_registry)


def topic_for(domain: str, channel: str) -> str:
    return f"{domain}.{channel}"
