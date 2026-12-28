import json

from fsspec.core import url_to_fs


class EmptyFeedError(Exception):
    pass


def snapshots(root, feed, as_of):
    stem = f"{root}/{feed}/as_of={as_of}"
    fs, _ = url_to_fs(root)
    found = {0: f"{stem}.json"} if fs.exists(f"{stem}.json") else {}
    found.update({int(path.rsplit(".r", 1)[1].removesuffix(".json")): path for path in fs.glob(f"{stem}.r*.json")})
    return fs, found


def write_snapshot(root, feed, as_of, rows, source, now, refetch=False):
    if not rows:
        raise EmptyFeedError(f"{feed} returned no rows for {as_of}; nothing written")
    fs, found = snapshots(root, feed, as_of)
    if found and not refetch:
        return None
    sequence = f".r{max(found) + 1}" if found else ""
    path = f"{root}/{feed}/as_of={as_of}{sequence}.json"
    meta = {"schema_version": 1, "key": feed, "as_of": str(as_of), "generated_at": now.isoformat(), "source": source}
    fs.makedirs(f"{root}/{feed}", exist_ok=True)
    with fs.open(f"{path}.tmp", "w", encoding="utf-8") as file:
        json.dump({"_meta": meta, "rows": rows}, file, ensure_ascii=False, indent=2)
    fs.mv(f"{path}.tmp", path)
    return path


def read_snapshot(root, feed, as_of):
    fs, found = snapshots(root, feed, as_of)
    if not found:
        return None
    with fs.open(found[max(found)], "r", encoding="utf-8") as file:
        return json.load(file)
