"""Session lifecycle and decision taking: the write side of the API."""

from django.db import transaction

from .models import Decision, Entity, Recommendation, Session
from .packs import get_pack
from .realtime import push
from .serializers import DecisionSerializer, RecommendationSerializer


def status_payload(session):
    return {
        "status": session.status, "current_step": session.current_step, "total_steps": session.total_steps,
        "speed": session.speed, "pause_on_decision": session.pause_on_decision, "error": session.error,
    }


def create_session(domain, config, speed=10.0, pause_on_decision=True):
    pack = get_pack(domain)
    config = pack.validate_config(config)
    return Session.objects.create(
        domain=domain, config=config, title=pack.title_for(config), speed=speed, pause_on_decision=pause_on_decision,
    )


def control(session, action, speed=None, enabled=None):
    S = Session.Status
    if session.status in (S.FINISHED, S.FAILED):
        raise ValueError(f"Session is {session.status}")
    if action == "pause" and session.status in (S.RUNNING, S.AWAITING_DECISION):
        session.status = S.PAUSED
    elif action == "resume" and session.status == S.PAUSED:
        pending = Recommendation.objects.filter(session=session, status=Recommendation.Status.PENDING).exists()
        session.status = S.AWAITING_DECISION if pending and session.pause_on_decision else S.RUNNING
    elif action == "speed":
        if not speed:
            raise ValueError("speed is required")
        session.speed = speed
    elif action == "pause_on_decision":
        session.pause_on_decision = bool(enabled)
        if not session.pause_on_decision and session.status == S.AWAITING_DECISION:
            session.status = S.RUNNING
    elif action == "stop":
        session.status = S.FAILED
        session.error = "Stopped by user"
    session.save()
    push(session.id, "status", status_payload(session))
    return session


def _maybe_resume(session):
    if session.status == Session.Status.AWAITING_DECISION and not Recommendation.objects.filter(
        session=session, status=Recommendation.Status.PENDING
    ).exists():
        session.status = Session.Status.RUNNING
        session.save(update_fields=["status"])


@transaction.atomic
def decide(session, recommendation_id, option_key):
    rec = Recommendation.objects.select_for_update().get(id=recommendation_id, session=session)
    if rec.status != Recommendation.Status.PENDING:
        raise ValueError(f"Recommendation is {rec.status}")
    option = rec.option(option_key)
    if option is None:
        raise ValueError(f"Unknown option '{option_key}'")
    session.refresh_from_db()
    decision = Decision.objects.create(
        session=session, entity=rec.entity, recommendation=rec, step=session.current_step,
        option_key=option_key, action=option["action"], source=Decision.Source.RECOMMENDATION,
        followed_recommendation=option_key == rec.recommended_key, predicted=option.get("projection", {}),
    )
    rec.status = Recommendation.Status.DECIDED
    rec.save(update_fields=["status"])
    _maybe_resume(session)
    transaction.on_commit(lambda: _announce(session, decision, rec))
    return decision


@transaction.atomic
def act(session, entity_key, action):
    """A decision the user takes without being prompted (e.g. 'box now')."""
    session = Session.objects.select_for_update().get(id=session.id)
    if session.status in (Session.Status.FINISHED, Session.Status.FAILED, Session.Status.QUEUED):
        raise ValueError(f"Session is {session.status}")
    entity = Entity.objects.get(session=session, key=entity_key)
    if not entity.controlled:
        raise ValueError(f"{entity_key} is not one of your entities")
    action = get_pack(session.domain).validate_action(session, entity, action)
    decision = Decision.objects.create(
        session=session, entity=entity, step=session.current_step, option_key=action.get("type", ""),
        action=action, source=Decision.Source.MANUAL,
    )
    # A manual call answers any open question for this entity.
    rec = Recommendation.objects.filter(session=session, entity=entity, status=Recommendation.Status.PENDING).first()
    if rec:
        rec.status = Recommendation.Status.DECIDED
        rec.save(update_fields=["status"])
        decision.recommendation = rec
        decision.save(update_fields=["recommendation"])
    _maybe_resume(session)
    transaction.on_commit(lambda: _announce(session, decision, rec))
    return decision


def _announce(session, decision, rec):
    push(session.id, "decision", DecisionSerializer(decision).data)
    if rec:
        push(session.id, "recommendation", RecommendationSerializer(rec).data)
    session.refresh_from_db()
    push(session.id, "status", status_payload(session))
