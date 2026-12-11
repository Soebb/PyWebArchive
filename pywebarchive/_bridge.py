"""Python-to-Node bridge for the Playwright + SingleFile capture worker."""

from __future__ import annotations

import asyncio
import json
import os
import platform
import shutil
import subprocess
import tarfile
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import urlparse

_PACKAGE_DIR = Path(__file__).resolve().parent
_NODE_SOURCE = _PACKAGE_DIR / "_node"
_READY_MARKER = ".pywebarchive-ready"
_NODE_INDEX_URL = "https://nodejs.org/dist/index.json"
_NODE_DIST_BASE = "https://nodejs.org/dist"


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


def _node_executable(runtime: Path) -> Path:
    return runtime / "node-runtime" / ("node.exe" if os.name == "nt" else "bin/node")


def _npm_cli(runtime: Path) -> Path:
    npm_root = "node_modules" if os.name == "nt" else "lib/node_modules"
    return runtime / "node-runtime" / npm_root / "npm" / "bin" / "npm-cli.js"


def _system_node() -> str | None:
    node = shutil.which("node")
    if not node:
        return None
    try:
        result = subprocess.run(
            [node, "--version"], capture_output=True, text=True, check=True, timeout=10
        )
        version = result.stdout.strip().lstrip("v")
        major = int(version.split(".", 1)[0])
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None
    return node if major >= 20 else None


def _platform_distribution() -> tuple[str, str]:
    system = platform.system().lower()
    machine = platform.machine().lower()

    if system == "windows":
        os_name = "win"
        extension = ".zip"
        arch = {"amd64": "x64", "x86_64": "x64", "arm64": "arm64"}.get(machine)
    elif system == "darwin":
        os_name = "darwin"
        extension = ".tar.gz"
        arch = {"x86_64": "x64", "amd64": "x64", "arm64": "arm64"}.get(machine)
    elif system == "linux":
        os_name = "linux"
        extension = ".tar.xz"
        arch = {
            "x86_64": "x64",
            "amd64": "x64",
            "aarch64": "arm64",
            "arm64": "arm64",
            "armv7l": "armv7l",
        }.get(machine)
    else:
        raise RuntimeSetupError(
            f"Automatic Node.js installation is not supported on {platform.system()}."
        )

    if not arch:
        raise RuntimeSetupError(
            f"Automatic Node.js installation does not support architecture {machine!r}."
        )
    return f"{os_name}-{arch}", extension


