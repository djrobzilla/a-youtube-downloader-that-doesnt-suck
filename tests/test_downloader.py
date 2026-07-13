from yta.downloader import _short_reason


def test_strips_error_prefix_and_keeps_first_line():
    msg = "ERROR: [youtube] abc123: Video unavailable\nTraceback details..."
    assert _short_reason(msg) == "[youtube] abc123: Video unavailable"


def test_truncates_long_reasons_to_limit():
    reason = _short_reason("x" * 200, limit=80)
    assert len(reason) == 80
    assert reason.endswith("…")


def test_empty_message_gets_generic_reason():
    assert _short_reason("") == "download failed"
