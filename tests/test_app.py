from yta.app import YtaApp
from yta.config import Config
from yta.queue import Status
from yta.state import AppState, PendingItem, load_state, save_state


class FakeDownloader:
    def fetch_title(self, url):
        return "Test Video"

    def fetch_playlist(self, url):
        return []

    def download(self, url, audio_format, output_dir, on_progress):
        on_progress("downloading", 50.0)
        on_progress("converting", 100.0)


async def test_finished_download_recorded_and_pending_cleared(tmp_path):
    state_path = tmp_path / "state.json"
    app = YtaApp(downloader=FakeDownloader(),
                 config=Config(output_dir=str(tmp_path)),
                 state_path=state_path)
    async with app.run_test() as pilot:
        app.query_one("#url").value = "https://youtu.be/abc"
        await pilot.press("enter")
        assert app.queue.wait_idle(2.0)
        await pilot.pause()
    state = load_state(state_path)
    assert len(state.history) == 1
    assert state.history[0].status == "done"
    assert state.history[0].title == "Test Video"
    assert state.pending == []


async def test_pending_and_paused_restored_on_launch(tmp_path):
    state_path = tmp_path / "state.json"
    save_state(AppState(
        pending=[PendingItem(url="u1", audio_format="opus",
                             output_dir=str(tmp_path), title="Saved")],
        paused=True,
    ), state_path)
    app = YtaApp(downloader=FakeDownloader(),
                 config=Config(output_dir=str(tmp_path)),
                 state_path=state_path)
    async with app.run_test() as pilot:
        await pilot.pause()
        items = app.queue.items
        assert len(items) == 1
        assert items[0].title == "Saved"
        assert items[0].audio_format == "opus"
        assert app.queue.paused is True
        assert items[0].status is Status.QUEUED  # paused → never started


async def test_space_on_queue_table_toggles_pause(tmp_path):
    app = YtaApp(downloader=FakeDownloader(),
                 config=Config(output_dir=str(tmp_path)),
                 state_path=tmp_path / "state.json")
    async with app.run_test() as pilot:
        app.query_one("#queue").focus()
        await pilot.press("space")
        assert app.queue.paused is True
        assert "PAUSED" in app.sub_title
        await pilot.press("space")
        assert app.queue.paused is False
        assert "PAUSED" not in app.sub_title


async def test_warns_at_startup_when_ffmpeg_missing(tmp_path, monkeypatch):
    monkeypatch.setattr("yta.app.which", lambda name: None)
    notes = []
    monkeypatch.setattr(YtaApp, "notify",
                        lambda self, message, **kw: notes.append(message))
    app = YtaApp(downloader=FakeDownloader(),
                 config=Config(output_dir=str(tmp_path)),
                 state_path=tmp_path / "state.json")
    async with app.run_test() as pilot:
        await pilot.pause()
    assert any("ffmpeg" in n for n in notes)


async def test_no_ffmpeg_warning_when_present(tmp_path, monkeypatch):
    monkeypatch.setattr("yta.app.which", lambda name: "/usr/bin/ffmpeg")
    notes = []
    monkeypatch.setattr(YtaApp, "notify",
                        lambda self, message, **kw: notes.append(message))
    app = YtaApp(downloader=FakeDownloader(),
                 config=Config(output_dir=str(tmp_path)),
                 state_path=tmp_path / "state.json")
    async with app.run_test() as pilot:
        await pilot.pause()
    assert notes == []


async def test_launching_app_does_not_save_config(tmp_path, monkeypatch):
    saves = []
    monkeypatch.setattr("yta.app.save_config",
                        lambda cfg, *a, **kw: saves.append(cfg))
    app = YtaApp(downloader=FakeDownloader(),
                 config=Config(output_dir=str(tmp_path)),
                 state_path=tmp_path / "state.json")
    async with app.run_test() as pilot:
        await pilot.pause()
    assert saves == []  # Select fires Changed on mount; must not persist


async def test_paste_url_adds_row_and_completes(tmp_path):
    app = YtaApp(downloader=FakeDownloader(),
                 config=Config(output_dir=str(tmp_path)),
                 state_path=tmp_path / "state.json")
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
