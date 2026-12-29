import argparse
import json
import sys
from pathlib import Path

ROUNDS = ["lint", "test", "structure", "gate", "ground", "eval", "dbt_ci", "dag_check"]
RESULTS = {"success": "passed", "failure": "failed", "cancelled": "cancelled", "skipped": "skipped"}
APPROVAL = "A merge needs an approving review from a code owner of each unit."


def read_log(text):
    lines = [line.rstrip() for line in text.splitlines() if line.strip()]
    problems = [line.strip()[2:] for line in lines if line.startswith("  - ")]
    rest = [line for line in lines if not line.startswith("  - ")]
    return (rest[-1] if rest else "see the job log"), problems


def cell(text):
    return text.replace("|", "\\|")


def render(plan, needs, logs):
    if plan is None:
        return "## CI report\n\nDetect did not finish, so no round ran. Open the detect job log.\n"
    lines = ["## CI report", "", f"{len(plan['files'])} changed files in {len(plan['units'])} units: {', '.join(plan['units']) or 'none'}."]
    d = plan["dbt"]
    if d and d["all"]:
        lines.append("dbt: a project-wide file changed or dbt did not parse, so every model counts as reached.")
    elif d:
        lines.append(f"dbt: changed {', '.join(d['changed']) or 'no model'}; reaches {', '.join(d['reached']) or 'no model'}; "
                     f"exposures {', '.join(d['exposures']) or 'none'}.")
    lines += ["", "| Round | Ran because | Result | Summary |", "|---|---|---|---|"]
    problems = []
    outputs = needs.get("detect", {}).get("outputs", {})
    for r in ROUNDS:
        reasons, result = plan["rounds"][r], needs.get(r, {}).get("result", "skipped")
        summary, found = read_log(logs.get(r, ""))
        problems += [(r, p) for p in found]
        if not reasons:
            status, summary = "skipped", "not needed by this change"
        elif r == "dbt_ci" and result == "skipped" and outputs.get("warehouse") != "true":
            status, summary = "skipped", "no SNOWFLAKE_ACCOUNT secret, so no changed model was built on Snowflake"
        elif r == "dbt_ci" and result == "skipped":
            status, summary = "not run", "it needs a pull request on which lint and gate did not fail"
        elif result == "skipped":
            status, summary = "not run", "an earlier round failed"
        else:
            status = RESULTS.get(result, result)
        lines.append(f"| {r} | {', '.join(reasons) or '-'} | {status} | {cell(summary)} |")
        if r == "eval" and reasons and result != "skipped":
            if "eval-live" in logs:
                summary, found = read_log(logs["eval-live"])
                problems += [("eval live", p) for p in found]
                lines.append(f"| eval live | warehouse secret | {'failed' if result == 'failure' else 'passed'} | {cell(summary)} |")
            elif result == "success":
                lines.append("| eval live | warehouse secret | skipped | no SNOWFLAKE_ACCOUNT secret, so gold and silver were not compared on Snowflake |")
    image = needs.get("image", {}).get("result", "skipped")
    if not plan["rounds"]["dag_check"]:
        lines.append("| image | - | skipped | not needed by this change |")
    elif outputs.get("publish_image") != "true":
        lines.append("| image | PUBLISH_IMAGE variable | skipped | PUBLISH_IMAGE is not true or the branch is not of this repo, so no image was published |")
    elif image == "skipped":
        lines.append("| image | PUBLISH_IMAGE variable | not run | dag_check or another round it waits for did not pass |")
    elif image == "success":
        lines.append("| image | PUBLISH_IMAGE variable | passed | the image dag_check loaded is in the registry, tagged with the commit |")
    else:
        lines.append(f"| image | PUBLISH_IMAGE variable | {RESULTS.get(image, image)} | see the job log |")
    if problems:
        lines += ["", "### Problems", ""] + [f"- {r}: {p}" for r, p in problems]
    lines += ["", "### Approval", "", "| Unit | Code owners |", "|---|---|"]
    lines += [f"| {unit} | {' '.join(owners) or '-'} |" for unit, owners in plan["owners"].items()]
    lines += ["", APPROVAL]
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Render the CI rounds as one Markdown report.")
    ap.add_argument("--dir", default="ci", help="folder with plan.json and one <round>.log per round that ran")
    ap.add_argument("--needs", default="{}", help="the needs context of the report job, as JSON")
    args = ap.parse_args(argv)
    folder = Path(args.dir)
    plan = json.loads((folder / "plan.json").read_text(encoding="utf-8")) if (folder / "plan.json").exists() else None
    logs = {p.stem: p.read_text(encoding="utf-8") for p in folder.glob("*.log")}
    sys.stdout.write(render(plan, json.loads(args.needs), logs))
    return 0


if __name__ == "__main__":
    sys.exit(main())
