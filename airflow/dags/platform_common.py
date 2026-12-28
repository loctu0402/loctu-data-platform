import os

from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG

from platform_tasks import dependencies, enabled, steps_for


def build(dag_id, schedule, **kwargs):
    environment = os.environ.get("PLATFORM_ENV")
    if not enabled(dag_id, environment):
        return None
    steps = steps_for(dag_id, environment, os.environ.get("SHADOW"))
    waits = dependencies(steps)
    tasks = {}
    with DAG(dag_id=dag_id, schedule=schedule, **kwargs) as dag:
        for step in steps:
            upstream, trigger_rule = waits[step.task_id]
            tasks[step.task_id] = BashOperator(
                task_id=step.task_id,
                bash_command=step.command,
                retries=step.retries,
                retry_exponential_backoff=2.0,
                pool=step.pool,
                trigger_rule=trigger_rule,
                do_xcom_push=False,
            )
            tasks[step.task_id].set_upstream([tasks[task_id] for task_id in upstream])
    return dag
