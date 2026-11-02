"""Evaluation datasets.

WikiText-2 (test split, raw) is the text llama.cpp's own perplexity documentation uses. The
copy comes from the ``ggml-org/ci`` dataset repository, maintained by the llama.cpp
authors, so measurements are comparable with the figures they publish.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

from edge_smith.engines.archive import extract_archive
from edge_smith.models.downloader import HubClient

WIKITEXT_REPO = "ggml-org/ci"
WIKITEXT_ARCHIVE = "wikitext-2-raw-v1.zip"
WIKITEXT_FILE = Path("wikitext-2-raw") / "wiki.test.raw"


class WikiTextDataset:
    """Prepare ``datasets/wikitext-2-raw/wiki.test.raw``.

    Args:
        datasets_dir: The ``datasets/`` directory.
        hub: Access to Hugging Face.
    """

    def __init__(self, datasets_dir: Path, hub: HubClient) -> None:
        """Store the location and the hub client."""
        self._dir = datasets_dir
        self._hub = hub

    @property
    def path(self) -> Path:
        """Location of the test text."""
        return self._dir / WIKITEXT_FILE

    def prepare(self) -> Path:
        """Download and extract the text once; later calls return the cached file."""
        if self.path.is_file():
            return self.path
        archive = self._hub.download_file(WIKITEXT_REPO, WIKITEXT_ARCHIVE, "dataset", self._dir)
        try:
            if not zipfile.is_zipfile(archive):
                raise zipfile.BadZipFile(f"{archive.name} is not a zip archive")
            extract_archive(archive, self._dir)
        finally:
            archive.unlink(missing_ok=True)
        return self.path
