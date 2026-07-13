import json

from yta.queue import DownloadItem, Status
from yta.state import (HISTORY_CAP, AppState, HistoryEntry, PendingItem,
                       load_state, record_finished, save_state)


def _entry(n=0):
    return HistoryEntry(title=f"t{n}", url=f"u{n}", audio_format="mp3",
                        output_dir="/out", status="done", error=None,
                        finished_at="2026-07-13T12:00:00+00:00")


def test_empty_state_when_file_missing(tmp_path):
    state = load_state(tmp_path / "nope.json")
    assert state == AppState()
    assert state.history == [] and state.pending == [] and not state.paused


def test_roundtrip(tmp_path):
    path = tmp_path / "sub" / "state.json"  # parent dir must be created
    state = AppState(
        history=[_entry(1)],
        pending=[PendingItem(url="u", audio_format="opus",
                             output_dir="/out", title=None)],
        paused=True,
    )
    save_state(state, path)
    assert load_state(path) == state


def test_corrupt_file_falls_back_to_empty(tmp_path):
    path = tmp_path / "state.json"
    path.write_text("{oops")
    assert load_state(path) == AppState()


def test_malformed_records_are_skipped(tmp_path):
    path = tmp_path / "state.json"
    good = {"title": "t", "url": "u", "audio_format": "mp3",
            "output_dir": "/o", "status": "done", "error": None,
            "finished_at": "2026-07-13T12:00:00+00:00"}
    path.write_text(json.dumps({
        "history": [{"title": "missing keys"}, good],
        "pending": [{"nope": 1}, {"url": "u2", "audio_format": "mp3",
                                  "output_dir": "/o", "title": None}],
        "paused": "not-a-bool",
    }))
    state = load_state(path)
    assert len(state.history) == 1 and state.history[0].url == "u"
    assert len(state.pending) == 1 and state.pending[0].url == "u2"
    assert state.paused is False


def test_record_finished_inserts_newest_first_and_caps():
    state = AppState()
    for n in range(HISTORY_CAP + 5):
        item = DownloadItem(id=n, url=f"u{n}", audio_format="mp3",
                            output_dir="/o", title=f"t{n}",
                            status=Status.DONE)
        record_finished(state, item)
    assert len(state.history) == HISTORY_CAP
    assert state.history[0].url == f"u{HISTORY_CAP + 4}"  # newest first
    assert state.history[0].finished_at  # timestamp stamped


def test_record_finished_error_item_falls_back_to_url_title():
    state = AppState()
    item = DownloadItem(id=1, url="u", audio_format="mp3", output_dir="/o",
                        title=None, status=Status.ERROR, error="boom")
    entry = record_finished(state, item)
    assert entry.status == "error"
    assert entry.error == "boom"
    assert entry.title == "u"
