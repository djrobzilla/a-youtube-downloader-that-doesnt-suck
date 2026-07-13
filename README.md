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
- Keys: **q** quit · **d** remove selected item · **r** retry failed.

Note: quitting aborts in-flight downloads; finished files are never touched.

## Development

    .venv/bin/python -m pytest

## License

Copyright (c) 2026 Robert Waelder

GPL-3.0 — see [LICENSE](LICENSE).
