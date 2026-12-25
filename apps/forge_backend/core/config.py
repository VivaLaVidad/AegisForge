"""Application settings for AegisForge V2."""

from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="AEGIS_",
        env_file=".env",
        extra="ignore",
    )

    env: str = "dev"
    art_style_preset: str = "handcrafted_clockwork_diorama"
    api_host: str = "127.0.0.1"
    api_port: int = 8080  # Isolated from UE 5.9 Native MCP (:8000) and Remote Control (:30010)
    database_url: str = f"sqlite+aiosqlite:///{(Path(__file__).resolve().parents[3] / 'data' / 'aegisforge_dev.db').as_posix()}"
    jwt_secret: str = "aegisforge-dev-local-secret-change-in-prod-2026"
    jwt_expire_minutes: int = 240
    compute_mode: str = "A"
    ue5_adapter_mode: str = "mock"
    ue5_bridge_url: str = "http://127.0.0.1:30010"
    ue59_mcp_url: str = "http://127.0.0.1:8000/mcp"
    ue59_remote_control_url: str = "http://127.0.0.1:30010"
    sandbox_mode: bool = True
    seed_bundle_path: str = str(
        Path(__file__).resolve().parents[3] / "data" / "seed_datatables" / "default_bundle.json"
    )
    tabletop_art_dir: str = str(
        Path(__file__).resolve().parents[3] / "ue5_rift_echoes" / "RawAssets" / "TabletopArt"
    )
    forged_history_path: str = str(
        Path(__file__).resolve().parents[3] / "ue5_rift_echoes" / "RawAssets" / "forged_cards_history.json"
    )
    copilot_checkpoint_db_path: str = str(
        Path(__file__).resolve().parents[3] / "data" / "copilot_checkpoints.db"
    )
    copilot_default_approval_ttl_seconds: int = 600


def get_settings() -> Settings:
    return Settings()
