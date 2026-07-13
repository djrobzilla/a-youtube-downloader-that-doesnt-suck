import threading
import time

from yta.queue import DownloadFailed, DownloadQueue, PauseRequested, Status


class FakeDownloader:
    """Completes downloads inline; fails URLs listed in fail_urls."""

    def __init__(self, fail_urls=()):
        self.fail_urls = set(fail_urls)
        self.calls = []

    def fetch_title(self, url):
        return f"Title of {url}"

    def download(self, url, audio_format, output_dir, on_progress):
        self.calls.append((url, audio_format, output_dir))
        if url in self.fail_urls:
            raise DownloadFailed("Video unavailable")
        on_progress("downloading", 50.0)
        on_progress("converting", 100.0)


class BlockingDownloader:
    """Blocks every download until .release is set, to observe concurrency."""

    def __init__(self):
        self.release = threading.Event()
        self.started = []

    def fetch_title(self, url):
        return url

    def download(self, url, audio_format, output_dir, on_progress):
        self.started.append(url)
        assert self.release.wait(5.0), "test never released the downloader"


def test_add_creates_queued_item_capturing_settings():
    q = DownloadQueue(BlockingDownloader(), parallel=1)
    q.add("u1", "mp3", "/out", title="known")
    item = q.add("u2", "opus", "/other", title="second")
    assert (item.url, item.audio_format, item.output_dir) == ("u2", "opus", "/other")
    assert item.status is Status.QUEUED
    assert [i.url for i in q.items] == ["u1", "u2"]


def test_download_completes_to_done():
    d = FakeDownloader()
    q = DownloadQueue(d, parallel=2)
    q.add("u1", "mp3", "/out", title="t")
    assert q.wait_idle(2.0)
    item = q.items[0]
    assert item.status is Status.DONE
    assert item.progress == 100.0
    assert d.calls == [("u1", "mp3", "/out")]


def test_failure_records_short_reason_and_queue_continues():
    d = FakeDownloader(fail_urls={"bad"})
    q = DownloadQueue(d, parallel=1)
    q.add("bad", "mp3", "/out", title="t1")
    q.add("good", "mp3", "/out", title="t2")
    assert q.wait_idle(2.0)
    bad, good = q.items
    assert bad.status is Status.ERROR
    assert bad.error == "Video unavailable"
    assert good.status is Status.DONE


def test_unexpected_exception_becomes_item_error():
    class ExplodingDownloader(FakeDownloader):
        def download(self, url, audio_format, output_dir, on_progress):
            raise ValueError("boom")

    q = DownloadQueue(ExplodingDownloader(), parallel=1)
    q.add("u", "mp3", "/out", title="t")
    assert q.wait_idle(2.0)
    assert q.items[0].status is Status.ERROR
    assert "boom" in q.items[0].error


def test_parallel_limit_is_honored():
    d = BlockingDownloader()
    q = DownloadQueue(d, parallel=2)
    for n in range(3):
        q.add(f"u{n}", "mp3", "/out", title=str(n))
    deadline = time.time() + 2.0
    while len(d.started) < 2 and time.time() < deadline:
        time.sleep(0.01)
    time.sleep(0.1)  # give a wrong implementation time to over-start
    assert len(d.started) == 2
    statuses = [i.status for i in q.items]
    assert statuses.count(Status.QUEUED) == 1
    d.release.set()
    assert q.wait_idle(5.0)
    assert all(i.status is Status.DONE for i in q.items)


def test_title_fetched_in_background_when_unknown():
    q = DownloadQueue(FakeDownloader(), parallel=1)
    q.add("u1", "mp3", "/out")  # no title passed
    assert q.wait_idle(2.0)
    deadline = time.time() + 2.0
    while q.items[0].title is None and time.time() < deadline:
        time.sleep(0.01)
    assert q.items[0].title == "Title of u1"


def test_on_change_fires_for_every_transition():
    events = []
    q = DownloadQueue(FakeDownloader(), parallel=1,
                      on_change=lambda item: events.append(item.status))
    q.add("u1", "mp3", "/out", title="t")
    assert q.wait_idle(2.0)
    assert events[0] is Status.QUEUED
    assert events[-1] is Status.DONE
    assert Status.DOWNLOADING in events
    assert Status.CONVERTING in events


def test_retry_resets_failed_item_and_redownloads():
    d = FakeDownloader(fail_urls={"bad"})
    q = DownloadQueue(d, parallel=1)
    item = q.add("bad", "mp3", "/out", title="t")
    assert q.wait_idle(2.0)
    assert item.status is Status.ERROR
    d.fail_urls.clear()  # "network recovered"
    assert q.retry(item.id) is True
    assert q.wait_idle(2.0)
    assert item.status is Status.DONE
    assert item.error is None


