"""Operating-system adapters and the factory that picks the right one."""

from __future__ import annotations

import platform as stdlib_platform

from edge_smith.platforms.base import Platform
from edge_smith.platforms.linux import LinuxPlatform
from edge_smith.platforms.macos import MacPlatform
from edge_smith.platforms.windows import WindowsPlatform
from edge_smith.process import CommandRunner, SubprocessRunner

_ADAPTERS: dict[str, type[Platform]] = {
    "windows": WindowsPlatform,
    "linux": LinuxPlatform,
    "darwin": MacPlatform,
}


def get_platform(system: str | None = None, runner: CommandRunner | None = None) -> Platform:
    """Return the adapter for ``system`` (default: the running system).

    Args:
        system: A value of :func:`platform.system`, e.g. ``"Windows"`` or ``"Darwin"``.
        runner: Runs external programs; defaults to :class:`SubprocessRunner`.
    """
    name = (system or stdlib_platform.system()).lower()
    adapter = _ADAPTERS.get(name, LinuxPlatform)  # other POSIX systems behave like Linux
    return adapter(runner or SubprocessRunner())


__all__ = ["Platform", "get_platform"]
