import re
import sys

from build_semantic import VIEWS
from generated import file_problems, write_or_check
from kb import KB, LINK, ROOT, area_names, load_area, read_atom

NAME = "plugin/kitchen-analytics/references/glossary.md"
OUT = ROOT / NAME
READER = (
    "These are the rules of the knowledge base, word for word. For a reader of this plugin, the semantic views stand in place of the `gold` tables, "
    "the sections above in place of the metric atoms, and a rule about a table, an `'all'` row or a folder that none of them holds does not apply."
)


def gotchas(metric):
    for link in re.findall(r"\]\([^)]*\)", metric.section("Gotchas")):
        target = LINK.fullmatch(link)
        gotcha = read_atom(metric.path.parent / target[1]) if target else None
        if not gotcha:
            raise ValueError(f"{metric.name} links to {link[2:-1]} under Gotchas, which the glossary cannot follow")
        yield re.sub(r"^#", "###", gotcha.body.strip(), flags=re.M)


def entry(metric, table):
    formula = re.sub(r"```.*?```\s*", "", metric.section("Formula"), flags=re.S)
    return "\n\n".join([
        f"## {metric.meta['label']}",
        f"Semantic view: `ANALYTICS.SEMANTIC.{VIEWS[metric.meta['area']][0]}`",
        f"Name in the view: `{metric.meta['model']}.{metric.name}`",
        f"Load sources: {', '.join(table.meta['load_sources'])}",
        f"Synonyms: {', '.join(metric.meta['synonyms'])}",
        f"Definition: {metric.section('Definition')}",
        f"Formula: {formula.strip()}",
        *gotchas(metric),
    ])


def render(kb_root):
    areas = [load_area(name, kb_root) for name in area_names(kb_root)]
    return "\n\n".join([
        "# Glossary",
        "Generated from the knowledge base by `make glossary`. Do not edit it by hand.",
        *[entry(metric, area.tables[metric.meta["model"]]) for area in areas for metric in area.metrics.values() if metric.meta.get("serve") == "semantic"],
        "## Answering and refusal rules",
        READER,
        re.search(r"^1\. .+", (kb_root / "rules.md").read_text(encoding="utf-8"), re.M | re.S)[0].strip(),
    ]) + "\n"


def problems(kb_root):
    return file_problems(render, kb_root, OUT, NAME, "glossary")


def main(argv=None):
    return write_or_check(argv, "Writes the glossary of the analyst plugin from the metric atoms with serve: semantic.", render, KB, OUT, NAME, "glossary")


if __name__ == "__main__":
    sys.exit(main())
