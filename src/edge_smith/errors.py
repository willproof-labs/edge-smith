"""Exception hierarchy of edge-smith.

Every error raised on purpose by edge-smith derives from :class:`EdgeSmithError`, so the command
line can print a clean one-line message for expected problems and keep tracebacks for real
bugs.
"""

from __future__ import annotations


class EdgeSmithError(Exception):
    """Base class of every expected edge-smith error."""


class ProjectNotFoundError(EdgeSmithError):
    """No edge-smith project directory could be found."""


class ConfigError(EdgeSmithError):
    """A configuration file is missing, malformed or contains an invalid value."""


class IntegrityError(EdgeSmithError):
    """A file does not match the fingerprint it is supposed to have."""


class ForbiddenFormatError(EdgeSmithError):
    """A file type that may contain executable code was offered as a model."""


class UnlockedModelError(EdgeSmithError):
    """A model file has no fingerprint in the model lock file."""


class ModelNotFoundError(EdgeSmithError):
    """No downloaded model file matches a model reference."""


class AmbiguousModelError(EdgeSmithError):
    """Several model files match a reference that does not name a quantization."""


class UntrustedSourceError(EdgeSmithError):
    """A download was requested from a publisher that is not in the trusted list."""


class EngineError(EdgeSmithError):
    """A llama.cpp engine is missing, failed, or produced output that cannot be parsed."""


class PrivacyError(EdgeSmithError):
    """Content about to be published still contains private information."""


class CommandError(EdgeSmithError):
    """An external program failed."""


class ProgramError(EdgeSmithError):
    """A local program could not start, crashed, timed out or broke the line protocol."""
