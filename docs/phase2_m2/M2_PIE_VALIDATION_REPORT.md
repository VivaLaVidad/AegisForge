# M2 UE5.9 实机自动化与 PIE 验证报告 (`M2_PIE_VALIDATION_REPORT.md`)

> **严格实证纪律**：本报告明确区分 **真实 UE 5.9 引擎无头自动化实测（`UnrealEditor-Cmd.exe`，`PASS`）** 与 **交互式图形视口 PIE 人工截图验证（`NOT_RUN`）**，绝不使用无头日志或静态资产图冒充交互式 PIE 截图。

---

## 1. 真实 UE 5.9 引擎自动化验证：`PASS`

### 1.1 真实命令行与退出码
```powershell
$env:M2_UE59_EVIDENCE_OUT='C:\Users\29771\.gemini\antigravity\brain\462a5335-25ff-4371-9f6a-bbb0a6c38998\scratch\m2_ue59_verify_result.json'
& 'D:\Epic Games\UE_5.9\Engine\Binaries\Win64\UnrealEditor-Cmd.exe' `
  'D:\Workspace\AegisForge\ue5_rift_echoes\RiftEchoes.uproject' `
  -ExecutePythonScript='D:\Workspace\AegisForge\ue5_rift_echoes\Tools\m2_ue59_runtime_verify.py' `
  -unattended -nop4 -nosplash -NullRHI -stdout -FullStdOutLogOutput
```

- **引擎版本**：`5.9.0-61469031+++UE5+Release-5.9`（AMD Ryzen 7 6800H, Windows 11 22H2）
- **嵌入式 Python 版本**：`3.13.17`（原生 UE 5.9 PythonScriptPlugin，非外部 Python 3.12）
- **退出码**：**`0`**（总耗时 `23s`，正常退出 `LogExit: Exiting.`）

### 1.2 真实 UE 5.9 Output Log 摘录（逐字实录）
```text
[2026.12.16-16.20.42:047][  0]LogPython: [AegisForgeRelease] Loaded M1 Active Release: {"ok": true, "error_code": "OK", "error_message": "", "failed_file": null, "failed_entity_id": null, "active_release_id": "rel_m1_copy_aligned_v1", "content_version": "1.0.1-copy-aligned", "schema_version": "liaozhai-game-data-v1", "manifest_sha256": "8f58cb6b181531e1edb2856ad77c6f36ffbdd1c4860d540c9504093460a91bc9", "bundle_sha256": "3e6fb492dfe528dfbe1ff07bfdddabc3476c7622fd779e739e5deb6683b96853", "card_count": 24, "wave_count": 5, "event_count": 4, "used_last_known_good": false, "location_source": "ue_ini:DefaultGame.ini", "loaded_at_utc": "2026-12-16T16:20:42.047327Z", "timing": {"pointer_ms": 0.1867, "manifest_ms": 0.6001, "hash_ms": 1.0133, "parse_ms": 0.6498, "build_ms": 0.279, "total_ms": 3.2298}}
[2026.12.16-16.20.42:054][  0]LogPython: [AegisForgeTools] Auto-bound RiftTableGameMode onto L_RiftTable_Main WorldSettings.
[2026.12.16-16.20.42:848][  2]LogPython: [M2_UE59_VERIFY] Engine=5.9.0-61469031+++UE5+Release-5.9 Python=3.13.17 ProjectDir=D:\Workspace\AegisForge\ue5_rift_echoes
[2026.12.16-16.20.42:961][  2]LogPython: [M2_UE59_VERIFY_PASS] {"ok": true, "error_code": "OK", ..., "active_release_id": "rel_m1_copy_aligned_v1", "card_count": 24, "wave_count": 5, "event_count": 4, "location_source": "ue_ini:DefaultGame.ini", "timing": {"pointer_ms": 0.2021, "manifest_ms": 0.633, "hash_ms": 1.2221, "parse_ms": 0.7225, "build_ms": 0.2881, "total_ms": 3.5629}}
[2026.12.16-16.20.42:961][  2]LogPython: [M2_UE59_VERIFY_COMBAT] card=CARD_EmberSlash release=rel_m1_copy_aligned_v1 wave1_target=阴司纸人童 hp=22->4 shield=0->0 sheng_x165_hp=60->37 burn=+5
```

### 1.3 UE 5.9 引擎内通过的 6 项硬核实证
1. 地图 `/Game/RiftTable/Maps/L_RiftTable_Main` 存在且自动绑定 `RiftTableGameMode`、`RiftTableController`、`RiftTableHUD` 三个真实 UE 5.9 UClass；
2. 垂直切片卡贴图 `/Game/RiftTable/Textures/T_CARD_EmberSlash.T_CARD_EmberSlash` 成功加载；
3. `DefaultGame.ini` 定位并校验通过 M1 `rel_m1_copy_aligned_v1`（24 卡 / 5 波 / 4 奇遇，`CARD_EmberSlash` 含 `×1.65`）；
4. 20 轮引擎内性能基准全部通过（均值 `3.7729 ms`）；
5. 临时目录篡改 `card_catalog.json` 触发 `FILE_HASH_MISMATCH` 且 `used_last_known_good = true`，LKG `rel_m1_copy_aligned_v1` 零受损；
6. 引擎内调用共享 `resolve_card_on_target` 执行 `CARD_EmberSlash`：对 Wave-1 `阴司纸人童` `hp: 22 → 4`（弱点 `×1.25` 造成 `18` 伤 + 挂 `FIRE`）；对 `WOOD` 印目标 `hp: 60 → 37`（`SHENG ×1.65` 造成 `23` 伤 + `5` 层灼烧）。

---

## 2. 交互式图形视口 PIE 截图验证：`NOT_RUN`

- **当前状态**：`NOT_RUN`
- **原因**：本轮在无头自动化环境执行（`-NullRHI`），未启动交互式 `UnrealEditor.exe` 图形窗口点击播放按钮进行人工鼠标悬停/出牌截图（同时遵守不擅自拉起常驻 GUI 引擎进程纪律）。
- **已就绪的人工 PIE 验收最小步骤**（用户打开 `RiftEchoes.uproject` 后 30 秒可复核）：
  1. 启动 UE 5.9 打开 `ue5_rift_echoes/RiftEchoes.uproject`（默认加载 `L_RiftTable_Main`）；
  2. 点击播放（PIE），选择【剑修 · 龙泉疾影】，观察顶栏绿色徽章显示 `Release:rel_m1_copy_aligned_v1 | 8f58cb6b | 24卡`；
  3. 鼠标悬停手牌中的【离火焚天斩 (`CARD_EmberSlash`)】，确认卷轴检视框显示 `木生火×1.65` 与 `M1 Release: rel_m1_copy_aligned_v1`；
  4. 出牌攻击【阴司纸人童】并查看 Output Log 中的 `[AegisForgeRelease] Vertical slice card executed in gameplay: ...` 记录。
