"""Tests for edge_smith.engines.installer: verified installation of llama.cpp releases."""

from __future__ import annotations

import hashlib
import io
import json
import tarfile
import zipfile
from datetime import date
from pathlib import Path

import pytest

from edge_smith.config import EngineCatalog, EngineSpec, SecurityPolicy
from edge_smith.engines.installer import EngineInstaller, InstallStatus
from edge_smith.engines.release import Release, ReleaseAsset
from edge_smith.errors import EngineError


def zip_bytes(members: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def tar_bytes(members: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def asset(name: str, data: bytes, digest: str | None = "auto") -> ReleaseAsset:
    value = f"sha256:{hashlib.sha256(data).hexdigest()}" if digest == "auto" else digest
    return ReleaseAsset(name=name, url=f"https://example.invalid/{name}", digest=value)


class FakeReleaseSource:
    def __init__(self, tag: str, files: dict[str, bytes], digests: dict[str, str | None]) -> None:
        self.files = files
        self.release = Release(
            tag=tag,
            assets=tuple(
                asset(name, data, digests.get(name, "auto")) for name, data in files.items()
            ),
        )
        self.downloads: list[str] = []

    def get_release(self, repo: str, tag: str) -> Release:
        return self.release

    def download(self, item: ReleaseAsset, destination: Path) -> None:
        self.downloads.append(item.name)
        destination.write_bytes(self.files[item.name])


CUDA = EngineSpec(
    "cuda",
    enabled=True,
    assets={"windows": (r"^llama-.*bin-win-cuda-13[\d.]*-x64\.zip$", r"^cudart-.*\.zip$")},
)
LINUX_CPU = EngineSpec("cpu", enabled=True, assets={"linux": (r"^llama-.*-ubuntu-x64\.tar\.gz$",)})
POLICY = SecurityPolicy(frozenset({"ggml-org"}), frozenset({".gguf"}), require_release_digest=True)


def make_installer(
    tmp_path: Path,
    source: FakeReleaseSource,
    system: str = "windows",
    engines: tuple[EngineSpec, ...] = (CUDA,),
) -> EngineInstaller:
    catalog = EngineCatalog("ggml-org/llama.cpp", "latest", {e.name: e for e in engines})
    return EngineInstaller(
        catalog=catalog,
        policy=POLICY,
        engines_dir=tmp_path / "engines",
        source=source,
        system=system,
        clock=lambda: date(2026, 11, 2),
    )


def windows_source(**digests: str | None) -> FakeReleaseSource:
    return FakeReleaseSource(
        "b6990",
        {
            "llama-b6990-bin-win-cuda-13.1-x64.zip": zip_bytes({"llama-bench.exe": b"MZ"}),
            "cudart-llama-bin-win-cuda-13.1-x64.zip": zip_bytes({"cudart64_13.dll": b"MZ"}),
            "llama-b6990-bin-win-vulkan-x64.zip": zip_bytes({"llama-bench.exe": b"MZ"}),
        },
        dict(digests),
    )


def test_install_downloads_verifies_extracts_and_records(tmp_path: Path) -> None:
    source = windows_source()

    report = make_installer(tmp_path, source).install()

    engine_dir = tmp_path / "engines" / "cuda"
    assert report["cuda"].status is InstallStatus.INSTALLED
    assert (engine_dir / "llama-bench.exe").is_file()
    assert (engine_dir / "cudart64_13.dll").is_file()
    assert "llama-b6990-bin-win-vulkan-x64.zip" not in source.downloads
    manifest = json.loads((tmp_path / "engines" / "manifest.json").read_text())
    assert manifest["engines"]["cuda"]["tag"] == "b6990"
    assert manifest["engines"]["cuda"]["installed"] == "2026-11-02"
    assert len(manifest["engines"]["cuda"]["sha256"]) == 2


def test_digest_mismatch_aborts_without_installing(tmp_path: Path) -> None:
    source = windows_source(**{"llama-b6990-bin-win-cuda-13.1-x64.zip": "sha256:" + "0" * 64})

    report = make_installer(tmp_path, source).install()

    assert report["cuda"].status is InstallStatus.FAILED
    assert "SHA-256 mismatch" in report["cuda"].message
    assert not (tmp_path / "engines" / "cuda").exists()


def test_missing_digest_is_refused_unless_explicitly_allowed(tmp_path: Path) -> None:
    source = windows_source(**{"llama-b6990-bin-win-cuda-13.1-x64.zip": None})

    refused = make_installer(tmp_path, source).install()
    allowed = make_installer(tmp_path, source).install(allow_unverified=True)

    assert refused["cuda"].status is InstallStatus.FAILED
    assert "digest" in refused["cuda"].message
    assert allowed["cuda"].status is InstallStatus.INSTALLED


def test_same_release_is_not_reinstalled_unless_forced(tmp_path: Path) -> None:
    source = windows_source()
    make_installer(tmp_path, source).install()
    source.downloads.clear()

    again = make_installer(tmp_path, source).install()
    forced = make_installer(tmp_path, source).install(force=True)

    assert again["cuda"].status is InstallStatus.UP_TO_DATE
    assert forced["cuda"].status is InstallStatus.INSTALLED
    assert len(source.downloads) == 2


def test_engines_without_assets_for_this_system_are_skipped(tmp_path: Path) -> None:
    report = make_installer(tmp_path, windows_source(), system="macos").install()

    assert report["cuda"].status is InstallStatus.UNSUPPORTED


def test_archive_members_escaping_the_target_are_refused(tmp_path: Path) -> None:
    source = windows_source()
    source.files["llama-b6990-bin-win-cuda-13.1-x64.zip"] = zip_bytes({"../evil.exe": b"MZ"})
    source.release = FakeReleaseSource("b6990", source.files, {}).release

    report = make_installer(tmp_path, source).install()

    assert report["cuda"].status is InstallStatus.FAILED
    assert not (tmp_path / "evil.exe").exists()


def test_tar_archives_are_supported(tmp_path: Path) -> None:
    source = FakeReleaseSource(
        "b6990",
        {"llama-b6990-bin-ubuntu-x64.tar.gz": tar_bytes({"build/bin/llama-bench": b"\x7fELF"})},
        {},
    )

    report = make_installer(tmp_path, source, system="linux", engines=(LINUX_CPU,)).install()

    assert report["cpu"].status is InstallStatus.INSTALLED
    assert (tmp_path / "engines" / "cpu" / "build" / "bin" / "llama-bench").is_file()


def test_an_ambiguous_asset_pattern_is_an_error(tmp_path: Path) -> None:
    loose = EngineSpec("loose", enabled=True, assets={"windows": (r"^llama-.*\.zip$",)})

    report = make_installer(tmp_path, windows_source(), engines=(loose,)).install()

    assert report["loose"].status is InstallStatus.FAILED
    assert "several" in report["loose"].message


def test_unknown_engine_names_are_rejected(tmp_path: Path) -> None:
    with pytest.raises(EngineError, match="nope"):
        make_installer(tmp_path, windows_source()).install(names=["nope"])
