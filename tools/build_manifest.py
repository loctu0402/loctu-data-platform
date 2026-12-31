import re
import sys
from collections import defaultdict

import build_glossary
import build_semantic
import yaml
from generated import file_problems, write_or_check
from kb import GOLDEN, KB, LINK, ROOT, area_names, load_area, load_cases, read_atom

NAME = "kb/manifest.yml"
OUT = ROOT / NAME
KINDS = {"metrics": "metric", "tables": "table", "gotchas": "gotcha"}


def linked(atom, text):
    return {(atom.path.parent / target).resolve() for target in LINK.findall(text)}


def generated_files(kb_root, tables):
    feeds = defaultdict(set, {kb_root / "rules.md": {build_glossary.NAME}})
    for metric in build_semantic.served(kb_root)[0]:
        feeds[metric.path].add(f"{build_semantic.FOLDER}/{build_semantic.file_name(metric.meta['area'])}")
        for path in (metric.path, tables[metric.meta["model"]].path, *linked(metric, metric.section("Gotchas"))):
            feeds[path].add(build_glossary.NAME)
    for area in build_semantic.VIEWS:
        for table in re.findall(r"ANALYTICS\.GOLD\.(\w+)", build_semantic.render(kb_root, area)):
            feeds[tables[table.lower()].path].add(f"{build_semantic.FOLDER}/{build_semantic.file_name(area)}")
    return feeds


def golden_cases(areas, tables, golden):
    tested = defaultdict(set)
    for area in areas:
        for case_id, (_, case) in load_cases(area.name, golden).items():
            case = case or {}
            if case.get("expect_refusal"):
                asked = [area.index]
            else:
                asked = [area.metrics.get((case.get("rubric") or {}).get("metric"))]
                asked += [tables.get(name) for name in re.findall(r"\{gold\}\.(\w+)", case.get("expected_sql", ""))]
            for atom in filter(None, asked):
                tested[atom.path].add(case_id)
    return tested


def render(kb_root, golden=GOLDEN):
    kb_root = kb_root.resolve()
    areas = [load_area(name, kb_root) for name in area_names(kb_root)]
    atoms = [read_atom(kb_root / "rules.md"), *(atom for area in areas for atom in area.atoms())]
    names = {atom.path: f"kb/{atom.path.relative_to(kb_root).as_posix()}" for atom in atoms}
    tables = {name: table for area in areas for name, table in area.tables.items()}
    links = {atom.path: linked(atom, atom.body) & names.keys() for atom in atoms}
    feeds, tested = generated_files(kb_root, tables), golden_cases(areas, tables, golden)
    entries = {}
    for atom in atoms:
        kind = KINDS.get(atom.path.parent.name, atom.name)
        entry = {
            "kind": kind,
            "links_to": sorted(names[path] for path in links[atom.path]),
            "linked_from": sorted(names[path] for path, targets in links.items() if atom.path in targets),
            "feeds": sorted(feeds[atom.path]),
        }
        if kind != "rules":
            entry["area"] = atom.path.relative_to(kb_root).parts[0]
        if kind in ("index", "metric", "table"):
            entry["golden_cases"] = sorted(tested[atom.path])
        if kind == "metric":
            entry.update(model=atom.meta["model"], columns=sorted(atom.meta["columns"]), served=atom.meta.get("serve") == "semantic")
        if kind == "table":
            sources = atom.meta["load_sources"]
            entry["load_sources"] = sources if sources == "none" else sorted(sources)
        if kind == "gotcha":
            entry["applies_to"] = sorted(atom.meta["applies_to"])
        entries[names[atom.path]] = entry
    return "# Generated from the knowledge base and the golden cases by `make manifest`. Do not edit it by hand.\n" + yaml.safe_dump(entries)


def problems(kb_root):
    return file_problems(render, kb_root, OUT, NAME, "manifest")


def main(argv=None):
    return write_or_check(argv, "Writes the manifest of the knowledge base: what each atom reads, links, feeds and is tested by.", render, KB, OUT, NAME, "manifest")


if __name__ == "__main__":
    sys.exit(main())
