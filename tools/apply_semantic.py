import argparse
import sys

import sf
from build_semantic import FOLDER, OUT, VIEWS, file_name


def main(argv=None):
    argparse.ArgumentParser(description="Create or replace each semantic view from its committed file.").parse_args(argv)
    with sf.connect("PLATFORM_TRANSFORMER") as conn:
        for name in map(file_name, VIEWS):
            sf.scalar(conn, (OUT / name).read_text(encoding="utf-8"))
            print(f"{FOLDER}/{name} is applied")
    return 0


if __name__ == "__main__":
    sys.exit(main())
