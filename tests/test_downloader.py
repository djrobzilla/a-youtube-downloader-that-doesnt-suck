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


def test_ansi_color_codes_are_stripped():
    msg = "\x1b[0;31mERROR:\x1b[0m [youtube] zzz: Video unavailable"
    assert _short_reason(msg) == "[youtube] zzz: Video unavailable"


from yt_dlp.utils import DownloadError as YtDlpError

from yta.downloader import _translate
from yta.queue import DownloadFailed, PauseRequested


def test_translate_plain_yt_dlp_error_to_download_failed():
    result = _translate(YtDlpError("ERROR: nope"))
    assert isinstance(result, DownloadFailed)
    assert str(result) == "nope"


def test_translate_unwraps_pause_requested_from_exc_info():
    pause = PauseRequested()
    exc = YtDlpError("interrupted", exc_info=(PauseRequested, pause, None))
    assert _translate(exc) is pause
