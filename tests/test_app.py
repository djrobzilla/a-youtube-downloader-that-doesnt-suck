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
