"""
LLM narration for the pit wall.

The LLM never produces the numbers: projections, gaps and tyre figures come from
the strategy models and are passed in as structured context. The model's job is
to explain them briefly and answer questions about the current state. Which LLM
does that is configuration (analytics/llm.py: OpenAI, Anthropic, Ollama or any
OpenAI-compatible service). With none configured, or if a call fails, everything
falls back to templated text, so the platform works without an LLM.
"""

import json
import logging

from engine.packs import get_pack

from .llm import get_provider

log = logging.getLogger(__name__)

RULES = (
    "Use only the numbers in the context. Never invent data, drivers or events. "
    "If the context does not answer the question, say so. Be concise and direct; "
    "the user makes the final call, so present trade-offs rather than orders."
)


def llm_available():
    return get_provider().available


def _slim_option(o):
    p = o.get("projection", {})
    return {
        "key": o["key"], "label": o["label"], "rationale": o.get("rationale"), "plan": o.get("plan"),
        "projected_position": {"median": p.get("median_position"), "p10": p.get("p10"), "p90": p.get("p90"),
                               "expected": p.get("expected_position")},
        "prob_gain": p.get("prob_gain"), "prob_lose": p.get("prob_lose"),
        "time_delta_vs_stay_out_s": p.get("expected_time_delta"), "rejoin": p.get("rejoin"),
    }


def recommendation_context(rec):
    snap = rec.session.snapshot or {}
    return {
        "lap": snap.get("lap"), "total_laps": snap.get("total_laps"), "track": snap.get("track"),
        "weather": snap.get("weather"), "car": (snap.get("cars") or {}).get(rec.entity.key),
        "trigger": rec.title, "recommended": rec.recommended_key, "confidence": rec.confidence,
        "options": [_slim_option(o) for o in rec.options],
        "pit_loss": (snap.get("models") or {}).get("pit_loss"),
    }


def fallback_briefing(rec):
    best = rec.option(rec.recommended_key) or {}
    return f"{rec.summary} {best.get('rationale', '')}".strip()


def briefing_for(rec):
    """Return (text, status, model)."""
    llm = get_provider()
    if not llm.available:
        return fallback_briefing(rec), "fallback", "template"
    role = get_pack(rec.session.domain).ai_role
    system = f"You are the {role}. {RULES}"
    user = (
        "Brief the user on this decision in at most 3 sentences: what the recommended option is, "
        "the main reason, and the biggest risk of the alternative.\n\nContext:\n"
        + json.dumps(recommendation_context(rec), default=str)
    )
    try:
        return llm.complete(system, user), "complete", llm.label
    except Exception as exc:
        log.warning("LLM briefing failed: %s", exc)
        return fallback_briefing(rec), "fallback", "template"


def session_context(session):
    from engine.models import Decision, Event, Recommendation

    snap = session.snapshot or {}
    return {
        "title": session.title, "status": session.status,
        "lap": snap.get("lap"), "total_laps": snap.get("total_laps"), "track": snap.get("track"),
        "weather": snap.get("weather"), "your_cars": snap.get("cars"),
        "top_of_field": (snap.get("tower") or [])[:12], "models": snap.get("models"),
        "pending_decisions": [
            {"entity": r.entity.key, "title": r.title, "recommended": r.recommended_key,
             "options": [_slim_option(o) for o in r.options]}
            for r in Recommendation.objects.filter(session=session, status="pending").select_related("entity")
        ],
        "recent_events": [
            {"step": e.step, "title": e.title} for e in Event.objects.filter(session=session).order_by("-step", "-id")[:12]
        ],
        "your_decisions": [
            {"step": d.step, "entity": d.entity.key, "action": d.action, "source": d.source}
            for d in Decision.objects.filter(session=session).exclude(source="timeout").select_related("entity")
        ],
    }


def answer(session, question):
    """Return (text, status, model) for a free-form question about the session."""
    ctx = session_context(session)
    llm = get_provider()
    if not llm.available:
        note = "Configure an AI provider (LLM_PROVIDER and its key, see the README) for conversational answers."
        return _state_summary(ctx, note), "fallback", "template"
    role = get_pack(session.domain).ai_role
    system = f"You are the {role}, answering the person who makes the calls. {RULES}"
    user = f"Question: {question}\n\nCurrent state:\n{json.dumps(ctx, default=str)}"
    try:
        return llm.complete(system, user, max_tokens=500), "complete", llm.label
    except Exception as exc:
        log.warning("LLM answer failed: %s", exc)
        note = f"The AI strategist is unavailable ({exc.__class__.__name__}); here is the current state."
        return _state_summary(ctx, note), "fallback", "template"


def _state_summary(ctx, note):
    parts = [f"Lap {ctx.get('lap')}/{ctx.get('total_laps')}, track {ctx.get('track')}."]
    for d, c in (ctx.get("your_cars") or {}).items():
        gap = c.get("gap_ahead")
        parts.append(f"{d}: P{c.get('position')} on {c.get('compound')} ({c.get('tyre_age')} laps)"
                     + (f", {gap:.1f}s behind {c.get('ahead')}." if gap is not None else "."))
    parts.append(note)
    return " ".join(parts)
