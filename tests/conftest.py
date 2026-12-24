import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "report"), str(ROOT / "tools"), str(ROOT / "ingestion")]

from story import Story

SHORT = Story(seed=7, history_start=date(2026, 11, 25), horizon_end=date(2026, 12, 12),
              rate_cut=date(2026, 12, 5), campaign=(date(2026, 12, 3), date(2026, 12, 7)), fleet_switch=date(2026, 12, 6),
              kitchen_open_offsets=(-300, -200, -60, 0, 5))
