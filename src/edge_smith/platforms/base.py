"""The operating-system abstraction used by the rest of edge-smith.

Only the platform adapters know how a given system restricts file permissions, blocks
programs in its firewall or reports its hardware. Everything else talks to the abstract
:class:`Platform`.
"""

from __future__ import annotations

import os
import stat
from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from edge_smith.errors import CommandError
from edge_smith.hardware.facts import HardwareFacts
from edge_smith.process import CommandRunner

#: Name shared by every firewall rule edge-smith creates, so they can be listed and removed.
FIREWALL_GROUP = "edge-smith"


class FirewallSupport(Enum):
    """How well the system firewall can block individual programs."""

    FULL = "full"  # inbound and outbound, per program (Windows)
    INBOUND = "inbound"  # inbound only (macOS application firewall)
    NONE = "none"  # no per-program rules (Linux: rely on loopback binding)


@dataclass(frozen=True)
class ListeningSocket:
    """A TCP socket in the LISTEN state."""

    address: str
    port: int
    process: str | None = None

    @property
    def is_loopback(self) -> bool:
        """True when only this machine can connect."""
        return self.address in {"127.0.0.1", "::1", "localhost"} or self.address.startswith("127.")


SocketSource = Callable[[], list[ListeningSocket]]


def psutil_listening_sockets() -> list[ListeningSocket]:
    """Return the listening TCP sockets of the machine, using psutil."""
    import psutil  # lazy: only the security audit needs it

    sockets = []
    for connection in psutil.net_connections(kind="tcp"):
        if connection.status != psutil.CONN_LISTEN or not connection.laddr:
            continue
        name = None
        if connection.pid:
            try:
                name = psutil.Process(connection.pid).name()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                name = None
        sockets.append(ListeningSocket(connection.laddr.ip, connection.laddr.port, name))
    return sockets


class Platform(ABC):
    """Operating-system specific operations.

    Args:
        runner: Runs external programs.
        environ: Environment variables; defaults to ``os.environ``.
        socket_source: Lists listening sockets; defaults to psutil.
    """

    name: str = "abstract"
    executable_suffix: str = ""
    firewall_support: FirewallSupport = FirewallSupport.NONE

    def __init__(
        self,
        runner: CommandRunner,
        environ: Mapping[str, str] | None = None,
        socket_source: SocketSource | None = None,
    ) -> None:
        """Store the collaborators."""
        self._runner = runner
        self._environ = os.environ if environ is None else environ
        self._socket_source = socket_source or psutil_listening_sockets

    # --- files -------------------------------------------------------------------------
    def restrict_to_owner(self, path: Path) -> None:
        """Make ``path`` readable and writable by its owner only (POSIX default)."""
        path.chmod(0o700 if path.is_dir() else 0o600)

    def is_owner_only(self, path: Path) -> bool:
        """Return True when no other user can read ``path`` (POSIX default)."""
        mode = stat.S_IMODE(path.stat().st_mode)
        return mode & (stat.S_IRWXG | stat.S_IRWXO) == 0

    # --- network -----------------------------------------------------------------------
    def listening_sockets(self) -> list[ListeningSocket]:
        """Return the TCP sockets currently listening on this machine."""
        return self._socket_source()

    def block_network(self, executables: Sequence[Path]) -> None:
        """Block network access of ``executables`` in the system firewall.

        Raises:
            CommandError: On systems without per-program firewall rules; there, servers
                must bind to 127.0.0.1, which the security audit verifies.
        """
        raise CommandError(
            f"{self.name} has no per-program firewall: keep servers on 127.0.0.1 "
            f"({len(executables)} binaries left unchanged)."
        )

    def unblock_network(self) -> None:
        """Remove every firewall rule created by :meth:`block_network` (none by default)."""
        return

    def firewall_rule_count(self) -> int | None:
        """Return the number of edge-smith firewall rules, or None when unsupported."""
        return None

    # --- hardware ----------------------------------------------------------------------
    @abstractmethod
    def probe_hardware(self) -> HardwareFacts:
        """Return what can be learned about the machine's hardware."""

    def executable(self, directory: Path, tool: str) -> Path:
        """Return the path of ``tool`` in ``directory`` with the system's suffix."""
        return directory / f"{tool}{self.executable_suffix}"
