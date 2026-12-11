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


def test_runtime_is_not_ready_until_setup_marker_and_dependencies_exist(tmp_path):
    from pywebarchive._bridge import _READY_MARKER, _runtime_is_ready

    runtime = tmp_path / "node"
    runtime.mkdir()
    (runtime / "capture.js").write_text("", encoding="utf-8")
    (runtime / "node-runtime" / "bin").mkdir(parents=True)
    (runtime / "node-runtime" / "bin" / "node").write_text("", encoding="utf-8")
    npm_cli = runtime / "node-runtime" / "lib" / "node_modules" / "npm" / "bin"
    npm_cli.mkdir(parents=True)
    (npm_cli / "npm-cli.js").write_text("", encoding="utf-8")
    (runtime / "node_modules" / "playwright").mkdir(parents=True)
    (runtime / "node_modules" / "single-file-cli").mkdir(parents=True)

    assert not _runtime_is_ready(runtime)

    (runtime / _READY_MARKER).write_text("ready\\n", encoding="utf-8")
    assert _runtime_is_ready(runtime)
