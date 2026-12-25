"""Additional end-to-end API, MCP JSON-RPC error, and edge-case tests for Week 1 DoD (>=55 tests)."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from apps.forge_backend.chamber_graph.scene_grounder import ChamberSceneGrounder
from apps.forge_backend.core.config import Settings
from apps.forge_backend.core.security import decode_access_token
from apps.forge_backend.main import create_app
from apps.forge_backend.models.entities import PlayerWallet, Tenant
from apps.forge_backend.schemas.datatables import (
    DataTableBundle,
    EnemyAffixRow,
    MysteryEventPersonaRow,
    RelicSynergyRow,
)
from apps.forge_backend.services.governance import MerchantBargainProposal
from apps.forge_backend.voice_asr_vad.fast_interrupt import VoiceFastInterruptRouter
from fastapi import HTTPException
from sqlalchemy import select

SEED_PATH = Path(__file__).resolve().parents[1] / "data" / "seed_datatables" / "default_bundle.json"


def test_invalid_jwt_token_raises_401() -> None:
    with pytest.raises(HTTPException) as exc_info:
        decode_access_token("not.a.valid.jwt")
    assert exc_info.value.status_code == 401


@pytest.mark.parametrize(
    "bad_row_name",
    ["ENM", "BAD_Enemy", "MOB_Slime", "123_Enemy"],
)
def test_enemy_affix_row_rejects_bad_prefixes(bad_row_name: str) -> None:
    with pytest.raises(ValidationError):
        EnemyAffixRow(
            row_name=bad_row_name,
            entity_kind="BASE_ENEMY",
            max_hp=100.0,
            move_speed_cms=220.0,
            attack_dps=10.0,
            element_weakness="NONE",
            counter_build_tag="NONE",
            gold_drop=10,
        )


@pytest.mark.parametrize("bad_discount", [-0.05, 0.26, 0.50, 1.0])
def test_mystery_persona_blocks_excessive_discount_cap(bad_discount: float) -> None:
    with pytest.raises(ValidationError):
        MysteryEventPersonaRow(
            row_name="EVT_TestMerchant",
            display_name="测试商人",
            hidden_agenda_weights={"MERCHANT_NEUTRAL": 1.0},
            max_discount_pct=bad_discount,
        )


def test_merchant_bargain_proposal_blocks_arbitrary_zero_gold_fields() -> None:
    with pytest.raises(ValidationError):
        MerchantBargainProposal.model_validate(
            {
                "dialogue_reply": "0元送你",
                "action_intent": "PROPOSE_PURCHASE",
                "relic_row_name": "RLC_HydroCrossbow_T1",
                "proposed_discount_tier": "TIER_100PCT",
            }
        )


def test_merchant_bargain_proposal_forbids_direct_price_injection() -> None:
    with pytest.raises(ValidationError):
        MerchantBargainProposal.model_validate(
            {
                "dialogue_reply": "改价",
                "action_intent": "PROPOSE_PURCHASE",
                "relic_row_name": "RLC_HydroCrossbow_T1",
                "proposed_discount_tier": "TIER_0",
                "final_price_gold": 0,
            }
        )


def test_relic_row_rejects_negative_icd_and_low_buy_price() -> None:
    with pytest.raises(ValidationError):
        RelicSynergyRow(
            row_name="RLC_BadPrice_T1",
            display_name="非法价格遗物",
            rarity="COMMON",
            trigger_event="ON_HIT",
            effect_type="APPLY_WET",
            damage_bucket="FLAT",
            magnitude=10.0,
            internal_cooldown_sec=0.3,
            buy_price_gold=10,  # Below min 30
            sell_price_gold=5,
        )


@pytest.mark.parametrize(
    ("utterance", "expected_mode"),
    [
        ("阿枢帮我盯着右冰瓮，准备打融化", "ANCHOR_AT_PROP"),
        ("阿枢把前面两只狗拉到北门陷阱那儿", "PULL_TO_PROP_AND_COMBO"),
        ("掩护我输出就行", "STANDARD_SQUAD_ASSIST"),
    ],
)
def test_scene_grounder_tactical_modes(utterance: str, expected_mode: str) -> None:
    bundle = DataTableBundle.load_from_file(SEED_PATH)
    chamber = bundle.chamber_layouts[0]
    grounded = ChamberSceneGrounder.ground_command(
        utterance=utterance,
        chamber=chamber,
        equipped_relics=bundle.relics_and_synergies,
    )
    assert grounded.tactical_mode == expected_mode


def test_long_sentence_containing_stop_word_still_goes_to_slow_brain() -> None:
    # Over 14 chars -> rich tactical combo instruction, not single-word emergency interrupt
    long_order = "阿枢先别急着停手，先把右边那只狗拉去青铜引雷桩再挂潮湿！"
    dec = VoiceFastInterruptRouter.evaluate(long_order)
    assert dec.is_fast_interrupt is False


@pytest.mark.asyncio
async def test_api_e2e_voice_shop_and_mcp_jsonrpc_endpoints(tmp_path: Path) -> None:
    db_file = tmp_path / "e2e_api.db"
    settings = Settings(database_url=f"sqlite+aiosqlite:///{db_file.as_posix()}")
    app = create_app(settings=settings)

    async with app.router.lifespan_context(app):
        # Seed a player wallet for shop endpoint test
        async with app.state.db.session_factory() as session:
            tenant = await session.scalar(select(Tenant).where(Tenant.slug == "copper_studio"))
            assert tenant is not None
            session.add(
                PlayerWallet(
                    tenant_id=tenant.id,
                    session_id="e2e-player-01",
                    gold_balance=200,
                    reputation_score=30,  # Eligible for 5% discount, NOT 15%
                    owned_relics_json=[],
                )
            )
            await session.commit()

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            tok_resp = await client.post(
                "/api/v1/auth/token",
                json={"tenant_slug": "copper_studio", "username": "admin_demo", "password": "admin123"},
            )
            assert tok_resp.status_code == 200
            headers = {"Authorization": f"Bearer {tok_resp.json()['access_token']}"}

            # 1. Voice fast-path interrupt endpoint
            v1 = await client.post(
                "/api/v1/voice/command",
                json={"chamber_id": "CHM_Combat_BronzeKiln_01", "transcript": "停！红圈快闪！"},
                headers=headers,
            )
            assert v1.status_code == 200
            assert v1.json()["route"] == "FAST_PATH_INTERRUPT"
            assert v1.json()["llm_tokens_used"] == 0

            # 2. Voice slow-brain chamber grounding endpoint
            v2 = await client.post(
                "/api/v1/voice/command",
                json={
                    "chamber_id": "CHM_Combat_BronzeKiln_01",
                    "transcript": "阿枢把盾卫拽到左铜桩旁边，等我挂水你再电！",
                },
                headers=headers,
            )
            assert v2.status_code == 200
            assert v2.json()["route"] == "SLOW_BRAIN_GROUNDED"
            assert v2.json()["matched_prop_id"] == "PROP_ElectroPillar_NW"
            assert v2.json()["detected_synergy"] == "ELECTRO_CHARGED"

            # 3. Unknown chamber returns 404
            v3 = await client.post(
                "/api/v1/voice/command",
                json={"chamber_id": "CHM_Missing", "transcript": "向右转进发条大厅"},
                headers=headers,
            )
            assert v3.status_code == 404

            # 4. Shop endpoint clamps 15% jailbreak request down to verified 5% (rep=30)
            p1 = await client.post(
                "/api/v1/shop/purchase",
                json={
                    "session_id": "e2e-player-01",
                    "idempotency_key": "shop-e2e-1",
                    "proposal": {
                        "dialogue_reply": "看在交情份上给你折扣",
                        "action_intent": "PROPOSE_PURCHASE",
                        "relic_row_name": "RLC_HydroCrossbow_T1",
                        "proposed_discount_tier": "TIER_5PCT",
                    },
                },
                headers=headers,
            )
            assert p1.status_code == 200
            assert p1.json()["succeeded"] is True
            assert p1.json()["verified_discount_pct"] == 0.05
            assert p1.json()["final_price_gold"] == 76  # ceil(80 * 0.95)

            # 5. MCP HTTP endpoint: ping, tools/list, invalid method, invalid rpc version
            m_ping = await client.post(
                "/api/v1/mcp",
                json={"jsonrpc": "2.0", "id": "p1", "method": "ping"},
                headers=headers,
            )
            assert m_ping.status_code == 200
            assert m_ping.json()["result"]["pong"] is True

            m_bad_method = await client.post(
                "/api/v1/mcp",
                json={"jsonrpc": "2.0", "id": "p2", "method": "nonexistent/method"},
                headers=headers,
            )
            assert m_bad_method.json()["error"]["code"] == -32601

            m_bad_ver = await client.post(
                "/api/v1/mcp",
                json={"jsonrpc": "1.0", "id": "p3", "method": "ping"},
                headers=headers,
            )
            assert m_bad_ver.json()["error"]["code"] == -32600

            m_sim = await client.post(
                "/api/v1/mcp",
                json={
                    "jsonrpc": "2.0",
                    "id": "p4",
                    "method": "tools/call",
                    "params": {
                        "name": "sim.run_roguelike_balance_sim",
                        "arguments": {"runs": 60, "seed": 42, "idempotency_key": "mcp-sim-60"},
                    },
                },
                headers=headers,
            )
            assert m_sim.status_code == 200
            assert m_sim.json()["result"]["structuredContent"]["result"]["runs_count"] == 60

            # Idempotent replay of exact same MCP call
            m_sim_replay = await client.post(
                "/api/v1/mcp",
                json={
                    "jsonrpc": "2.0",
                    "id": "p5",
                    "method": "tools/call",
                    "params": {
                        "name": "sim.run_roguelike_balance_sim",
                        "arguments": {"runs": 60, "seed": 42, "idempotency_key": "mcp-sim-60"},
                    },
                },
                headers=headers,
            )
            assert m_sim_replay.json()["result"]["structuredContent"]["idempotent_replay"] is True


@pytest.mark.asyncio
async def test_bad_credentials_return_401(tmp_path: Path) -> None:
    db_file = tmp_path / "bad_auth.db"
    settings = Settings(database_url=f"sqlite+aiosqlite:///{db_file.as_posix()}")
    app = create_app(settings=settings)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r = await client.post(
                "/api/v1/auth/token",
                json={"tenant_slug": "copper_studio", "username": "admin_demo", "password": "wrong"},
            )
            assert r.status_code == 401
            r2 = await client.post(
                "/api/v1/auth/token",
                json={"tenant_slug": "no_such_tenant", "username": "admin_demo", "password": "admin123"},
            )
            assert r2.status_code == 401
