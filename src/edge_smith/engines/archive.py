"""Safe extraction of zip and tar archives.

Release archives are verified by digest before extraction, but extraction still refuses
any member that would land outside the target directory (absolute paths, ``..``, links),
so a malicious or broken archive can never overwrite files elsewhere.
"""

from __future__ import annotations

import tarfile
import zipfile
from pathlib import Path, PurePosixPath

from edge_smith.errors import EngineError


def _check_member(name: str, target: Path) -> Path:
    """Return the destination of an archive member, or raise when it escapes ``target``."""
    pure = PurePosixPath(name.replace("\\", "/"))
    if pure.is_absolute() or ".." in pure.parts or (pure.parts and ":" in pure.parts[0]):
        raise EngineError(f"Archive member escapes the target directory: {name}")
    destination = (target / pure).resolve()
    if not destination.is_relative_to(target.resolve()):
        raise EngineError(f"Archive member escapes the target directory: {name}")
    return destination


def _extract_zip(archive: Path, target: Path) -> None:
    with zipfile.ZipFile(archive) as bundle:
        for member in bundle.infolist():
            _check_member(member.filename, target)
        bundle.extractall(target)  # noqa: S202 - every member was checked above


def _extract_tar(archive: Path, target: Path) -> None:
    with tarfile.open(archive) as bundle:
        for member in bundle.getmembers():
            _check_member(member.name, target)
            if member.issym() or member.islnk():
                _check_member(str(PurePosixPath(member.name).parent / member.linkname), target)
            if member.isdev():
                raise EngineError(f"Archive contains a device file: {member.name}")
        bundle.extractall(target, filter="data")


def extract_archive(archive: Path, target: Path) -> None:
    """Extract a ``.zip``, ``.tar.gz`` or ``.tgz`` file into ``target``.

    Raises:
        EngineError: For unknown formats, corrupt archives or unsafe members.
    """
    target.mkdir(parents=True, exist_ok=True)
    name = archive.name.lower()
    try:
        if name.endswith(".zip"):
            _extract_zip(archive, target)
        elif name.endswith((".tar.gz", ".tgz", ".tar.xz", ".tar")):
            _extract_tar(archive, target)
        else:
            raise EngineError(f"Unsupported archive format: {archive.name}")
    except (zipfile.BadZipFile, tarfile.TarError) as error:
        raise EngineError(f"Corrupt archive {archive.name}: {error}") from None
