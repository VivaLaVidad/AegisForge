"""Immutable versioned game content releases, atomic active pointer switching, and rollback."""

from apps.forge_backend.game_data.release.manifest import (
    ALLOWED_RELEASE_TRANSITIONS,
    ActiveReleasePointer,
    ContentReleaseManifest,
    CorruptedReleaseError,
    ReleaseAlreadyExistsError,
    ReleaseAuditEntry,
    ReleaseConflictError,
    ReleaseError,
    ReleaseNotFoundError,
    ReleaseStateError,
    ReleaseStatus,
    validate_release_transition,
)
from apps.forge_backend.game_data.release.release_manager import ContentReleaseManager

__all__ = [
    "ALLOWED_RELEASE_TRANSITIONS",
    "ActiveReleasePointer",
    "ContentReleaseManager",
    "ContentReleaseManifest",
    "CorruptedReleaseError",
    "ReleaseAlreadyExistsError",
    "ReleaseAuditEntry",
    "ReleaseConflictError",
    "ReleaseError",
    "ReleaseNotFoundError",
    "ReleaseStateError",
    "ReleaseStatus",
    "validate_release_transition",
]