def _download_file(url: str, destination: Path) -> None:
    request = urllib.request.Request(
        url, headers={"User-Agent": "PyWebArchive/0.1.0"}
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        with destination.open("wb") as output:
            shutil.copyfileobj(response, output)


def _latest_lts_version() -> str:
    request = urllib.request.Request(
        _NODE_INDEX_URL, headers={"User-Agent": "PyWebArchive/0.1.0"}
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        releases = json.load(response)
    for release in releases:
        version = str(release.get("version", "")).lstrip("v")
        if release.get("lts") and int(version.split(".", 1)[0]) >= 20:
            return version
    raise RuntimeSetupError("Could not find a supported Node.js LTS release.")


def _safe_extract_zip(archive: Path, destination: Path) -> None:
    with zipfile.ZipFile(archive) as bundle:
        for member in bundle.infolist():
            target = (destination / member.filename).resolve()
            if not target.is_relative_to(destination.resolve()):
                raise RuntimeSetupError("Unsafe path in the Node.js archive.")
        bundle.extractall(destination)


def _safe_extract_tar(archive: Path, destination: Path) -> None:
    with tarfile.open(archive, "r:*") as bundle:
        root = destination.resolve()
        for member in bundle.getmembers():
            target = (destination / member.name).resolve()
            if not target.is_relative_to(root):
                raise RuntimeSetupError("Unsafe path in the Node.js archive.")
            if member.issym() or member.islnk():
                link_target = (target.parent / member.linkname).resolve()
                if not link_target.is_relative_to(root):
                    raise RuntimeSetupError("Unsafe link in the Node.js archive.")
        bundle.extractall(destination)


def _install_node(runtime: Path) -> Path:
    distribution, extension = _platform_distribution()
    version = _latest_lts_version()
    archive_name = f"node-v{version}-{distribution}{extension}"
    url = f"{_NODE_DIST_BASE}/v{version}/{archive_name}"
    runtime.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="pywebarchive-node-") as temp_name:
        temp = Path(temp_name)
        archive = temp / archive_name
        extracted = temp / "extracted"
        extracted.mkdir()
        _download_file(url, archive)
        if extension == ".zip":
            _safe_extract_zip(archive, extracted)
        else:
            _safe_extract_tar(archive, extracted)

        source = extracted / f"node-v{version}-{distribution}"
        if not source.is_dir():
            raise RuntimeSetupError("The downloaded Node.js archive has an unexpected layout.")
        target = runtime / "node-runtime"
        if target.exists():
            shutil.rmtree(target)
        shutil.move(str(source), str(target))

    node = _node_executable(runtime)
    if not node.is_file():
        raise RuntimeSetupError("The downloaded Node.js executable was not found.")
    if os.name != "nt":
        node.chmod(node.stat().st_mode | 0o111)
    return node


def _resolve_node(runtime: Path, *, install: bool = True) -> tuple[str, Path]:
    system_node = _system_node()
    if system_node:
        # A system Node.js 20+ installation is preferred.
        npm = shutil.which("npm")
        if npm:
            npm_path = Path(npm)
            if os.name == "nt":
                candidates = (
                    Path(system_node).resolve().parent
                    / "node_modules" / "npm" / "bin" / "npm-cli.js",
                    npm_path.resolve().parent
                    / "node_modules" / "npm" / "bin" / "npm-cli.js",
                )
                for candidate in candidates:
                    if candidate.is_file():
                        return system_node, candidate
            return system_node, npm_path

    managed_node = _node_executable(runtime)
    if not managed_node.is_file() and install:
        managed_node = _install_node(runtime)
    if not managed_node.is_file():
        raise RuntimeSetupError("Node.js 20+ is not installed and could not be located.")
    npm_cli = _npm_cli(runtime)
    if not npm_cli.is_file():
        raise RuntimeSetupError("The bundled npm installation is missing.")
    return str(managed_node), npm_cli


def _runtime_is_ready(runtime: Path) -> bool:
    node = _node_executable(runtime)
    return (
        (runtime / _READY_MARKER).is_file()
        and (runtime / "capture.js").is_file()
        and (
            (_system_node() is not None and shutil.which("npm") is not None)
            or (node.is_file() and _npm_cli(runtime).is_file())
        )
        and (runtime / "node_modules" / "playwright").is_dir()
        and (runtime / "node_modules" / "single-file-cli").is_dir()
    )


def setup_runtime() -> Path:
    """Install a suitable Node.js runtime, dependencies, and Chromium."""
    runtime = _runtime_dir()
    runtime.mkdir(parents=True, exist_ok=True)

    package_source = _NODE_SOURCE / "package.json"
    worker_source = _NODE_SOURCE / "capture.js"
    if not package_source.is_file() or not worker_source.is_file():
        raise RuntimeSetupError("Packaged Node.js runtime files are missing.")

    node, npm_cli = _resolve_node(runtime)
    package_target = runtime / "package.json"
    package_changed = (
        not package_target.is_file()
        or package_target.read_bytes() != package_source.read_bytes()
    )
    shutil.copy2(package_source, package_target)
    shutil.copy2(worker_source, runtime / "capture.js")

    dependencies_missing = (
        not (runtime / "node_modules" / "playwright").is_dir()
        or not (runtime / "node_modules" / "single-file-cli").is_dir()
    )
    if package_changed or dependencies_missing:
        npm_command = (
            [node, str(npm_cli)] if npm_cli.suffix == ".js" else [str(npm_cli)]
        )
        subprocess.run(
            [*npm_command, "install", "--no-audit", "--no-fund"],
            cwd=runtime,
            check=True,
        )

    marker = runtime / _READY_MARKER
    if package_changed or dependencies_missing or not marker.is_file():
        playwright_cli = runtime / "node_modules" / "playwright" / "cli.js"
        subprocess.run(
            [node, str(playwright_cli), "install", "chromium"],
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

    # Runtime download and browser installation must not block the asyncio loop.
    try:
        return await asyncio.to_thread(setup_runtime)
    except (subprocess.CalledProcessError, OSError, urllib.error.URLError) as exc:
        raise RuntimeSetupError(
            "Automatic runtime setup failed. Check your internet connection and "
            "retry. If your system blocks downloads from nodejs.org, install Node.js "
            "20+ manually and run the capture again."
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
    node, _ = _resolve_node(runtime, install=False)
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

    The first call automatically provisions Node.js (when needed), npm packages,
    and Chromium in the user's cache directory.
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
