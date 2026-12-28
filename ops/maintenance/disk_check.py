import argparse
import os
import shutil
import sys


def problem(used, total, limit=0.8):
    if used / total <= limit:
        return None
    return f"disk is {round(100 * used / total)} percent full, above {round(100 * limit)}"


def main(argv=None):
    argparse.ArgumentParser(description="Fail when the disk of the landing folder is more than 80 percent full.").parse_args(argv)
    usage = shutil.disk_usage(os.environ["PLATFORM_LANDING_ROOT"])
    found = problem(usage.used, usage.total)
    print(found or f"disk is {round(100 * usage.used / usage.total)} percent full")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
