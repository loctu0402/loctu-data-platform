import argparse
import re
import sys

from kb import KB, ROOT, area_names, load_area, read_atom

OUT = ROOT / "plugin" / "kitchen-analytics" / "references" / "glossary.md"
STALE = "plugin/kitchen-analytics/references/glossary.md is not what the KB generates; run make glossary and commit the file"


def entry(metric):
    lines = [
        f"## {metric.meta['label']}",
        f"Name in the semantic view: `{metric.meta['model']}.{metric.name}`",
        f"Synonyms: {', '.join(metric.meta['synonyms'])}",
        f"Definition: {metric.section('Definition')}",
        f"Formula: {metric.section('Formula').partition('```')[0].strip()}",
    ]
    for target in re.findall(r"\]\((.+?)\)", metric.section("Gotchas")):
        gotcha = read_atom(metric.path.parent / target)
        lines.append(re.sub(r"^#", "###", gotcha.body.strip(), flags=re.M))
    return "\n\n".join(lines)


def render(kb_root):
    metrics = [metric for name in area_names(kb_root) for metric in load_area(name, kb_root).metrics.values()]
    entries = [entry(metric) for metric in metrics if metric.meta.get("serve") == "semantic"]
    rules = re.findall(r"^\d+\. .+", (kb_root / "rules.md").read_text(encoding="utf-8"), re.M)
    return "\n\n".join([
        "# Glossary",
        "Generated from the knowledge base by `make glossary`. Do not edit it by hand.",
        *entries,
        "## Answering and refusal rules",
        "\n".join(rules),
    ]) + "\n"


def problems(kb_root):
    return [] if OUT.exists() and OUT.read_text(encoding="utf-8") == render(kb_root) else [STALE]


def main(argv=None):
    ap = argparse.ArgumentParser(description="Writes the glossary of the analyst plugin from the metric atoms with serve: semantic.")
    ap.add_argument("--check", action="store_true", help="write nothing and return 1 when the committed file differs")
    args = ap.parse_args(argv)
    if args.check:
        found = problems(KB)
        for problem in found:
            print(problem)
        return 1 if found else 0
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(render(KB), encoding="utf-8", newline="\n")
    print("glossary: wrote plugin/kitchen-analytics/references/glossary.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
