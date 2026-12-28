import argparse
import sys

import sf


def main(argv=None):
    parser = argparse.ArgumentParser(description="Drop the schemas CI built for one pull request.")
    parser.add_argument("--pull-request", type=int, required=True)
    args = parser.parse_args(argv)
    with sf.connect() as conn:
        schemas = sf.frame(conn, "select schema_name from ANALYTICS_CI.INFORMATION_SCHEMA.SCHEMATA "
                                 f"where startswith(schema_name || '_', 'PR_{args.pull_request}_')")["schema_name"]
        for schema in schemas:
            sf.scalar(conn, f"drop schema if exists ANALYTICS_CI.{schema}")
            print(f"dropped ANALYTICS_CI.{schema}")
    print(f"{len(schemas)} schemas of pull request {args.pull_request} dropped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
