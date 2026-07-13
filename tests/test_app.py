from yta.app import YtaApp
from yta.config import Config
from yta.queue import Status


class FakeDownloader:
    def fetch_title(self, url):
        return "Test Video"

    def fetch_playlist(self, url):
        return []

    def download(self, url, audio_format, output_dir, on_progress):
        on_progress("downloading", 50.0)
        on_progress("converting", 100.0)


async def test_warns_at_startup_when_ffmpeg_missing(tmp_path, monkeypatch):
    monkeypatch.setattr("yta.app.which", lambda name: None)
    notes = []
    monkeypatch.setattr(YtaApp, "notify",
                        lambda self, message, **kw: notes.append(message))
    app = YtaApp(downloader=FakeDownloader(),
                 config=Config(output_dir=str(tmp_path)))
    async with app.run_test() as pilot:
        await pilot.pause()
    assert any("ffmpeg" in n for n in notes)


async def test_no_ffmpeg_warning_when_present(tmp_path, monkeypatch):
    monkeypatch.setattr("yta.app.which", lambda name: "/usr/bin/ffmpeg")
    notes = []
    monkeypatch.setattr(YtaApp, "notify",
                        lambda self, message, **kw: notes.append(message))
    app = YtaApp(downloader=FakeDownloader(),
                 config=Config(output_dir=str(tmp_path)))
    async with app.run_test() as pilot:
        await pilot.pause()
    assert notes == []


async def test_launching_app_does_not_save_config(tmp_path, monkeypatch):
    saves = []
    monkeypatch.setattr("yta.app.save_config",
                        lambda cfg, *a, **kw: saves.append(cfg))
    app = YtaApp(downloader=FakeDownloader(),
                 config=Config(output_dir=str(tmp_path)))
    async with app.run_test() as pilot:
        await pilot.pause()
    assert saves == []  # Select fires Changed on mount; must not persist


async def test_paste_url_adds_row_and_completes(tmp_path):
    app = YtaApp(downloader=FakeDownloader(),
                 config=Config(output_dir=str(tmp_path)))
    async with app.run_test() as pilot:
        url_input = app.query_one("#url")
        url_input.value = "https://www.youtube.com/watch?v=abc123"
        await pilot.press("enter")
        assert app.queue.wait_idle(2.0)
        await pilot.pause()
        table = app.query_one("#queue")
        assert table.row_count == 1
        item = app.queue.items[0]
        assert item.status is Status.DONE
        assert item.audio_format == "mp3"
