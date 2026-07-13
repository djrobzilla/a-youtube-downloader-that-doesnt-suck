"""Persistent download history and queue snapshot (state.json)."""

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from yta.queue import DownloadItem

STATE_PATH = Path("~/.local/share/yta/state.json").expanduser()
HISTORY_CAP = 1000


@dataclass
class HistoryEntry:
    title: str
    url: str
    audio_format: str
    output_dir: str
    status: str  # "done" | "error"
    error: str | None
    finished_at: str  # ISO 8601 UTC


@dataclass
class PendingItem:
    url: str
    audio_format: str
    output_dir: str
    title: str | None


@dataclass
class AppState:
    history: list[HistoryEntry] = field(default_factory=list)
    pending: list[PendingItem] = field(default_factory=list)
    paused: bool = False


def load_state(path: Path = STATE_PATH) -> AppState:
    try:
        data = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return AppState()
    state = AppState()
    if not isinstance(data, dict):
        return state
    if isinstance(data.get("paused"), bool):
        state.paused = data["paused"]
    for record in data.get("history") or []:
        try:
            state.history.append(HistoryEntry(
                title=str(record["title"]),
                url=str(record["url"]),
                audio_format=str(record["audio_format"]),
                output_dir=str(record["output_dir"]),
                status=str(record["status"]),
                error=record.get("error"),
                finished_at=str(record["finished_at"]),
            ))
        except (KeyError, TypeError):
            continue
    for record in data.get("pending") or []:
        try:
            state.pending.append(PendingItem(
                url=str(record["url"]),
                audio_format=str(record["audio_format"]),
                output_dir=str(record["output_dir"]),
                title=record.get("title"),
            ))
        except (KeyError, TypeError):
            continue
    del state.history[HISTORY_CAP:]
    return state


def save_state(state: AppState, path: Path = STATE_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "history": [asdict(entry) for entry in state.history[:HISTORY_CAP]],
        "pending": [asdict(item) for item in state.pending],
        "paused": state.paused,
    }
    path.write_text(json.dumps(payload, indent=2))


def record_finished(state: AppState, item: DownloadItem) -> HistoryEntry:
    entry = HistoryEntry(
        title=item.title or item.url,
        url=item.url,
        audio_format=item.audio_format,
        output_dir=item.output_dir,
        status=item.status.value,
        error=item.error,
        finished_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )
    state.history.insert(0, entry)
    del state.history[HISTORY_CAP:]
    return entry
