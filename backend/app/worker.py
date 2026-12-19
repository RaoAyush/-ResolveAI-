import os

from celery import Celery

app = Celery("resolveai", broker=os.environ["REDIS_URL"])
app.conf.update(
    task_serializer="json", accept_content=["json"], worker_prefetch_multiplier=1
)


@app.task(name="evaluate", time_limit=240)
def evaluate_task(run_id):
    from uuid import UUID

    from app.evaluation.runner import evaluate

    evaluate(UUID(run_id))
