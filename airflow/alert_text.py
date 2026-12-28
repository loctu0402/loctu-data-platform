from html import escape

GUIDE = "https://github.com/loctu0402/loctu-data-platform/blob/main/docs/alerts.md"
REASONS = {"timed_out": "the run passed its timeout", "all_tasks_deadlocked": "no task could be scheduled"}


def task_failed(dag_id, task_id, try_number, error, not_run, log_url):
    lines = [f"*{dag_id}.{task_id}* failed (try {try_number})"]
    if error is None:
        lines.append("no error passed")
    else:
        first_line = f"{type(error).__name__}: {error}".splitlines()[0]
        lines.append(f"`{first_line[:200]}`")
    if not_run:
        lines.append(f"Not run: {', '.join(not_run)}")
    lines.append(f"Log: {log_url} What to do: {GUIDE}#task-failed")
    return "\n".join(lines)


def run_failed(dag_id, reason, run_url):
    return f"*{dag_id}* failed: {REASONS.get(reason, reason)}\nRun: {run_url} What to do: {GUIDE}#run-failed"


def recovered(dag_id, why, run_url):
    return f"*{dag_id}* recovered: {why}\nRun: {run_url} What it means: {GUIDE}#recovered"


def recovery_reason(previous_state, was_rerun):
    if was_rerun:
        return "after a rerun"
    if previous_state == "failed":
        return "the run before it failed"
    return None


def is_last_try(try_number, retries):
    return try_number > retries


def stopped_by(failed, waits):
    stopped = {failed}
    for _ in waits:
        for task_id, (upstream, rule) in waits.items():
            if rule == "all_success" and stopped & set(upstream):
                stopped.add(task_id)
            if rule == "all_done_min_one_success" and stopped >= set(upstream):
                stopped.add(task_id)
    return [task_id for task_id in waits if task_id in stopped and task_id != failed]


def for_slack(text):
    return escape(text, quote=False)
