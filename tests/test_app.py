import sys

from yta.app import YtaApp, _is_wsl, folder_opener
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


def test_is_wsl_true_via_env(monkeypatch):
    monkeypatch.setenv("WSL_DISTRO_NAME", "Ubuntu")
    assert _is_wsl() is True


def test_is_wsl_via_proc_version(tmp_path, monkeypatch):
    monkeypatch.delenv("WSL_DISTRO_NAME", raising=False)
    wsl = tmp_path / "wsl"
    wsl.write_text("Linux version 6.6.87.2-microsoft-standard-WSL2")
    plain = tmp_path / "plain"
    plain.write_text("Linux version 6.8.0-generic")
    assert _is_wsl(wsl) is True
    assert _is_wsl(plain) is False


def test_folder_opener_wsl(monkeypatch):
    monkeypatch.setattr("yta.app._is_wsl", lambda: True)
    assert folder_opener() == ["explorer.exe", "."]


def test_folder_opener_linux_xdg(monkeypatch):
    monkeypatch.setattr("yta.app._is_wsl", lambda: False)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr("yta.app.which",
                        lambda name: "/usr/bin/xdg-open"
                        if name == "xdg-open" else None)
    assert folder_opener() == ["xdg-open", "."]


def test_folder_opener_none_available(monkeypatch):
    monkeypatch.setattr("yta.app._is_wsl", lambda: False)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr("yta.app.which", lambda name: None)
    assert folder_opener() is None


async def test_history_screen_lists_entries(tmp_path):
    state_path = tmp_path / "state.json"
    app = YtaApp(downloader=FakeDownloader(),
                 config=Config(output_dir=str(tmp_path)),
                 state_path=state_path)
    async with app.run_test() as pilot:
        app.query_one("#url").value = "https://youtu.be/abc"
        await pilot.press("enter")
        assert app.queue.wait_idle(2.0)
        await pilot.pause()
        app.query_one("#queue").focus()
        await pilot.press("h")
        await pilot.pause()
        from yta.app import HistoryScreen
        assert isinstance(app.screen, HistoryScreen)
        table = app.screen.query_one("#history-table")
        assert table.row_count == 1
        await pilot.press("escape")
        await pilot.pause()
        assert not isinstance(app.screen, HistoryScreen)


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
