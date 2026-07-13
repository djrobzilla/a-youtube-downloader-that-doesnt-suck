"""Textual UI for the download queue."""

import os
import sys
import threading
from pathlib import Path
from shutil import which
from subprocess import DEVNULL, Popen

from textual import work
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import (Button, DataTable, Footer, Header, Input, Label,
                             Select)

from yta.config import ALLOWED_FORMATS, Config, load_config, save_config
from yta.downloader import YtDlpDownloader
from yta.queue import DownloadItem, DownloadQueue, Status, is_playlist_url
from yta.state import (STATE_PATH, AppState, PendingItem, load_state,
                       record_finished, save_state)


def make_bar(percent: float, width: int = 8) -> str:
    filled = int(percent / 100 * width)
    return "▓" * filled + "░" * (width - filled)


def _is_wsl(proc_version: Path = Path("/proc/version")) -> bool:
    if os.environ.get("WSL_DISTRO_NAME"):
        return True
    try:
        return "microsoft" in proc_version.read_text().lower()
    except OSError:
        return False


def folder_opener() -> list[str] | None:
    """Command that opens the CWD in the host file manager, or None.

    Run with cwd=<target folder>; '.' avoids path-translation issues
    (explorer.exe can't take Linux paths, but opens the CWD fine).
    """
    if _is_wsl():
        return ["explorer.exe", "."]
    if sys.platform == "darwin":
        return ["open", "."]
    if which("xdg-open"):
        return ["xdg-open", "."]
    return None


class PlaylistScreen(ModalScreen[str]):
    """Asks whether to queue the whole playlist or just the one video."""

    def __init__(self, count: int, has_video: bool):
        super().__init__()
        self.count = count
        self.has_video = has_video

    def compose(self) -> ComposeResult:
        with Vertical(id="playlist-dialog"):
            yield Label(f"This link is a playlist with {self.count} videos.")
            with Horizontal():
                yield Button(f"Whole playlist ({self.count})",
                             id="playlist", variant="primary")
                if self.has_video:
                    yield Button("Just this video", id="video")
                yield Button("Cancel", id="cancel")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id)


class HistoryScreen(ModalScreen):
    """Read-only table of past downloads, newest first."""

    BINDINGS = [
        ("escape", "close_history", "Close"),
        ("h", "close_history", "Close"),
    ]

    def __init__(self, entries):
        super().__init__()
        self.entries = entries

    def compose(self) -> ComposeResult:
        with Vertical(id="history-dialog"):
            yield Label(f"Download history ({len(self.entries)})")
            yield DataTable(id="history-table")
            yield Label("Esc to close", id="history-hint")

    def on_mount(self) -> None:
        table = self.query_one("#history-table", DataTable)
        table.cursor_type = "row"
        table.add_columns("When", "Title", "Format", "Status")
        for entry in self.entries:
            when = entry.finished_at.replace("T", " ")[:16]
            status = ("done ✔" if entry.status == "done"
                      else f"error: {entry.error}")
            table.add_row(when, entry.title, entry.audio_format, status)

    def action_close_history(self) -> None:
        self.dismiss()


