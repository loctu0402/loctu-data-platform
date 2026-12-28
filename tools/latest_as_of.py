import argparse
import sys

import sf


def main(argv=None):
    argparse.ArgumentParser(description="Print the last as-of date the raw loader has logged.").parse_args(argv)
    with sf.connect() as conn:
        latest = sf.scalar(conn, "select max(as_of) from RAW.AUDIT.LOAD_LOG")
    if latest is None:
        print("RAW.AUDIT.LOAD_LOG is empty, so there is no as-of to build for", file=sys.stderr)
        return 1
    print(latest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
