"""Headless Playwright Chromium Verification for AegisForge Brain Monitor (/monitor).

Low-token, isolated browser verification (aligns with microsoft/playwright-mcp Apache-2.0
security discipline: zero persistent MCP schema bloat, zero browser_run_code_unsafe).

Spawns local uvicorn on 127.0.0.1:8765, traverses all views + Compact/90s Demo Mode,
and programmatically asserts:
1. 0 Console Errors, 0 Page Errors, 0 HTTP 4xx/5xx, 0 Mock residuals.
2. No `H=--` placeholder (`H_norm` must be a live real float).
3. `Runs Breakdown` count sum strictly == 24 for `qwen37_plus_24`.
4. `640x900` Compact Mode top header has 0px overlap between `#human-playtest-badge` and `#dataset-selector`.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

REPO_ROOT = Path(__file__).resolve().parents[1]
PORT = 8765
BASE_URL = f"http://127.0.0.1:{PORT}"


def _wait_ready(url: str, timeout_sec: float = 30.0) -> None:
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status == 200:
                    return
        except Exception:
            time.sleep(0.4)
    raise RuntimeError(f"Server did not become ready at {url} within {timeout_sec}s")


def main() -> None:
    parser = argparse.ArgumentParser(description="Playwright headless Chromium audit for Brain Monitor.")
    parser.add_argument("--out-dir", default="artifacts/phase_d5", help="Output artifact directory (relative to repo root).")
    args = parser.parse_args()

    art_dir = (REPO_ROOT / args.out_dir).resolve()
    shot_dir = art_dir / "screenshots"
    art_dir.mkdir(parents=True, exist_ok=True)
    shot_dir.mkdir(parents=True, exist_ok=True)

    proc = subprocess.Popen(
        [
            sys.executable, "-m", "uvicorn",
            "apps.forge_backend.main:app",
            "--host", "127.0.0.1",
            "--port", str(PORT),
            "--lifespan", "off",
        ],
        cwd=str(REPO_ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        _wait_ready(f"{BASE_URL}/monitor")

        with urllib.request.urlopen(f"{BASE_URL}/api/telemetry/export/otel?limit=200", timeout=15) as resp:
            otel_status = resp.status
            otel_payload = json.loads(resp.read().decode("utf-8"))
        (art_dir / "otel_traces_export.json").write_text(
            json.dumps(otel_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        with urllib.request.urlopen(f"{BASE_URL}/api/telemetry/dashboard-summary?dataset=qwen37_plus_24", timeout=15) as resp:
            dash_api = json.loads(resp.read().decode("utf-8"))
        with urllib.request.urlopen(f"{BASE_URL}/api/telemetry/fun-metrics", timeout=15) as resp:
            fun_api = json.loads(resp.read().decode("utf-8"))
        with urllib.request.urlopen(f"{BASE_URL}/api/telemetry/designer-balance", timeout=15) as resp:
            bal_api = json.loads(resp.read().decode("utf-8"))
        with urllib.request.urlopen(f"{BASE_URL}/api/telemetry/gamebench", timeout=15) as resp:
            gb_api = json.loads(resp.read().decode("utf-8"))

        console_errors: list[str] = []
        page_errors: list[str] = []
        http_errors: list[dict] = []
        visited_views: list[dict] = []

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(viewport={"width": 1440, "height": 900})
            page = context.new_page()

            page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
            page.on("pageerror", lambda err: page_errors.append(str(err)))
            page.on(
                "response",
                lambda r: http_errors.append({"url": r.url, "status": r.status})
                if r.status >= 400 else None,
            )

            for _attempt in range(3):
                console_errors.clear()
                page_errors.clear()
                http_errors.clear()
                page.goto(f"{BASE_URL}/monitor", wait_until="networkidle", timeout=30000)
                page.wait_for_timeout(1200)
                tw_loaded = page.evaluate("() => Boolean(window.tailwind)")
                if tw_loaded and not console_errors and not page_errors:
                    break
                time.sleep(1.0)

            kpi_fun_text = page.locator("#kpi-fun").inner_text()
            kpi_fun_sub_text = page.locator("#kpi-fun-sub").inner_text()
            runs_sub_text = page.locator("#runs-breakdown-sub").inner_text()
            runs_sum = sum(int(v) for v in (dash_api.get("runs_breakdown") or {}).values())
            nav_fc_count_text = page.locator("#nav-fc-count").inner_text().strip()
            rejected_bar_width_px = page.evaluate("""() => {
                const el = document.querySelector('#chart-breakdown .bar-fill[data-key="REJECTED"]');
                return el ? Math.round(el.getBoundingClientRect().width * 100) / 100 : -1;
            }""")

            live_shot = shot_dir / "monitor_live_verified.png"
            page.screenshot(path=str(live_shot), full_page=False)

            balance_shot = shot_dir / "monitor_balance_heatmap.png"
            gates_shot = shot_dir / "monitor_quality_gates.png"
            page2_fun_text = ""
            gates_qa_cards_text = ""
            gates_d7_cards_text = ""
            gates_unit_tested_badges = 0
            ssim_case_id_max_lines = 1

            for view in ("brain", "balance", "gates", "releases", "evolution", "failures"):
                page.click(f'button.nav-btn[data-view="{view}"]')
                page.wait_for_timeout(450)
                if view == "balance":
                    page2_fun_text = page.locator("#fun-metrics-cards").inner_text()
                    page.screenshot(path=str(balance_shot), full_page=True)
                elif view == "gates":
                    gates_qa_cards_text = page.locator("#qa-gates-cards").inner_text()
                    gates_d7_cards_text = page.locator("#d7-gamebench-cards").inner_text()
                    gates_unit_tested_badges = page.locator("#gates-matrix").inner_text().count("0 live hits · unit-tested")
                    ssim_case_id_max_lines = page.evaluate("""() => {
                        const cells = Array.from(document.querySelectorAll('#ssim-fault-table tr td:first-child'));
                        if (!cells.length) return 0;
                        return Math.max(...cells.map(td => {
                            const r = document.createRange();
                            r.selectNodeContents(td);
                            return r.getClientRects().length;
                        }));
                    }""")
                    page.screenshot(path=str(gates_shot), full_page=True)
                elif view == "failures":
                    summaries = page.locator("#failure-cases-list details summary")
                    if summaries.count() >= 10:
                        summaries.nth(9).click()
                        page.wait_for_timeout(200)
                visible_text = page.locator(f"#view-{view}").inner_text()
                visited_views.append({
                    "view": view,
                    "visible": page.locator(f"#view-{view}").is_visible(),
                    "text_chars": len(visible_text.strip()),
                })

            page.click('button.nav-btn[data-view="brain"]')
            page.wait_for_timeout(300)
            page.set_viewport_size({"width": 640, "height": 900})
            page.click("#btn-compact")
            page.wait_for_timeout(450)
            compact_active = page.evaluate("() => document.body.classList.contains('compact-mode')")

            # Programmatic zero-overlap check on 640px Compact Mode header!
            header_geom = page.evaluate("""() => {
                const b = document.getElementById('human-playtest-badge').getBoundingClientRect();
                const s = document.getElementById('dataset-selector').getBoundingClientRect();
                const live = document.getElementById('source-badge').getBoundingClientRect();
                const ox = Math.max(0, Math.min(b.right, s.right) - Math.max(b.left, s.left));
                const oy = Math.max(0, Math.min(b.bottom, s.bottom) - Math.max(b.top, s.top));
                return {
                    badge_rect: {x: Math.round(b.x), y: Math.round(b.y), w: Math.round(b.width), h: Math.round(b.height)},
                    select_rect: {x: Math.round(s.x), y: Math.round(s.y), w: Math.round(s.width), h: Math.round(s.height)},
                    live_height: Math.round(live.height),
                    overlap_area_px: Math.round(ox * oy),
                    badge_visible: b.width > 50 && b.height > 12
                };
            }""")

            compact_shot = shot_dir / "monitor_demo_compact.png"
            page.screenshot(path=str(compact_shot), full_page=False)

            full_body_text = page.evaluate("() => document.body.innerText")
            kpi_and_balance_text = f"{kpi_fun_text}\n{kpi_fun_sub_text}\n{page2_fun_text}"
            mock_markers = [
                tok for tok in ("MOCK_DATA", "hardcoded mock", "is_mock=true", "Pending Eval")
                if tok.lower() in full_body_text.lower()
            ]
            if "H=--" in kpi_and_balance_text:
                mock_markers.append("H=--")
            browser.close()

        p1_fun = (fun_api.get("summary") or {}).get("fun_proxy_metrics") or {}
        p2_fun = ((bal_api.get("data") or {}).get("fun_metrics")) or {}
        cross_page_metrics_identical = (
            round(float(p1_fun.get("H_norm_shannon_entropy", -1)), 4) == round(float(p2_fun.get("H_norm_card_play_entropy", -2)), 4)
            and round(float(p1_fun.get("OrderGap_wuxing_sequence", -1)), 4) == round(float(p2_fun.get("OrderGap_wuxing_sword_sequence", -2)), 4)
            and round(float(p1_fun.get("CBR_clutch_comeback_rate", -1)), 4) == round(float(p2_fun.get("expert_cbr", -2)), 4)
            and round(float(p1_fun.get("SSR_synergy_spike_ratio", -1)), 4) == round(float(p2_fun.get("expert_ssr", -2)), 4)
            and str(p2_fun.get("expert_cbr")) in kpi_fun_sub_text
            and str(p2_fun.get("expert_cbr")) in page2_fun_text
        )

        audit = {
            "url": f"{BASE_URL}/monitor",
            "otel_export_status": otel_status,
            "otel_spans_exported": (otel_payload.get("export_summary") or {}).get("spans_exported", 0),
            "kpi_fun_text": kpi_fun_text,
            "kpi_fun_sub_text": kpi_fun_sub_text,
            "cross_page_metrics_identical": cross_page_metrics_identical,
            "rejected_zero_bar_width_px": rejected_bar_width_px,
            "failure_cases_badge_count": nav_fc_count_text,
            "gates_ue_60_of_60_visible": ("60/60 PASS" in gates_qa_cards_text),
            "gates_png_57_of_57_visible": ("57/57 PASS" in gates_qa_cards_text),
            "gates_gamebench_split_visible": ("LLM pass^3 75.0%" in gates_d7_cards_text and "Det 32/32" in gates_d7_cards_text),
            "gates_security_10_of_10_visible": ("10/10 BLOCKED" in gates_d7_cards_text),
            "gamebench_api_available": bool(gb_api.get("available")),
            "gates_zero_hit_unit_tested_badges": gates_unit_tested_badges,
            "ssim_case_id_max_lines": ssim_case_id_max_lines,
            "h_norm_present": ("H=--" not in kpi_fun_text and "H=0." in kpi_fun_text),
            "runs_breakdown_sub": runs_sub_text,
            "runs_breakdown_sum": runs_sum,
            "runs_breakdown_equals_24": (runs_sum == 24),
            "compact_header_geom": header_geom,
            "compact_header_zero_overlap": (
                header_geom["overlap_area_px"] == 0
                and header_geom["badge_visible"]
                and header_geom["live_height"] <= 28
            ),
            "console_errors": console_errors,
            "page_errors": page_errors,
            "http_errors": http_errors,
            "visited_views": visited_views,
            "compact_mode_toggled": compact_active,
            "mock_residuals_found": mock_markers,
            "screenshots": {
                "live": str(live_shot),
                "compact": str(compact_shot),
                "balance_heatmap": str(balance_shot),
                "quality_gates": str(gates_shot),
            },
            "all_checks_passed": (
                len(console_errors) == 0
                and len(page_errors) == 0
                and len(http_errors) == 0
                and compact_active
                and len(mock_markers) == 0
                and runs_sum == 24
                and cross_page_metrics_identical
                and rejected_bar_width_px == 0
                and nav_fc_count_text == "10"
                and ("60/60 PASS" in gates_qa_cards_text)
                and ("57/57 PASS" in gates_qa_cards_text)
                and ("LLM pass^3 75.0%" in gates_d7_cards_text and "Det 32/32" in gates_d7_cards_text)
                and ("10/10 BLOCKED" in gates_d7_cards_text)
                and bool(gb_api.get("available"))
                and gates_unit_tested_badges >= 1
                and ssim_case_id_max_lines <= 1
                and header_geom["overlap_area_px"] == 0
                and header_geom["badge_visible"]
                and header_geom["live_height"] <= 28
                and ("H=--" not in kpi_fun_text)
                and all(v["visible"] and v["text_chars"] > 40 for v in visited_views)
            ),
        }
        (art_dir / "playwright_monitor_audit.json").write_text(
            json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(json.dumps(audit, ensure_ascii=False, indent=2))
        if not audit["all_checks_passed"]:
            raise SystemExit(1)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    main()
