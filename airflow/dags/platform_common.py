import os

from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG, chain

from platform_tasks import steps_for, trigger_rules


def build(dag_id, schedule, **kwargs):
    steps = steps_for(dag_id, os.environ.get("PLATFORM_ENV"), os.environ.get("SHADOW"))
    with DAG(dag_id=dag_id, schedule=schedule, **kwargs) as dag:
        chain(*[
            BashOperator(
                task_id=step.task_id,
                bash_command=step.command,
                retries=step.retries,
                retry_exponential_backoff=2.0,
                pool=step.pool,
                trigger_rule=trigger_rule,
                do_xcom_push=False,
            )
            for step, trigger_rule in zip(steps, trigger_rules(steps))
        ])
    return dag
