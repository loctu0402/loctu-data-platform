import argparse
import os
import sys
from datetime import date, time, timedelta
from pathlib import Path

import pandas as pd

from generator import LOCAL_TZ, build_world, slice_window, visible_day
from sources import (FILE_TABLES, POSTGRES_TABLES, AsOfError, connect, ensure_schema, open_ops_book, read_frontier,
                     trailing_4w_rating, upsert, write_files, write_frontier, write_tab)
from story import load_story


def tab_frames(state, as_of):
    rating = trailing_4w_rating(state["kitchen.orders"], state["kitchen.deliveries"], as_of)
    return {"monthly_targets": state["targets.monthly"], "trailing_4w_rating": rating}


def run(as_of, story, conn, files_root, book):
    ensure_schema(conn)
    frontier = read_frontier(conn)
    if not story.history_start <= as_of <= story.horizon_end:
        raise AsOfError(f"as-of {as_of} is outside the story, {story.history_start} to {story.horizon_end}")
    if frontier and as_of < frontier:
        raise AsOfError(f"sources hold data through {frontier}; as-of {as_of} is older and would mix days")
    after = min(frontier, as_of - timedelta(days=1)) if frontier else None
    world = build_world(story)
    window = slice_window(world, after, as_of)
    state = slice_window(world, None, as_of)
    files = write_files({t: window[t] for t in FILE_TABLES}, files_root, world)
    tabs = {name: write_tab(frame, book.worksheet(name)) for name, frame in tab_frames(state, as_of).items()}
    changed = {t: upsert(conn, t, window[t]) for t in POSTGRES_TABLES}
    write_frontier(conn, as_of)
    conn.commit()
    return {"postgres": changed, "files": files, "tabs": tabs}


def run_partial(as_of, until, story, conn):
    ensure_schema(conn)
    frontier = read_frontier(conn)
    if frontier != as_of - timedelta(days=1):
        raise AsOfError(f"sources hold data through {frontier}; a partial day {as_of} needs the day before to be complete")
    window = slice_window(build_world(story), frontier, as_of)
    cut = pd.Timestamp.combine(as_of, until).tz_localize(LOCAL_TZ)
    orders, deliveries = window["kitchen.orders"], window["kitchen.deliveries"]
    changed = {
        "kitchen.orders": upsert(conn, "kitchen.orders", orders[orders["ordered_at"] < cut]),
        "kitchen.deliveries": upsert(conn, "kitchen.deliveries", deliveries[deliveries["delivered_at"] < cut]),
    }
    conn.commit()
    return changed


def write_samples(story, out, days):
    first, last = days
    world = build_world(story)
    state = slice_window(world, None, last)
    window = slice_window(world, first - timedelta(days=1), last)
    orders = window["kitchen.orders"].head(200)
    deliveries = window["kitchen.deliveries"]
    csvs = {
        "kitchen/kitchens": state["kitchen.kitchens"],
        "kitchen/orders": orders,
        "kitchen/deliveries": deliveries[deliveries["order_id"].isin(orders["order_id"])],
        **{f"ops/{name}": frame for name, frame in tab_frames(state, last).items()},
    }
    for name, frame in csvs.items():
        path = Path(out, f"{name}.csv")
        path.parent.mkdir(parents=True, exist_ok=True)
        frame.head(200).to_csv(path, index=False, lineterminator="\n")
    write_files({t: window[t].groupby(visible_day(t, window[t], world)).head(200) for t in FILE_TABLES}, out, world)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Play one business day into the source systems.")
    parser.add_argument("--as-of", type=date.fromisoformat, required=True)
    parser.add_argument("--until", type=time.fromisoformat, metavar="HH:MM")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--samples", metavar="DIR")
    args = parser.parse_args(argv)
    story = load_story()
    if args.samples:
        write_samples(story, args.samples, (args.as_of - timedelta(days=1), args.as_of))
        return 0
    if args.dry_run:
        state = slice_window(build_world(story), None, args.as_of)
        megabytes = {name: frame.memory_usage(deep=True).sum() / 1e6 for name, frame in state.items()}
        for name, frame in state.items():
            print(f"{name}: {len(frame)} rows, {megabytes[name]:.1f} MB")
        print(f"postgres total: {sum(megabytes[t] for t in POSTGRES_TABLES):.1f} MB")
        return 0
    try:
        with connect(os.environ["PLATFORM_PG_DSN"]) as conn:
            if args.until:
                for table, rows in run_partial(args.as_of, args.until, story, conn).items():
                    print(f"{table}: {rows} rows changed")
                return 0
            book = open_ops_book(os.environ["PLATFORM_OPS_SHEET_ID"])
            summary = run(args.as_of, story, conn, os.environ["PLATFORM_FILES_ROOT"], book)
    except AsOfError as error:
        print(error)
        return 2
    for table, rows in summary["postgres"].items():
        print(f"{table}: {rows} rows changed")
    print(f"files: {summary['files']} partitions written")
    for tab, rewritten in summary["tabs"].items():
        print(f"{tab}: {'rewritten' if rewritten else 'unchanged'}")
    print(f"frontier: {args.as_of}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
