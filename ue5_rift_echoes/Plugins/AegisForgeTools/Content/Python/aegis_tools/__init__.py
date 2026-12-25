"""AegisForge UE 5.9 ToolsetRegistry registration package.

Guards the Unreal-only `toolset_registry` import so pure-Python submodules
(such as `aegis_tools.liaozhai_systems`) can be imported cleanly outside UE Editor.
"""

from __future__ import annotations

try:
    from toolset_registry.registration import Registration

    from aegis_tools import forge_toolset

    _registration = Registration([
        forge_toolset.AegisForgeToolset,
    ])
except ImportError:
    _registration = None
