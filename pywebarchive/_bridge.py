"""Python-to-Node bridge for the Playwright + SingleFile capture worker."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

_PACKAGE_DIR = Path(__file__).resolve().parent
_NODE_SOURCE = _PACKAGE_DIR / "_node"
_READY_MARKER = ".pywebarchive-ready"


class PyWebArchiveError(RuntimeError):
    """Base exception for PyWebArchive errors."""


class RuntimeSetupError(PyWebArchiveError):
    """Raised when the external Node.js runtime is not ready."""


def _runtime_dir() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    else:
        base = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    return base / "pywebarchive" / "node"


def _check_node() -> tuple[str, str]:
    node = shutil.which("node")
    npm = shutil.which("npm")
    if not node or not npm:
        raise RuntimeSetupError(
            "Node.js 20+ and npm are required. Install them from https://nodejs.org/. "
            "PyWebArchive will install its own runtime automatically on the next run."
        )
    version = subprocess.run(
        [node, "--version"], capture_output=True, text=True, check=True
    ).stdout.strip().lstrip("v")
    try:
        major = int(version.split(".", 1)[0])
    except (ValueError, IndexError):
        major = 0
    if major < 20:
        raise RuntimeSetupError(
            f"Node.js 20 or newer is required (found {version}). Please upgrade Node.js."
        )
    return node, npm


def _runtime_is_ready(runtime: Path) -> bool:
    return (
        (runtime / _READY_MARKER).is_file()
        and (runtime / "capture.js").is_file()
        and (runtime / "node_modules" / "playwright").is_dir()
        and (runtime / "node_modules" / "single-file-cli").is_dir()
    )


def setup_runtime() -> Path:
    """Install Node.js dependencies and Chromium. Safe to call repeatedly."""
    _, npm = _check_node()
    runtime = _runtime_dir()
    runtime.mkdir(parents=True, exist_ok=True)

    package_source = _NODE_SOURCE / "package.json"
    worker_source = _NODE_SOURCE / "capture.js"
    if not package_source.is_file() or not worker_source.is_file():
        raise RuntimeSetupError("Packaged Node.js runtime files are missing.")

    package_target = runtime / "package.json"
    package_changed = (
        not package_target.is_file()
        or package_target.read_bytes() != package_source.read_bytes()
    )
    shutil.copy2(package_source, package_target)
    shutil.copy2(worker_source, runtime / "capture.js")

    dependencies_missing = not (runtime / "node_modules" / "playwright").is_dir()
    if package_changed or dependencies_missing:
        subprocess.run(
            [npm, "install", "--no-audit", "--no-fund"],
            cwd=runtime,
            check=True,
        )

    marker = runtime / _READY_MARKER
    if package_changed or dependencies_missing or not marker.is_file():
        npx = shutil.which("npx")
        if not npx:
            raise RuntimeSetupError("npm's npx command was not found.")
        subprocess.run(
            [npx, "playwright", "install", "chromium"],
            cwd=runtime,
            check=True,
        )
        marker.write_text("ready\n", encoding="utf-8")

    return runtime


def _validate_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("url must be an absolute http:// or https:// URL")


async def _ensure_runtime() -> Path:
    runtime = _runtime_dir()
    if _runtime_is_ready(runtime):
        return runtime

    # Downloading npm packages and Chromium can take time; do not block the
    # caller's asyncio event loop while first-time setup is running.
    try:
        return await asyncio.to_thread(setup_runtime)
    except subprocess.CalledProcessError as exc:
        raise RuntimeSetupError(
            "Automatic runtime setup failed. Check your internet connection and "
            "Node.js installation, then retry."
        ) from exc


async def _capture(
    url: str,
    *,
    timeout: int,
    wait_until: str,
    wait_after_load: int,
    options: dict[str, Any] | None,
) -> dict[str, str]:
    _validate_url(url)
    if timeout <= 0:
        raise ValueError("timeout must be greater than zero")
    if wait_after_load < 0:
        raise ValueError("wait_after_load cannot be negative")
    if wait_until not in {"commit", "domcontentloaded", "load", "networkidle"}:
        raise ValueError(
            "wait_until must be one of: commit, domcontentloaded, load, networkidle"
        )

    runtime = await _ensure_runtime()
    node = shutil.which("node")
    if not node:
        raise RuntimeSetupError("Node.js was not found after runtime setup.")

    request = {
        "url": url,
        "timeout": timeout,
        "waitUntil": wait_until,
        "waitAfterLoad": wait_after_load,
        "options": options or {},
    }
    process = await asyncio.create_subprocess_exec(
        node,
        str(runtime / "capture.js"),
        cwd=runtime,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await asyncio.wait_for(
            process.communicate(json.dumps(request).encode("utf-8")),
            timeout=(timeout / 1000) + (wait_after_load / 1000) + 45,
        )
    except asyncio.TimeoutError:
        process.kill()
        await process.wait()
        raise PyWebArchiveError("The capture worker exceeded its overall timeout.")

    if process.returncode != 0:
        detail = stderr.decode("utf-8", errors="replace").strip()
        try:
            error_payload = json.loads(stdout.decode("utf-8"))
            detail = error_payload.get("error", detail)
        except (json.JSONDecodeError, AttributeError):
            pass
        raise PyWebArchiveError(detail or "The capture worker failed.")

    try:
        result = json.loads(stdout.decode("utf-8"))
    except json.JSONDecodeError as exc:
        detail = stderr.decode("utf-8", errors="replace").strip()
        raise PyWebArchiveError(
            f"The capture worker returned invalid data. {detail}"
        ) from exc

    if not isinstance(result, dict) or not isinstance(result.get("content"), str):
        raise PyWebArchiveError("The capture worker did not return HTML content.")
    return result


async def save_url(
    url: str,
    *,
    timeout: int = 60_000,
    wait_until: str = "networkidle",
    wait_after_load: int = 2_000,
    options: dict[str, Any] | None = None,
) -> str:
    """Capture a web page and return its self-contained HTML document.

    The first call automatically installs the required Node.js packages and
    Chromium in the user's cache directory.

    Args:
        url: Absolute HTTP or HTTPS URL to capture.
        timeout: Navigation timeout in milliseconds.
        wait_until: Playwright navigation state to wait for.
        wait_after_load: Additional delay after navigation, in milliseconds.
        options: Additional options passed to SingleFile.
    """
    result = await _capture(
        url,
        timeout=timeout,
        wait_until=wait_until,
        wait_after_load=wait_after_load,
        options=options,
    )
    return result["content"]


async def archive_url(
    url: str,
    output: str | os.PathLike[str],
    *,
    timeout: int = 60_000,
    wait_until: str = "networkidle",
    wait_after_load: int = 2_000,
    options: dict[str, Any] | None = None,
) -> Path:
    """Capture a web page and write its HTML archive to disk."""
    html = await save_url(
        url,
        timeout=timeout,
        wait_until=wait_until,
        wait_after_load=wait_after_load,
        options=options,
    )
    destination = Path(output).expanduser()
    destination.parent.mkdir(parents=True, exist_ok=True)
    await asyncio.to_thread(destination.write_text, html, encoding="utf-8")
    return destination
