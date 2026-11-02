"""GitHub releases of llama.cpp: listing assets and downloading them over HTTPS."""

from __future__ import annotations

import json
import os
import shutil
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlparse

from edge_smith.errors import EngineError

_API = "https://api.github.com"
_ALLOWED_DOWNLOAD_HOSTS = frozenset({"github.com", "api.github.com"})


@dataclass(frozen=True)
class ReleaseAsset:
    """One downloadable file of a release.

    Attributes:
        name: File name, e.g. ``llama-b6990-bin-win-cuda-13.1-x64.zip``.
        url: HTTPS download URL.
        digest: ``sha256:<hex>`` published by GitHub, or None for old releases.
    """

    name: str
    url: str
    digest: str | None


@dataclass(frozen=True)
class Release:
    """A tagged release and its assets."""

    tag: str
    assets: tuple[ReleaseAsset, ...]


class ReleaseSource(Protocol):
    """Where releases come from (GitHub in production, a fake in tests)."""

    def get_release(self, repo: str, tag: str) -> Release:
        """Return release ``tag`` (or the latest one) of ``repo``."""
        ...

    def download(self, item: ReleaseAsset, destination: Path) -> None:
        """Download ``item`` to ``destination``."""
        ...


class GitHubReleaseSource:
    """Read releases from the GitHub REST API.

    A ``GITHUB_TOKEN`` environment variable, when present, raises the API rate limit; it is
    only ever sent to api.github.com.

    Args:
        environ: Environment variables; defaults to ``os.environ``.
        timeout: Network timeout in seconds.
    """

    def __init__(self, environ: Mapping[str, str] | None = None, timeout: float = 60) -> None:
        """Store the settings."""
        self._environ = os.environ if environ is None else environ
        self._timeout = timeout

    def get_release(self, repo: str, tag: str) -> Release:
        """Fetch release metadata.

        Raises:
            EngineError: When the release cannot be fetched.
        """
        path = "latest" if tag == "latest" else f"tags/{tag}"
        request = urllib.request.Request(  # noqa: S310 - fixed https URL
            f"{_API}/repos/{repo}/releases/{path}", headers=self._headers()
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:  # noqa: S310
                data: dict[str, Any] = json.load(response)
        except OSError as error:
            raise EngineError(f"Cannot read release {tag} of {repo}: {error}") from None
        assets = tuple(
            ReleaseAsset(item["name"], item["browser_download_url"], item.get("digest"))
            for item in data.get("assets", [])
        )
        return Release(tag=str(data["tag_name"]), assets=assets)

    def download(self, item: ReleaseAsset, destination: Path) -> None:
        """Stream an asset to disk; only HTTPS URLs on github.com are accepted.

        Raises:
            EngineError: When the URL is not trusted or the download fails.
        """
        url = urlparse(item.url)
        if url.scheme != "https" or url.hostname not in _ALLOWED_DOWNLOAD_HOSTS:
            raise EngineError(f"Refusing to download {item.name} from {item.url}")
        request = urllib.request.Request(item.url, headers={"User-Agent": "edge-smith"})  # noqa: S310
        try:
            with (
                urllib.request.urlopen(request, timeout=self._timeout) as response,  # noqa: S310
                destination.open("wb") as stream,
            ):
                shutil.copyfileobj(response, stream, length=1024 * 1024)
        except OSError as error:
            raise EngineError(f"Download of {item.name} failed: {error}") from None

    def _headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "edge-smith",
        }
        token = self._environ.get("GITHUB_TOKEN")
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers
