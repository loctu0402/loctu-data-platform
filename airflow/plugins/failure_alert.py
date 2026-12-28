import logging
import os
from contextlib import contextmanager
from html import escape
from urllib.parse import quote

from airflow.configuration import conf
from airflow.exceptions import AirflowException
from airflow.listeners import hookimpl
from airflow.plugins_manager import AirflowPlugin
from airflow.providers.slack.hooks.slack import SlackHook
from airflow.providers.smtp.hooks.smtp import SmtpHook
from airflow.sdk import Connection
from sqlalchemy.orm import object_session

from alert_text import for_slack, is_last_try, recovered, recovery_reason, run_failed, stopped_by, task_failed

log = logging.getLogger(__name__)


@contextmanager
def logged(step):
    try:
        yield
    except Exception:
        log.exception("alert: %s failed", step)


def extra_of(conn_id):
    return Connection.from_json(os.environ[f"AIRFLOW_CONN_{conn_id.upper()}"], conn_id=conn_id).extra_dejson


def post(text):
    with logged("the Slack post"):
        channel = extra_of("platform_alerts")["channel"]
        hook = SlackHook(slack_conn_id="platform_alerts", timeout=5, retry_handlers=[])
        hook.call("chat.postMessage", json={"channel": channel, "text": for_slack(text)})


def email(text):
    with logged("the email"):
        recipient = extra_of("platform_alerts_email")["to"]
        with SmtpHook(smtp_conn_id="platform_alerts_email") as hook:
            hook.send_email_smtp(
                to=recipient,
                subject=text.splitlines()[0].replace("*", ""),
                html_content=escape(text).replace("\n", "<br>"),
            )


def run_url(dag_run):
    base_url = conf.get("api", "base_url", fallback="http://localhost:8080/").rstrip("/")
    return f"{base_url}/dags/{dag_run.dag_id}/runs/{quote(dag_run.run_id)}"


class FailureAlert:
    @hookimpl
    def on_task_instance_failed(self, previous_state, task_instance, error):
        with logged("the message of a failed task"):
            if not is_last_try(task_instance.try_number, task_instance.max_tries):
                return
            task = getattr(task_instance, "task", None)
            waits = {other.task_id: (other.upstream_task_ids, other.trigger_rule) for other in task.dag.tasks} if task else {}
            text = task_failed(
                task_instance.dag_id,
                task_instance.task_id,
                task_instance.try_number,
                AirflowException(error) if isinstance(error, str) else error,
                stopped_by(task_instance.task_id, waits),
                task_instance.log_url,
            )
            post(text)
            email(text)

    @hookimpl
    def on_dag_run_failed(self, dag_run, msg):
        with logged("the message of a failed run"):
            if msg != "task_failure":
                post(run_failed(dag_run.dag_id, msg or "somebody marked it as failed", run_url(dag_run)))

    @hookimpl
    def on_dag_run_success(self, dag_run, msg):
        with logged("the message of a recovered run"):
            previous = dag_run.get_previous_dagrun(dag_run, session=object_session(dag_run))
            why = recovery_reason(previous.state if previous else None, dag_run.clear_number > 0)
            if why:
                post(recovered(dag_run.dag_id, why, run_url(dag_run)))


class FailureAlertPlugin(AirflowPlugin):
    name = "failure_alert"
    listeners = [FailureAlert()] if os.environ.get("PLATFORM_ENV") == "prod" else []