def test_retry_ignores_non_failed_items():
    q = DownloadQueue(FakeDownloader(), parallel=1)
    item = q.add("u", "mp3", "/out", title="t")
    assert q.wait_idle(2.0)
    assert q.retry(item.id) is False
    assert q.retry(9999) is False


def test_remove_drops_finished_item():
    q = DownloadQueue(FakeDownloader(), parallel=1)
    item = q.add("u", "mp3", "/out", title="t")
    assert q.wait_idle(2.0)
    assert q.remove(item.id) is True
    assert q.items == []
    assert q.remove(item.id) is False


def test_remove_refuses_active_item():
    d = BlockingDownloader()
    q = DownloadQueue(d, parallel=1)
    item = q.add("u", "mp3", "/out", title="t")
    deadline = time.time() + 2.0
    while not d.started and time.time() < deadline:
        time.sleep(0.01)
    assert q.remove(item.id) is False
    d.release.set()
    assert q.wait_idle(5.0)


class LoopingDownloader:
    """Emits downloading ticks until told to finish (or interrupted)."""

    def __init__(self):
        self.entered = threading.Event()
        self.finish = threading.Event()

    def fetch_title(self, url):
        return url

    def download(self, url, audio_format, output_dir, on_progress):
        self.entered.set()
        for _ in range(1000):
            on_progress("downloading", 10.0)
            if self.finish.wait(0.01):
                break


def test_pause_prevents_new_starts_and_resume_starts_them():
    d = BlockingDownloader()
    q = DownloadQueue(d, parallel=1)
    q.pause()
    assert q.paused is True
    q.add("u1", "mp3", "/out", title="t")
    time.sleep(0.2)
    assert d.started == []
    assert q.items[0].status is Status.QUEUED
    q.resume()
    assert q.paused is False
    deadline = time.time() + 2.0
    while not d.started and time.time() < deadline:
        time.sleep(0.01)
    assert d.started == ["u1"]
    d.release.set()
    assert q.wait_idle(5.0)


def test_pause_interrupts_inflight_download_back_to_queued():
    d = LoopingDownloader()
    q = DownloadQueue(d, parallel=1)
    item = q.add("u", "mp3", "/out", title="t")
    assert d.entered.wait(2.0)
    q.pause()
    assert q.wait_idle(2.0)  # interrupted worker exits; nothing restarts
    assert item.status is Status.QUEUED
    assert item.error is None
    assert item.progress == 0.0


def test_resume_after_interrupt_redownloads_to_done():
    d = LoopingDownloader()
    q = DownloadQueue(d, parallel=1)
    item = q.add("u", "mp3", "/out", title="t")
    assert d.entered.wait(2.0)
    q.pause()
    assert q.wait_idle(2.0)
    d.finish.set()  # second attempt completes immediately
    q.resume()
    assert q.wait_idle(2.0)
    assert item.status is Status.DONE


def test_converting_phase_is_not_interrupted():
    class ConvertingDownloader:
        def __init__(self):
            self.entered = threading.Event()
            self.release = threading.Event()
            self.interrupted = False

        def fetch_title(self, url):
            return url

        def download(self, url, audio_format, output_dir, on_progress):
            on_progress("downloading", 100.0)
            on_progress("converting", 100.0)
            self.entered.set()
            self.release.wait(5.0)
            try:
                on_progress("converting", 100.0)  # paused: must NOT raise
            except PauseRequested:
                self.interrupted = True
                raise

    d = ConvertingDownloader()
    q = DownloadQueue(d, parallel=1)
    item = q.add("u", "mp3", "/out", title="t")
    assert d.entered.wait(2.0)
    q.pause()
    d.release.set()
    assert q.wait_idle(2.0)
    assert d.interrupted is False
    assert item.status is Status.DONE


def test_wait_idle_returns_true_when_paused_with_queued_items():
    q = DownloadQueue(BlockingDownloader(), parallel=1)
    q.pause()
    q.add("u", "mp3", "/out", title="t")
    assert q.wait_idle(0.5) is True


def test_set_parallel_starts_more_workers():
    d = BlockingDownloader()
    q = DownloadQueue(d, parallel=1)
    q.add("u1", "mp3", "/out", title="a")
    q.add("u2", "mp3", "/out", title="b")
    deadline = time.time() + 2.0
    while len(d.started) < 1 and time.time() < deadline:
        time.sleep(0.01)
    assert len(d.started) == 1
    q.set_parallel(2)
    deadline = time.time() + 2.0
    while len(d.started) < 2 and time.time() < deadline:
        time.sleep(0.01)
    assert len(d.started) == 2
    d.release.set()
    assert q.wait_idle(5.0)
