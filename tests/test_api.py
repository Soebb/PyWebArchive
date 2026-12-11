import pytest

from pywebarchive._bridge import _validate_url


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com",
        "http://example.com/path?q=1",
    ],
)
def test_validate_url_accepts_http_urls(url):
    _validate_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "example.com",
        "file:///tmp/page.html",
        "ftp://example.com/file",
        "",
    ],
)
def test_validate_url_rejects_non_http_urls(url):
    with pytest.raises(ValueError):
        _validate_url(url)
