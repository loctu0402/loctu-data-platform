import argparse


def file_problems(render, kb_root, out, name, target):
    try:
        text = render(kb_root)
    except ValueError as error:
        return [str(error)]
    return [] if out.exists() and out.read_text(encoding="utf-8") == text else [f"{name} is not what the KB generates; run make {target} and commit the file"]


def write_or_check(argv, description, render, kb_root, out, name, target):
    ap = argparse.ArgumentParser(description=description)
    ap.add_argument("--check", action="store_true", help="write nothing and return 1 when the committed file differs")
    args = ap.parse_args(argv)
    if args.check:
        found = file_problems(render, kb_root, out, name, target)
        for problem in found:
            print(problem)
        return 1 if found else 0
    try:
        text = render(kb_root)
    except ValueError as error:
        print(error)
        return 1
    out.parent.mkdir(exist_ok=True)
    out.write_text(text, encoding="utf-8", newline="\n")
    print(f"{target}: wrote {name}")
    return 0
