# yta — YouTube Audio Downloader TUI: Design

**Date:** 2026-07-12
**Status:** Approved

## Purpose

A terminal-based utility with a friendly GUI-like interface (TUI) for pasting
YouTube URLs, downloading them in a queue, and converting each to a
user-chosen audio format.

## Stack

- **Python 3.12** with a local `.venv` (created by `run.sh` on first launch).
- **Textual** for the TUI (input box, settings row, queue table, progress,
  modal dialogs, mouse support).
- **yt-dlp** used as a Python library (not a subprocess) for metadata,
  download progress hooks, and its ffmpeg audio-extraction post-processor.
- **ffmpeg** from the system (`/usr/bin/ffmpeg`, already installed) performs
  the actual audio conversion.

## UI Layout (single screen)

```
┌─ YouTube Audio Downloader ──────────────────────────────┐
│ URL: [ paste here, Enter to queue ...................]  │
│ Format: (mp3 ▾)   Output dir: [~/Music/youtube......]   │
│ Parallel: (2 ▾)                                         │
├─ Queue ─────────────────────────────────────────────────┤
│ ✔ Rick Astley - Never Gonna...  mp3   done              │
│ ▶ Some Video Title              mp3   ▓▓▓▓░░░░ 52%      │
│ ⏳ (fetching title…)             mp3   queued            │
│ ✖ Bad URL                        —    error: <reason>   │
├─────────────────────────────────────────────────────────┤
│ q Quit  d Remove item  r Retry failed                   │
└─────────────────────────────────────────────────────────┘
```

## Behavior

- **Queueing:** paste a URL into the input and press Enter. A row appears
  immediately with status `queued`; the video title is fetched in the
  background and fills in when known.
- **Playlists:** when the pasted URL is a playlist (or a video-in-playlist
  URL), a modal dialog asks "Whole playlist (N videos) or just this video?".
  Choosing playlist expands it into one queue row per video.
- **Settings (in-UI, persisted):**
  - Audio format: one of `mp3`, `m4a`, `opus`, `flac`, `wav`. Applies to
    items queued after the change (each row captures the format at queue
    time).
  - Output directory: editable text field; created if missing.
  - Parallelism: 1–4 concurrent downloads (default 2).
  - Settings persist to `~/.config/yta/config.json` and are restored on
    launch.
- **Download workers:** a worker pool of the configured size pulls pending
  items. Each row shows live state: `queued` → `downloading NN%` →
  `converting…` → `done ✔`.
- **Failures:** bad URLs, network errors, and blocked videos mark the row
  `error: <short reason>` without stopping the queue. `r` retries failed
  items; `d` removes the selected item.
- **Output files:** named after the video title with yt-dlp's filename
  sanitization, extension matching the chosen format.

## Architecture

Package `yta/` with small, focused modules:

| Module | Responsibility |
|---|---|
| `yta/app.py` | Textual app: widgets, key bindings, modal dialogs; renders queue state |
| `yta/queue.py` | Queue/worker state machine: item lifecycle, worker pool, yt-dlp calls, progress callbacks |
| `yta/config.py` | Load/save `~/.config/yta/config.json` with defaults |

Plus `requirements.txt`, `run.sh` (creates venv, installs deps, launches),
and `tests/`.

The UI depends on `queue.py` only through its public interface (add item,
retry, remove, observe state changes); yt-dlp specifics stay inside
`queue.py` so the UI and tests never touch the network layer directly.

## Error Handling

- Every per-item exception from yt-dlp is caught in the worker and recorded
  on the item as a short human-readable reason; the app never crashes from a
  bad download.
- Unwritable/invalid output directory is surfaced as an item error at
  download start.
- Config file corruption falls back to defaults (and is rewritten on next
  save).

## Testing

- Unit tests for the queue state machine (add, start, progress, complete,
  fail, retry, remove; concurrency limit honored) with the yt-dlp boundary
  mocked.
- Unit tests for config load/save/defaults/corrupt-file fallback.
- No tests hit the network.

## Out of Scope (v1)

- Video (non-audio) downloads, subtitle/thumbnail embedding, download
  history/resume across restarts, search-by-name, non-YouTube sites
  (yt-dlp may incidentally support them, but they're untested).
