from celery import shared_task

from engine.models import Recommendation
from engine.realtime import push

from .models import Briefing
from .services import briefing_for


@shared_task
def generate_briefing(recommendation_id):
    rec = Recommendation.objects.select_related("session", "entity").get(id=recommendation_id)
    briefing, _ = Briefing.objects.get_or_create(
        recommendation=rec, defaults={"session": rec.session, "kind": Briefing.Kind.RECOMMENDATION}
    )
    text, status, model = briefing_for(rec)
    briefing.response, briefing.status, briefing.model = text, status, model
    briefing.save()
    push(rec.session_id, "briefing", {"recommendation": str(rec.id), "text": text, "status": status, "model": model})
    return status
