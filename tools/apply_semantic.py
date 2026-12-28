import argparse
import sys

import sf
from build_semantic import NAME, OUT


def main(argv=None):
    argparse.ArgumentParser(description="Create or replace the semantic view from its committed file.").parse_args(argv)
    with sf.connect("PLATFORM_TRANSFORMER") as conn:
        sf.scalar(conn, OUT.read_text(encoding="utf-8"))
    print(f"{NAME} is applied")
    return 0


if __name__ == "__main__":
    sys.exit(main())
