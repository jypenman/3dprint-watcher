"""Settings, read from ~/.3dprint-watcher/config.toml (every key optional)."""
from __future__ import annotations

import os
try:
    import tomllib
except ImportError:  # Python 3.9 / 3.10
    import tomli as tomllib
from dataclasses import dataclass, fields

HOME = os.path.expanduser("~/.3dprint-watcher")
DEFAULT_WATCH = os.path.expanduser("~/Library/Mobile Documents/com~apple~CloudDocs/3D Prints Share")


@dataclass
class Config:
    watch_folder: str = DEFAULT_WATCH
    bed_x: float = 150.0          # Flashforge Adventurer 3 build volume, mm
    bed_y: float = 150.0
    bed_z: float = 150.0
    margin: float = 5.0           # mm kept clear on each side of the bed
    z_margin: float = 5.0
    chamfer_size: float = 0.5     # mm, 45 degrees
    chamfer_min_feature: float = 3.0  # thinner walls / pegs keep a sharp bottom edge
    chamfer_min_hole: float = 2.0     # smaller holes keep a sharp bottom edge
    chamfer_mate_gap: float = 1.0     # ...unless mated: a part within this gap gets chamfered anyway
    min_scale: float = 0.70       # never shrink below this; flag for redesign instead
    gap_max: float = 1.0          # air gaps up to this wide count as clearances
    gap_max_offset: float = 0.10  # most the skin may move inward to restore clearances
    output_subfolder: str = "Print-ready"
    review_folder: str = "_3dprint-watcher"
    poll_seconds: float = 20.0
    review_server: bool = True      # serve the review page at http://127.0.0.1:<review_port>/ (this Mac only)
    review_port: int = 8765
    max_memory_mb: float = 3000     # a model needing more is skipped and put on the review list
    max_seconds: float = 600        # same for a model that takes longer than this
    batch_limit: int = 8            # files processed per pass, so the Mac and the review page stay responsive
    settle_seconds: float = 15.0  # wait until a file stops changing (iCloud downloads)
    notify: bool = True
    reminders: bool = False       # also add a Reminders item for each model needing review
    reminders_list: str = "Reminders"
    extensions: tuple = (".stl", ".3mf", ".obj")

    @property
    def review_dir(self) -> str:
        return os.path.join(self.watch_folder, self.review_folder)


def load_config(path: str | None = None) -> Config:
    path = path or os.path.join(HOME, "config.toml")
    cfg = Config()
    if os.path.exists(path):
        with open(path, "rb") as f:
            data = tomllib.load(f)
        names = {f.name for f in fields(Config)}
        for k, v in data.items():
            if k in names:
                setattr(cfg, k, tuple(v) if k == "extensions" else v)
    cfg.watch_folder = os.path.expanduser(cfg.watch_folder)
    return cfg
