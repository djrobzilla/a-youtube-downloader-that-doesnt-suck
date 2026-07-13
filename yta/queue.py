"""Download queue: thread-safe state machine plus worker pool.

The downloader is injected so this module never touches the network
directly; yt-dlp specifics live in yta/downloader.py.
"""

import threading
from dataclasses import dataclass
from enum import Enum
from urllib.parse import parse_qs, urlparse


def is_playlist_url(url: str) -> bool:
    """True when the URL refers to a playlist (or a video inside one)."""
    parsed = urlparse(url)
    if "/playlist" in parsed.path:
        return True
    return "list" in parse_qs(parsed.query)


class Status(str, Enum):
    QUEUED = "queued"
    DOWNLOADING = "downloading"
    CONVERTING = "converting"
    DONE = "done"
    ERROR = "error"


class DownloadFailed(Exception):
    """A download failed for a reason worth showing to the user."""


class PauseRequested(Exception):
    """Raised inside a progress callback to interrupt a download for pause.

    Not an error: the worker returns the item to QUEUED and yt-dlp keeps
    its .part file, so resuming continues from the same byte offset.
    """


@dataclass
class DownloadItem:
    id: int
    url: str
    audio_format: str
    output_dir: str
    title: str | None = None
    status: Status = Status.QUEUED
    progress: float = 0.0
    error: str | None = None


class DownloadQueue:
    def __init__(self, downloader, parallel: int = 2, on_change=None):
        self._downloader = downloader
        self._parallel = min(4, max(1, parallel))
        self._on_change = on_change or (lambda item: None)
        self._items: dict[int, DownloadItem] = {}
        self._order: list[int] = []
        self._next_id = 1
        self._active = 0
        self._paused = False
        self._lock = threading.RLock()
        self._idle = threading.Condition(self._lock)

    @property
    def items(self) -> list[DownloadItem]:
        with self._lock:
            return [self._items[i] for i in self._order]

    def add(self, url: str, audio_format: str, output_dir: str,
            title: str | None = None) -> DownloadItem:
        with self._lock:
            item = DownloadItem(self._next_id, url, audio_format,
                                output_dir, title=title)
            self._next_id += 1
            self._items[item.id] = item
            self._order.append(item.id)
        self._on_change(item)
        if title is None:
            threading.Thread(target=self._fetch_title, args=(item,),
                             daemon=True).start()
        self._maybe_start()
        return item

    def retry(self, item_id: int) -> bool:
        with self._lock:
            item = self._items.get(item_id)
            if item is None or item.status is not Status.ERROR:
                return False
            item.status = Status.QUEUED
            item.progress = 0.0
            item.error = None
        self._on_change(item)
        self._maybe_start()
        return True

    def remove(self, item_id: int) -> bool:
        with self._lock:
            item = self._items.get(item_id)
            if item is None or item.status in (Status.DOWNLOADING,
                                               Status.CONVERTING):
                return False
            del self._items[item_id]
            self._order.remove(item_id)
        return True

    def set_parallel(self, n: int) -> None:
        with self._lock:
            self._parallel = min(4, max(1, int(n)))
        self._maybe_start()

    @property
    def paused(self) -> bool:
        with self._lock:
            return self._paused

    def pause(self) -> None:
        with self._lock:
            self._paused = True
        # In-flight downloads interrupt themselves at their next
        # downloading-phase progress tick via PauseRequested.

    def resume(self) -> None:
        with self._lock:
            self._paused = False
        self._maybe_start()

    def wait_idle(self, timeout: float | None = None) -> bool:
        with self._idle:
            return self._idle.wait_for(
                lambda: self._active == 0 and (self._paused
                                               or not self._pending()),
                timeout)

    def _pending(self) -> list[DownloadItem]:
        return [self._items[i] for i in self._order
                if self._items[i].status is Status.QUEUED]

    def _maybe_start(self) -> None:
        to_start = []
        with self._lock:
            if self._paused:
                return
            for item in self._pending():
                if self._active >= self._parallel:
                    break
                item.status = Status.DOWNLOADING
                self._active += 1
                to_start.append(item)
        for item in to_start:
            self._on_change(item)
            threading.Thread(target=self._run, args=(item,),
                             daemon=True).start()

    def _run(self, item: DownloadItem) -> None:
        def on_progress(phase: str, percent: float) -> None:
            if phase == "downloading" and self._paused:
                raise PauseRequested()
            with self._lock:
                item.status = (Status.CONVERTING if phase == "converting"
                               else Status.DOWNLOADING)
                item.progress = percent
            self._on_change(item)

        try:
            self._downloader.download(item.url, item.audio_format,
                                      item.output_dir, on_progress)
        except PauseRequested:
            with self._lock:
                item.status = Status.QUEUED
                item.progress = 0.0
        except DownloadFailed as exc:
            with self._lock:
                item.status = Status.ERROR
                item.error = str(exc)
        except Exception as exc:  # noqa: BLE001 - queue must never crash
            with self._lock:
                item.status = Status.ERROR
                item.error = f"{type(exc).__name__}: {exc}"
        else:
            with self._lock:
                item.status = Status.DONE
                item.progress = 100.0
        self._on_change(item)
        with self._idle:
            self._active -= 1
            self._idle.notify_all()
        self._maybe_start()

    def _fetch_title(self, item: DownloadItem) -> None:
        try:
            title = self._downloader.fetch_title(item.url)
        except Exception:  # noqa: BLE001 - title is cosmetic
            title = item.url
        with self._lock:
            if item.id in self._items:
                item.title = title
        self._on_change(item)
