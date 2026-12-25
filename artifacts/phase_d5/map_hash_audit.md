# Phase D5-Overnight Stage 0 — `.umap` 哈希安全裁决审计记录

## 1. 只读对比结果
- **目标地图**：`ue5_rift_echoes/Content/RiftTable/Maps/L_LanruoCourtyard_VS.umap`
- **Git `HEAD` 版本**：`b7377b2e77587cfa324d41bed63db6d86bbc9682e4ec2c5e39c10aafc1cbbe09`（`127,229 bytes`，较早的历史提交，不含 Phase D2/D3/D4 已验证升级）
- **上一阶段基线（`map_baseline.json`）**：`2fed36f7b546ef50bbe1ce69d78c02ebb77dd7644299c55a5beb993c64cc9334`（`241,038 bytes`）
- **当前磁盘已验证版本**：`48f302286b259cce9425ab236d21d56d86e1a862c2ca9867bc9e334edf520c71`（`241,038 bytes`，文件修改时间 `2026-12-24 01:09:47`）
- **受保护主地图 `L_RiftTable_Main.umap`**：`8a9f9eb12f493a6e77401829dad716bddf74c67fc8d321773cd9de5aa7ffdf4f`（`158,021 bytes`，修改时间 `2026-12-17 21:54:18`，零漂移）

## 2. 根因与裁决结论
- 字节数严格一致（均为 `241,038 bytes`），修改时间戳 `01:09:47` 发生于 Phase D4.5 收官后、Phase D5 开工（`01:21:54`）之前，系关闭原手工打开的 UE 编辑器实例（PID 9952）时触发的一次元数据保存。
- 鉴于 `HEAD` 为 `127,229 bytes` 旧版本，严格遵守 Stage 0 安全裁决纪律：**绝不执行 `git checkout`**，保留已在 Phase D5 Stage 1 实机 16:9 零报错（`REAL_RUNTIME_ERROR = 0`、`PEAK_VRAM = 828 MB`）验证通过的当前磁盘版本，同步更新一次 `artifacts/phase_d2/map_baseline.json`，并在 Stage 1–3 全流程严禁再保存修改任何 `.umap`。

## 3. Phase D5.2-LoopPolish 开工前只读基线追加记录（2026-12-24 19:01）
- **开工前磁盘实测**：用户在 `2026-12-24 19:01:10` 亲自实机试玩并关闭 UE 5.9 时，Unreal Editor 对 `L_LanruoCourtyard_VS.umap` 触发了同体积（`241,038 bytes`）包头元数据保存，SHA-256 由 `48f302286b259cce9425ab236d21d56d86e1a862c2ca9867bc9e334edf520c71` 变为 `576e57e18cce6ba05672dbb6a31baa669bc9883092abfadb48b057bc8905760e`。
- **受保护主地图 `L_RiftTable_Main.umap`**：维持 `8a9f9eb12f493a6e77401829dad716bddf74c67fc8d321773cd9de5aa7ffdf4f` 零变化。
- **本轮裁决**：绝不执行 `git checkout` 覆盖用户磁盘资产；将 `576e57e1...` 同步至 `artifacts/phase_d2/map_baseline.json` 并锁定 Phase D5.2 全流程严格零保存、零漂移（`after_sha256 == before_sha256`）。
