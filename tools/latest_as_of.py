import argparse
import os
import sys

import sf


def main(argv=None):
    argparse.ArgumentParser(description="Print the last as-of date the raw loader has logged.").parse_args(argv)
    load_log = f"{os.environ.get('RAW_DATABASE') or 'RAW'}.AUDIT.LOAD_LOG"
    with sf.connect() as conn:
        latest = sf.scalar(conn, f"select max(as_of) from {load_log}")
    if latest is None:
        print(f"{load_log} is empty, so there is no as-of to build for", file=sys.stderr)
        return 1
    print(latest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
