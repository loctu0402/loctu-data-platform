import json
from datetime import date, datetime, timezone

from fsspec.core import url_to_fs


class SendLedger:
    def __init__(self, root: str):
        self.root = root
        self.fs, _ = url_to_fs(root)

    def path(self, as_of, channel):
        return f"{self.root}/{as_of}/{channel}.json"

    def sent(self, as_of: date, channel: str) -> bool:
        return self.fs.exists(self.path(as_of, channel))

    def record(self, as_of: date, channel: str, digest: str) -> None:
        entry = {"as_of": str(as_of), "channel": channel, "digest": digest, "sent_at": datetime.now(timezone.utc).isoformat()}
        self.fs.makedirs(f"{self.root}/{as_of}", exist_ok=True)
        with self.fs.open(self.path(as_of, channel), "x", encoding="utf-8") as file:
            json.dump(entry, file, indent=2)
