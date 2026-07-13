"""The only module that talks to yt-dlp (and, through it, ffmpeg)."""

import re
from dataclasses import dataclass
from pathlib import Path

from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError as _YtDlpError

from yta.queue import DownloadFailed, PauseRequested

class _SilentLogger:
    """Swallows yt-dlp's console output; errors surface as exceptions,
    which the queue turns into per-item error rows."""

    def debug(self, msg):
        pass

    def info(self, msg):
        pass

    def warning(self, msg):
        pass

    def error(self, msg):
        pass


_QUIET = {"quiet": True, "no_warnings": True, "noprogress": True,
          "logger": _SilentLogger(),
          "color": {"stdout": "never", "stderr": "never"}}
_ANSI = re.compile(r"\x1b\[[0-9;]*m")


def _short_reason(msg: str, limit: int = 80) -> str:
    msg = _ANSI.sub("", msg).removeprefix("ERROR: ").strip()
    first = msg.splitlines()[0] if msg else "download failed"
    return first if len(first) <= limit else first[: limit - 1] + "…"


def _translate(exc: _YtDlpError) -> BaseException:
    """yt-dlp wraps exceptions from progress hooks in DownloadError;
    a wrapped PauseRequested must come back out as itself, not as a
    user-visible failure."""
    exc_info = getattr(exc, "exc_info", None)
    cause = exc_info[1] if exc_info else exc.__cause__
    if isinstance(cause, PauseRequested):
        return cause
    return DownloadFailed(_short_reason(str(exc)))


@dataclass
class PlaylistEntry:
    url: str
    title: str | None


class YtDlpDownloader:
    def fetch_title(self, url: str) -> str:
        opts = _QUIET | {"noplaylist": True, "extract_flat": True}
        with YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
        return info.get("title") or url

    def fetch_playlist(self, url: str) -> list[PlaylistEntry]:
        opts = _QUIET | {"extract_flat": "in_playlist"}
        with YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
        entries = info.get("entries") or [info]
        return [
            PlaylistEntry(
                url=e.get("url") or e.get("webpage_url") or url,
                title=e.get("title"),
            )
            for e in entries
        ]

    def download(self, url: str, audio_format: str, output_dir: str,
                 on_progress) -> None:
        out = Path(output_dir).expanduser()
        out.mkdir(parents=True, exist_ok=True)

        def hook(d: dict) -> None:
            if d["status"] == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate")
                if total:
                    on_progress("downloading",
                                d.get("downloaded_bytes", 0) / total * 100)
            elif d["status"] == "finished":
                on_progress("converting", 100.0)

        opts = _QUIET | {
            "format": "bestaudio/best",
            "outtmpl": str(out / "%(title)s.%(ext)s"),
            "noplaylist": True,
            "progress_hooks": [hook],
            "postprocessors": [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": audio_format,
                "preferredquality": "0",
            }],
        }
        try:
            with YoutubeDL(opts) as ydl:
                ydl.download([url])
        except PauseRequested:
            raise
        except _YtDlpError as exc:
            raise _translate(exc) from exc
