# yta — YouTube Audio Downloader

A terminal UI for pasting YouTube URLs, downloading them in a queue, and
converting each to the audio format of your choice (mp3, m4a, opus, flac,
wav).

## Requirements

- Python 3.12+
- ffmpeg on PATH

## Run

    ./run.sh

First launch creates a `.venv` and installs dependencies (Textual, yt-dlp).

## Use

- Paste a YouTube URL into the input box and press **Enter** to queue it.
- Playlist links pop up a dialog: whole playlist or just that video.
- **Format**, **Output dir** (press Enter to save), and **Parallel**
  downloads are set in the bar below the input; settings persist to
  `~/.config/yta/config.json`.
- Keys (act when focus is on the queue table — press Tab to leave the
  URL box): **space** pause/resume · **h** history · **o** open output
  folder · **d** remove selected item · **r** retry failed · **q** quit.
- Pause interrupts in-flight downloads; yt-dlp keeps the partial file
  and resumes from the same byte offset. Items already converting
  finish first.
- Unfinished queue items and the paused state are restored on next
  launch; history and queue state live in `~/.local/share/yta/state.json`.

Note: quitting interrupts in-flight downloads, but they are restored as
queued on next launch and resume from their partial files.

## Development

    .venv/bin/python -m pytest

## License

Copyright (c) 2026 Robert Waelder

GPL-3.0 — see [LICENSE](LICENSE).
