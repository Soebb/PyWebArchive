"""Python interface for creating self-contained HTML web archives."""

from ._bridge import archive_url, save_url, setup_runtime

__all__ = ["archive_url", "save_url", "setup_runtime"]
__version__ = "0.1.0"
