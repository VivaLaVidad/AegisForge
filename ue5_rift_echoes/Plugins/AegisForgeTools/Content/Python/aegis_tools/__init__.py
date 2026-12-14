"""AegisForge UE 5.9 ToolsetRegistry registration package."""

from __future__ import annotations

from toolset_registry.registration import Registration

from aegis_tools import forge_toolset

_registration = Registration([
    forge_toolset.AegisForgeToolset,
])