class YtaApp(App):
    TITLE = "YouTube Audio Downloader"
    BINDINGS = [
        ("q", "quit", "Quit"),
        ("d", "remove_item", "Remove item"),
        ("r", "retry_failed", "Retry failed"),
        ("space", "toggle_pause", "Pause/Resume"),
        ("h", "history", "History"),
        ("o", "open_folder", "Open folder"),
    ]
    CSS = """
    #url { margin: 0 1; }
    #settings { height: 3; padding: 0 1; }
    #settings Label { padding: 1 0 0 1; }
    #settings Select { width: 14; }
    #outdir { width: 1fr; }
    #queue { margin: 0 1; }
    PlaylistScreen { align: center middle; }
    #playlist-dialog {
        width: 64; height: auto; padding: 1 2;
        border: thick $primary; background: $surface;
    }
    #playlist-dialog Horizontal { height: auto; align: center middle; }
    #playlist-dialog Button { margin: 1 1 0 1; }
    HistoryScreen { align: center middle; }
    #history-dialog {
        width: 90%; height: 80%; padding: 1 2;
        border: thick $primary; background: $surface;
    }
    #history-table { height: 1fr; margin: 1 0; }
    #history-hint { color: $text-muted; }
    """

    def __init__(self, downloader=None, config: Config | None = None,
                 state_path: Path | None = None):
        super().__init__()
        self.config = config or load_config()
        self.downloader = downloader or YtDlpDownloader()
        self.queue = DownloadQueue(self.downloader,
                                   parallel=self.config.parallel,
                                   on_change=self._queue_changed)
        self._state_path = state_path or STATE_PATH
        self.state = load_state(self._state_path)
        self._recorded: set[int] = set()
        self._ui_thread = threading.get_ident()
        self._known_rows: set[str] = set()
        self._column_keys = []

    def compose(self) -> ComposeResult:
        yield Header()
        yield Input(placeholder="Paste a YouTube URL and press Enter",
                    id="url")
        with Horizontal(id="settings"):
            yield Label("Format:")
            yield Select([(f, f) for f in ALLOWED_FORMATS],
                         value=self.config.audio_format,
                         id="format", allow_blank=False)
            yield Label("Output dir:")
            yield Input(value=self.config.output_dir, id="outdir")
            yield Label("Parallel:")
            yield Select([(str(n), n) for n in (1, 2, 3, 4)],
                         value=self.config.parallel,
                         id="parallel", allow_blank=False)
        yield DataTable(id="queue")
        yield Footer()

    def on_mount(self) -> None:
        table = self.query_one("#queue", DataTable)
        table.cursor_type = "row"
        self._column_keys = list(table.add_columns("Title", "Format",
                                                   "Status"))
        self.query_one("#url", Input).focus()
        if which("ffmpeg") is None:
            self.notify(
                "ffmpeg not found — downloads will fail to convert. "
                "Install ffmpeg and restart.",
                severity="error", timeout=30)
        if self.state.paused:
            self.queue.pause()
        for p in self.state.pending:
            self.queue.add(p.url, p.audio_format, p.output_dir,
                           title=p.title)
        self._update_pause_ui()

    # -- queue -> UI ------------------------------------------------------

    def _queue_changed(self, item: DownloadItem) -> None:
        if threading.get_ident() == self._ui_thread:
            self._refresh_row(item)
        else:
            self.call_from_thread(self._refresh_row, item)

    def _refresh_row(self, item: DownloadItem) -> None:
        table = self.query_one("#queue", DataTable)
        key = str(item.id)
        if key not in self._known_rows:
            if not any(i.id == item.id for i in self.queue.items):
                return  # removed before the update arrived
            table.add_row(*self._row_cells(item), key=key)
            self._known_rows.add(key)
        elif key in table.rows:
            for col_key, value in zip(self._column_keys,
                                      self._row_cells(item)):
                table.update_cell(key, col_key, value)
        if (item.status in (Status.DONE, Status.ERROR)
                and item.id not in self._recorded):
            self._recorded.add(item.id)
            record_finished(self.state, item)
            self._save_state()

    def _row_cells(self, item: DownloadItem) -> tuple[str, str, str]:
        return (item.title or "(fetching title…)", item.audio_format,
                self._status_text(item))

    def _status_text(self, item: DownloadItem) -> str:
        if item.status is Status.DOWNLOADING:
            return f"{make_bar(item.progress)} {item.progress:3.0f}%"
        if item.status is Status.CONVERTING:
            return "converting…"
        if item.status is Status.DONE:
            return "done ✔"
        if item.status is Status.ERROR:
            return f"error: {item.error}"
        return "⏸ paused" if self.queue.paused else "queued"

    def _save_state(self) -> None:
        self.state.pending = [
            PendingItem(url=i.url, audio_format=i.audio_format,
                        output_dir=i.output_dir, title=i.title)
            for i in self.queue.items
            if i.status in (Status.QUEUED, Status.DOWNLOADING,
                            Status.CONVERTING)
        ]
        self.state.paused = self.queue.paused
        try:
            save_state(self.state, self._state_path)
        except OSError as exc:
            self.notify(f"Could not save history: {exc}",
                        severity="warning")

    def _update_pause_ui(self) -> None:
        self.sub_title = "⏸ PAUSED" if self.queue.paused else ""
        for item in self.queue.items:
            self._refresh_row(item)

    # -- user input -------------------------------------------------------

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "outdir":
            value = event.value.strip()
            if value:
                self.config.output_dir = value
                save_config(self.config)
                self.notify("Output directory saved")
            return
        if event.input.id != "url":
            return
        url = event.value.strip()
        event.input.value = ""
        if not url:
            return
        if is_playlist_url(url):
            self.notify("Checking playlist…")
            self._probe_playlist(url)
        else:
            self.queue.add(url, self.config.audio_format,
                           self.config.output_dir)
            self._save_state()

    def on_select_changed(self, event: Select.Changed) -> None:
        # Select fires Changed on mount too; only persist real changes.
        if event.select.id == "format":
            if self.config.audio_format == str(event.value):
                return
            self.config.audio_format = str(event.value)
        elif event.select.id == "parallel":
            if self.config.parallel == int(event.value):
                return
            self.config.parallel = int(event.value)
            self.queue.set_parallel(self.config.parallel)
        else:
            return
        save_config(self.config)

    # -- playlists --------------------------------------------------------

    @work(thread=True)
    def _probe_playlist(self, url: str) -> None:
        try:
            entries = self.downloader.fetch_playlist(url)
        except Exception as exc:  # noqa: BLE001 - show, don't crash
            self.call_from_thread(self.notify,
                                  f"Could not read playlist: {exc}",
                                  severity="error")
            return
        self.call_from_thread(self._ask_playlist, url, entries)

    def _ask_playlist(self, url: str, entries) -> None:
        has_video = "v=" in url

        def handle(choice: str | None) -> None:
            if choice == "playlist":
                for entry in entries:
                    self.queue.add(entry.url, self.config.audio_format,
                                   self.config.output_dir, title=entry.title)
            elif choice == "video":
                self.queue.add(url, self.config.audio_format,
                               self.config.output_dir)
            if choice in ("playlist", "video"):
                self._save_state()

        self.push_screen(PlaylistScreen(len(entries), has_video), handle)

    # -- actions ----------------------------------------------------------

    def action_remove_item(self) -> None:
        table = self.query_one("#queue", DataTable)
        if not table.row_count:
            return
        row_key = table.coordinate_to_cell_key(
            table.cursor_coordinate).row_key
        if self.queue.remove(int(row_key.value)):
            table.remove_row(row_key)
            self._known_rows.discard(row_key.value)
            self._save_state()
        else:
            self.notify("Can't remove an active download",
                        severity="warning")

    def action_retry_failed(self) -> None:
        retried = False
        for item in self.queue.items:
            if item.status is Status.ERROR and self.queue.retry(item.id):
                self._recorded.discard(item.id)
                retried = True
        if retried:
            self._save_state()

    def action_toggle_pause(self) -> None:
        if self.queue.paused:
            self.queue.resume()
        else:
            self.queue.pause()
        self._update_pause_ui()
        self._save_state()

    def action_history(self) -> None:
        self.push_screen(HistoryScreen(list(self.state.history)))

    def action_open_folder(self) -> None:
        path = Path(self.config.output_dir).expanduser()
        try:
            path.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self.notify(f"Can't open {path}: {exc}", severity="error")
            return
        cmd = folder_opener()
        if cmd is None:
            self.notify(f"No file manager found — files are in {path}")
            return
        # Fire and forget: explorer.exe exits nonzero even on success.
        Popen(cmd, cwd=str(path), stdout=DEVNULL, stderr=DEVNULL)
