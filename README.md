# PyWebArchive

**Create self-contained, offline-friendly HTML archives of web pages from Python.**

PyWebArchive uses [Playwright](https://playwright.dev/) to open and prepare a page, then uses the [SingleFile](https://github.com/gildas-lormeau/SingleFile) engine to embed page resources into one HTML document.

> **Status:** Early development. The first implementation focuses on URL capture, an asynchronous Python API, and a command-line interface.

## Features

- Capture a URL and return a self-contained HTML document.
- Save the result directly to an `.html` file.
- Use an asynchronous Python API.
- Control navigation timeout, wait strategy, post-load delay, and SingleFile options.
- Run from the command line.
- Keep browser automation and page archiving as separate layers.

## Requirements

- Python 3.10+
- Node.js 20+ and npm (automatically provisioned when missing)
- Chromium (downloaded automatically on first use)
- An internet connection for the first capture

## Installation

```bash
python -m pip install "git+https://github.com/Soebb/PyWebArchive.git"
```

**No separate setup command is required.** On the first capture, PyWebArchive automatically installs its pinned Node.js dependencies and Chromium into the user's cache directory. Later captures reuse that installation. This keeps Node packages and browser files outside the Python environment.

If Node.js 20+ and npm are already available, PyWebArchive reuses them. Otherwise, it downloads an official Node.js LTS binary (which includes npm) into the user's cache directory. No administrator access or PATH changes are required. The first capture then installs the pinned Node.js dependencies and Chromium. If you prefer to download everything before the first capture, you can optionally run `pywebarchive setup`.

## Quick start

### Python

```python
import asyncio
from pywebarchive import save_url, archive_url

async def main():
    # Get the generated HTML as a string.
    html = await save_url("https://example.com")

    # Or save the archive to a file.
    path = await archive_url("https://example.com", "example.html")
    print(f"Saved to: {path}")

asyncio.run(main())
```

### Command line

```bash
pywebarchive capture https://example.com --output example.html
```

Choose a navigation wait strategy:

```bash
pywebarchive capture https://example.com \
  --output example.html \
  --wait-until networkidle \
  --timeout 90000 \
  --wait-after-load 3000
```

Supported wait strategies are `commit`, `domcontentloaded`, `load`, and `networkidle`.

## Python API

### `save_url(url, ...)`

Capture a URL and return the generated HTML string.

```python
html = await save_url(
    "https://example.com",
    timeout=60_000,
    wait_until="networkidle",
    wait_after_load=2_000,
)
```

### `archive_url(url, output, ...)`

Capture a URL and write the HTML to the specified path. Parent directories are created automatically. Returns a `pathlib.Path`.

```python
path = await archive_url("https://example.com", "archives/example.html")
```

### SingleFile options

Pass additional options through the `options` dictionary:

```python
html = await save_url(
    "https://example.com",
    options={
        "removeScripts": False,
        "compressHTML": False,
    },
)
```

The default capture configuration favors a compact, static archive. SingleFile's supported options are documented in the [SingleFile project](https://github.com/gildas-lormeau/SingleFile).

## Architecture

```text
Python API / CLI
      |
      v
Python bridge (_bridge.py)
      |  JSON over stdin/stdout
      v
Node.js capture worker
      |
      +---- Playwright ---- Chromium
      |
      +---- SingleFile engine
                 |
                 v
       Self-contained HTML
```

- **Python layer:** public async API, path handling, validation, and CLI.
- **Node.js worker:** owns the browser lifecycle and the capture operation.
- **Playwright:** navigation, browser context, load waiting, and page preparation.
- **SingleFile:** extracts page content and embeds supported resources into the final HTML.

This separation keeps the public API Python-first while using the official SingleFile capture engine rather than reimplementing resource extraction.

## Important limitations

- A single HTML file cannot guarantee perfect offline reproduction of every website. Login-protected resources, DRM, browser-specific behavior, service workers, and some cross-origin or sandboxed frames may not be captured.
- Pages that continuously make network requests may not reach the `networkidle` state. Use `domcontentloaded` or `load` when appropriate.
- Capturing a page does not bypass authentication, paywalls, or other access controls.
- The generated archive is a snapshot; interactive server-backed features will generally not work offline.
- If Node.js 20+ and npm are unavailable, PyWebArchive downloads an official Node.js LTS binary for supported Windows, macOS, and Linux architectures. This requires an internet connection and a supported platform. Linux builds require a compatible glibc environment; Alpine/musl is not currently guaranteed.

## Development

```bash
git clone https://github.com/Soebb/PyWebArchive
cd PyWebArchive
python -m pip install -e .
python -m pytest
```

## License

PyWebArchive is distributed under the **GNU Affero General Public License v3.0 or later (AGPL-3.0-or-later)**. The SingleFile engine is also licensed under AGPL-3.0-or-later. See [LICENSE](LICENSE).

---

Created by [Soebb](https://github.com/Soebb).
