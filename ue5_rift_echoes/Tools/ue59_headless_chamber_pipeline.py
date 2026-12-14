"""Standalone UE 5.9 headless pipeline runnable via UnrealEditor-Cmd.exe -ExecutePythonScript.

Example:
  "D:\\Epic Games\\UE_5.9\\Engine\\Binaries\\Win64\\UnrealEditor-Cmd.exe" ^
    "D:\\Workspace\\AegisForge\\ue5_rift_echoes\\RiftEchoes.uproject" ^
    -ExecutePythonScript="D:\\Workspace\\AegisForge\\ue5_rift_echoes\\Tools\\ue59_headless_chamber_pipeline.py --chamber CHM_CopperForge_01 --out D:\\Workspace\\AegisForge\\data\\ue59_scene_export.json" ^
    -unattended -nopause -nosplash -nullrhi -stdout -FullStdOutLogOutput -SCCProvider=None
"""

from __future__ import annotations

import argparse
import json
import os
import sys

import unreal


def main() -> None:
    parser = argparse.ArgumentParser(description="UE 5.9 AegisForge headless chamber pipeline")
    parser.add_argument("--chamber", default="CHM_CopperForge_01")
    parser.add_argument("--map", default="/Game/AegisForge/Maps/L_CopperForge_5x7")
    parser.add_argument("--out", default="")
    parser.add_argument("--verify-only", action="store_true")
    args, _unknown = parser.parse_known_args(sys.argv[1:])

    actor_sub = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    asset_sub = unreal.get_editor_subsystem(unreal.EditorAssetSubsystem)
    level_sub = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    ue_sub = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)

    summary = {
        "python_version": sys.version.split()[0],
        "engine_version": unreal.SystemLibrary.get_engine_version(),
        "chamber_id": args.chamber,
        "map_path": args.map,
        "subsystems_ready": all(x is not None for x in (actor_sub, asset_sub, level_sub, ue_sub)),
        "level_actor_count": len(actor_sub.get_all_level_actors()),
        "verify_only": bool(args.verify_only),
    }

    if not args.verify_only:
        from aegis_tools.forge_toolset import AegisForgeToolset

        build_receipt = json.loads(
            AegisForgeToolset.build_5x7_chamber_whitebox(
                chamber_id=args.chamber,
                save_level=True,
                target_map_path=args.map,
            )
        )
        graph_receipt = json.loads(
            AegisForgeToolset.export_chamber_semantic_graph(chamber_id=args.chamber)
        )
        summary["build_receipt"] = build_receipt
        summary["semantic_graph"] = graph_receipt

    if args.out:
        out_dir = os.path.dirname(args.out)
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(summary, fh, ensure_ascii=False, indent=2)

    unreal.log(f"[UE59HeadlessPipeline] {json.dumps(summary, ensure_ascii=False)}")


if __name__ == "__main__":
    main()
