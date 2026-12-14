# Download Zero-VRAM CPU Voice Models to D:\DevCaches\ONNX_Models\sherpa_voice
# Uses domestic mirrors (hf-mirror.com + ModelScope) verified for Windows 11 + Ryzen 7 6800H
$ErrorActionPreference = "Stop"
chcp 65001 | Out-Null

$Root = "D:\DevCaches\ONNX_Models\sherpa_voice"
$SvDir = Join-Path $Root "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17"
$KwsDir = Join-Path $Root "sherpa-onnx-kws-zipformer-zh-en-3M-2025-12-20"
New-Item -ItemType Directory -Force -Path $SvDir, $KwsDir | Out-Null

Write-Host "[1/4] Installing sherpa-onnx, sounddevice, modelscope via Tsinghua PyPI mirror..." -ForegroundColor Cyan
python -m pip install -U sherpa-onnx sounddevice numpy modelscope -i https://pypi.tuna.tsinghua.edu.cn/simple

Write-Host "[2/4] Downloading SenseVoice-Small INT8 (2024-07-17 Mandarin) via hf-mirror.com..." -ForegroundColor Cyan
curl.exe -L "https://hf-mirror.com/csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17/resolve/main/model.int8.onnx" -o (Join-Path $SvDir "model.int8.onnx")
curl.exe -L "https://hf-mirror.com/csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17/resolve/main/tokens.txt" -o (Join-Path $SvDir "tokens.txt")

Write-Host "[3/4] Downloading Silero VAD via hf-mirror.com..." -ForegroundColor Cyan
curl.exe -L "https://hf-mirror.com/csukuangfj/vad/resolve/main/silero_vad.onnx" -o (Join-Path $Root "silero_vad.onnx")

Write-Host "[4/4] Downloading KWS chunk-8 Bilingual 3M via ModelScope..." -ForegroundColor Cyan
modelscope download --model pkufool/icefall-kws-zipformer-zh-en-3M-2025-12-20 --local_dir $KwsDir

Write-Host "[Done] All Zero-VRAM CPU voice models stored safely on D:\DevCaches\ONNX_Models\sherpa_voice!" -ForegroundColor Green
