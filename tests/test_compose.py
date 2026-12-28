import re

import yaml

from conftest import ROOT

COMPOSE = ROOT / "ops" / "compose" / "docker-compose.yml"
EXAMPLE = ROOT / "ops" / "compose" / ".env.example"


def services():
    return yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]


def test_only_the_airflow_ui_has_a_port_and_only_on_the_machine_itself():
    ports = {name: service["ports"] for name, service in services().items() if "ports" in service}
    assert list(ports) == ["airflow-apiserver"]
    assert [port.split(":", 1)[0] for port in ports["airflow-apiserver"]] == ["127.0.0.1"]


def test_the_example_names_every_variable_and_holds_no_value():
    lines = [line for line in EXAMPLE.read_text(encoding="utf-8").splitlines() if line]
    assert [line for line in lines if not re.fullmatch(r"[A-Z_]+=", line)] == []
    names = {line[:-1] for line in lines}
    assert set(re.findall(r"(?<!\$)\$\{(\w+)", COMPOSE.read_text(encoding="utf-8"))) <= names
    assert {"AIRFLOW_CONN_PLATFORM_ALERTS", "AIRFLOW_CONN_PLATFORM_ALERTS_EMAIL"} <= names


def test_the_files_a_task_writes_outlive_the_container():
    scheduler = services()["airflow-scheduler"]
    mounts = {volume.split("}:")[1] for volume in scheduler["volumes"] if volume.startswith("${")}
    roots = {scheduler["environment"][name] for name in ("PLATFORM_LANDING_ROOT", "PLATFORM_LEDGER_ROOT")}
    assert roots | {"/opt/platform/migration/results/daily"} <= mounts
