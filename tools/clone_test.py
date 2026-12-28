import argparse
import os
import sys

import sf

CLONES = {"ANALYTICS_TEST": "ANALYTICS", "RAW_TEST": "RAW"}


def main(argv=None):
    argparse.ArgumentParser(description="Replace the two test databases with a clone of production.").parse_args(argv)
    if os.environ.get("PLATFORM_ENV") != "prod":
        print("PLATFORM_ENV is not prod: a clone replaces the database a test run is using, so only production makes it")
        return 1
    with sf.connect("PLATFORM_TRANSFORMER") as conn:
        for clone, source in CLONES.items():
            sf.scalar(conn, f"create or replace database {clone} clone {source}")
            print(f"{clone} is a clone of {source}")
        sf.scalar(conn, "grant usage on database RAW_TEST to role PLATFORM_LOADER")
    return 0


if __name__ == "__main__":
    sys.exit(main())
