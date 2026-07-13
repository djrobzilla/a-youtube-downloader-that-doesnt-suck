import pytest

from yta.queue import is_playlist_url


@pytest.mark.parametrize("url", [
    "https://www.youtube.com/playlist?list=PLxyz",
    "https://www.youtube.com/watch?v=abc123&list=PLxyz",
    "https://youtube.com/watch?list=PLxyz&v=abc123",
])
def test_playlist_urls_detected(url):
    assert is_playlist_url(url) is True


@pytest.mark.parametrize("url", [
    "https://www.youtube.com/watch?v=abc123",
    "https://youtu.be/abc123",
    "https://www.youtube.com/watch?v=playlist",  # 'list' only as substring
])
def test_plain_video_urls_not_detected(url):
    assert is_playlist_url(url) is False
