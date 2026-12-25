"""Immutable Content Release Manifest, Active Pointer, Audit Ledger models & typed errors."""

from __future__ import annotations

import re
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from apps.forge_backend.game_data.schemas.entities import GAME_DATA_SCHEMA_VERSION

_SAFE_RELEASE_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{1,63}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class ReleaseError(RuntimeError):
    """Base error for content release lifecycle operations."""


class ReleaseNotFoundError(ReleaseError):
    """Raised when a target release snapshot does not exist."""


class ReleaseAlreadyExistsError(ReleaseError):
    """Raised when attempting to overwrite an immutable release ID."""


class ReleaseStateError(ReleaseError):
    """Raised when an invalid release lifecycle transition is attempted."""


class CorruptedReleaseError(ReleaseError):
    """Raised when a release snapshot fails SHA-256 or manifest integrity verification."""


class ReleaseConflictError(ReleaseError):
    """Raised when concurrent publish/rollback operations contend on the active pointer lock."""


class ReleaseStatus(StrEnum):
    DRAFT = "DRAFT"
    VALIDATED = "VALIDATED"
    APPROVED = "APPROVED"
    PUBLISHED = "PUBLISHED"
    REJECTED = "REJECTED"


ALLOWED_RELEASE_TRANSITIONS: dict[ReleaseStatus, frozenset[ReleaseStatus]] = {
    ReleaseStatus.DRAFT: frozenset({ReleaseStatus.VALIDATED, ReleaseStatus.REJECTED}),
    ReleaseStatus.VALIDATED: frozenset({ReleaseStatus.APPROVED, ReleaseStatus.REJECTED}),
    ReleaseStatus.APPROVED: frozenset({ReleaseStatus.PUBLISHED, ReleaseStatus.REJECTED}),
    ReleaseStatus.PUBLISHED: frozenset(),
    ReleaseStatus.REJECTED: frozenset(),
}


def validate_release_transition(current: ReleaseStatus, target: ReleaseStatus) -> None:
    allowed = ALLOWED_RELEASE_TRANSITIONS.get(current, frozenset())
    if target not in allowed:
        raise ReleaseStateError(
            f"Illegal release transition {current.value} -> {target.value}. "
            f"Allowed targets: {sorted(s.value for s in allowed)}."
        )


class ContentReleaseManifest(BaseModel):
    """Traceable, SHA-256-sealed manifest for an immutable game content snapshot."""

    model_config = ConfigDict(extra="forbid")

    release_id: str
    schema_version: str = Field(default=GAME_DATA_SCHEMA_VERSION)
    content_version: str = Field(..., min_length=1, max_length=64)
    created_at: str
    source_version: str = Field(..., min_length=1, max_length=128)
    parent_release_id: str | None = None
    entity_files: dict[str, str]
    file_sha256: dict[str, str]
    bundle_sha256: str
    validation_status: Literal["NOT_VALIDATED", "PASSED", "FAILED"] = "NOT_VALIDATED"
    validation_report_file: str | None = None
    validation_summary: dict[str, Any] = Field(default_factory=dict)
    release_status: ReleaseStatus = ReleaseStatus.DRAFT
    approved_by: str | None = None
    approved_at: str | None = None
    approval_reason: str | None = None
    published_at: str | None = None
    change_summary: str = Field(..., min_length=1, max_length=1000)
    entity_counts: dict[str, int] = Field(default_factory=dict)

    @field_validator("release_id")
    @classmethod
    def _validate_release_id(cls, value: str) -> str:
        if not _SAFE_RELEASE_ID_RE.match(value) or ".." in value:
            raise ValueError(
                f"Invalid release_id '{value}': must match {_SAFE_RELEASE_ID_RE.pattern} and contain no '..'."
            )
        return value

    @field_validator("bundle_sha256")
    @classmethod
    def _validate_bundle_hash(cls, value: str) -> str:
        if not _SHA256_RE.match(value):
            raise ValueError("bundle_sha256 must be a 64-char lowercase hex SHA-256 digest.")
        return value

    @field_validator("file_sha256")
    @classmethod
    def _validate_file_hashes(cls, mapping: dict[str, str]) -> dict[str, str]:
        for fname, digest in mapping.items():
            if not _SHA256_RE.match(digest):
                raise ValueError(f"Invalid SHA-256 digest for '{fname}': {digest!r}")
        return mapping


class ActiveReleasePointer(BaseModel):
    """Single atomic pointer identifying the currently active published release."""

    model_config = ConfigDict(extra="forbid")

    active_release_id: str
    content_version: str
    schema_version: str = Field(default=GAME_DATA_SCHEMA_VERSION)
    bundle_sha256: str
    manifest_sha256: str
    switched_at: str
    switched_by: str
    previous_release_id: str | None = None
    switch_reason: str = Field(..., min_length=1, max_length=500)
    switch_type: Literal["PUBLISH", "ROLLBACK"]

    @field_validator("active_release_id")
    @classmethod
    def _validate_active_release_id(cls, value: str) -> str:
        if not _SAFE_RELEASE_ID_RE.match(value) or ".." in value:
            raise ValueError(f"Invalid active_release_id '{value}'.")
        return value


class ReleaseAuditEntry(BaseModel):
    """Append-only audit record written to release_audit.jsonl."""

    model_config = ConfigDict(extra="forbid")

    event_id: str
    timestamp: str
    action: Literal[
        "CREATE_DRAFT",
        "VALIDATE",
        "APPROVE",
        "REJECT",
        "PUBLISH",
        "ROLLBACK",
        "SWITCH_FAILED",
    ]
    release_id: str
    actor: str
    from_release_id: str | None = None
    to_release_id: str | None = None
    status: str
    details: dict[str, Any] = Field(default_factory=dict)
