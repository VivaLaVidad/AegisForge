"""CLI tool to record structured human playtest feedback into docs/playtest/playtest_sessions.json."""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PLAYTEST_FILE = REPO_ROOT / "docs" / "playtest" / "playtest_sessions.json"


def record_session(
    player_id: str,
    max_layer: int,
    game_feel_score: int,
    boss_clarity_score: int,
    would_replay: bool,
    notes: str = "",
) -> dict:
    if PLAYTEST_FILE.is_file():
        data = json.loads(PLAYTEST_FILE.read_text(encoding="utf-8"))
    else:
        data = {"schema_version": "playtest-v1", "sessions": []}
    entry = {
        "player_id": player_id,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "max_layer_reached": int(max_layer),
        "game_feel_score": max(1, min(5, int(game_feel_score))),
        "boss_clarity_score": max(1, min(5, int(boss_clarity_score))),
        "would_replay": bool(would_replay),
        "notes": notes,
    }
    data.setdefault("sessions", []).append(entry)
    PLAYTEST_FILE.parent.mkdir(parents=True, exist_ok=True)
    PLAYTEST_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return entry


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--player", required=True)
    ap.add_argument("--layer", type=int, required=True)
    ap.add_argument("--feel", type=int, required=True, help="1-5")
    ap.add_argument("--boss-clarity", type=int, required=True, help="1-5")
    ap.add_argument("--replay", action="store_true")
    ap.add_argument("--notes", default="")
    args = ap.parse_args()
    print(json.dumps(record_session(args.player, args.layer, args.feel, args.boss_clarity, args.replay, args.notes), ensure_ascii=False, indent=2))
