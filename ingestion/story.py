from dataclasses import dataclass
from datetime import date
from pathlib import Path

import yaml

STORY_PATH = Path(__file__).with_name("story.yml")


@dataclass(frozen=True)
class Story:
    seed: int
    history_start: date
    horizon_end: date
    rate_cut: date
    campaign: tuple[date, date]
    fleet_switch: date
    kitchen_open_offsets: tuple[int, ...]
    holidays: tuple[date, ...]


def load_story(path: Path = STORY_PATH) -> Story:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    raw["campaign"] = tuple(raw["campaign"])
    raw["kitchen_open_offsets"] = tuple(raw["kitchen_open_offsets"])
    raw["holidays"] = tuple(raw["holidays"])
    return Story(**raw)
