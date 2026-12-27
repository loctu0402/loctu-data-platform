import re

from kb import ROOT, git_files

SETUP = sorted((ROOT / "snowflake" / "setup").glob("*.sql"))


def test_setup_scripts_are_numbered_in_run_order():
    numbers = [path.name[:2] for path in SETUP]
    assert numbers == sorted(numbers) and numbers[:5] == ["01", "02", "03", "04", "05"]


def test_every_create_can_run_twice():
    for path in SETUP:
        for text in path.read_text(encoding="utf-8").split(";"):
            statement = " ".join(text.lower().split())
            if statement.startswith("create "):
                assert (" if not exists " in statement or statement.startswith("create or replace ")
                        or statement.startswith("create or alter ")), f"{path.name}: {statement[:60]}"


def test_no_tracked_file_holds_a_secret():
    for name in git_files("ls-files"):
        text = (ROOT / name).read_text(encoding="utf-8", errors="ignore")
        assert "BEGIN " + "PRIVATE KEY" not in text and "BEGIN " + "ENCRYPTED PRIVATE KEY" not in text, name
        assert not re.search(r"password\s*[=:]\s*['\"][^'\"{]", text, re.I), name


def test_no_script_uses_the_dropped_project_name():
    assert not any("sao" + "la" in path.read_text(encoding="utf-8").lower() for path in SETUP)
