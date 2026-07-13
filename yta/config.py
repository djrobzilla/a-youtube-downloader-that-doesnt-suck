"""Persisted user settings for yta."""

import json
from dataclasses import asdict, dataclass
from pathlib import Path

ALLOWED_FORMATS = ("mp3", "m4a", "opus", "flac", "wav")
CONFIG_PATH = Path("~/.config/yta/config.json").expanduser()


@dataclass
class Config:
    audio_format: str = "mp3"
    output_dir: str = str(Path("~/Music/youtube").expanduser())
    parallel: int = 2


def load_config(path: Path = CONFIG_PATH) -> Config:
    try:
        data = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return Config()
    cfg = Config()
    if isinstance(data, dict):
        if data.get("audio_format") in ALLOWED_FORMATS:
            cfg.audio_format = data["audio_format"]
        out = data.get("output_dir")
        if isinstance(out, str) and out:
            cfg.output_dir = out
        par = data.get("parallel")
        if isinstance(par, int):
            cfg.parallel = min(4, max(1, par))
    return cfg


def save_config(cfg: Config, path: Path = CONFIG_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(cfg), indent=2))
