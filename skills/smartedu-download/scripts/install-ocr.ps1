<#
.SYNOPSIS
  给 smartedu-download 技能安装本地 OCR 依赖（PaddleOCR 官方上游，纯 CPU 推理）。

.DESCRIPTION
  装到独立虚拟环境（默认 %USERPROFILE%\.minimax\smartedu-ocr-venv），不污染系统 Python。
  smartedu.py 检测到自己没有 OCR 依赖时会自动转交到该环境执行。

  上游版本：
    paddleocr    3.7.0（GitHub PaddlePaddle/PaddleOCR 最新 release，Apache-2.0）
    paddlepaddle 3.2.0（官方兼容范围 >= 3.0.0；3.3.x 在 CPU 推理上有已知崩溃）

.EXAMPLE
  .\install-ocr.ps1
.EXAMPLE
  .\install-ocr.ps1 -Venv D:\tools\ocr-venv -Force
#>
param(
    [string]$Venv = "$env:USERPROFILE\.minimax\smartedu-ocr-venv",
    [string]$Python = "",
    [string]$PaddleOcrVersion = "3.7.0",
    [string]$PaddleVersion = "3.2.0",
    [switch]$Force
)

$ErrorActionPreference = 'Stop'

function Find-Python {
    param([string]$Explicit)
    if ($Explicit) {
        if (Test-Path $Explicit) { return $Explicit }
        throw "找不到指定的 Python：$Explicit"
    }
    foreach ($c in @('python', 'py')) {
        $cmd = Get-Command $c -ErrorAction SilentlyContinue
        if ($cmd) { return $cmd.Source }
    }
    throw "系统里找不到 python，请先装 Python 3.8+ 或用 -Python 指定路径"
}

Write-Host "==> 目标虚拟环境：$Venv" -ForegroundColor Cyan

$py = Find-Python -Explicit $Python
if (Test-Path (Join-Path $Venv 'Scripts\python.exe')) {
    if ($Force) {
        Write-Host "==> 已存在，-Force 生效，删除重建" -ForegroundColor Yellow
        Remove-Item -Recurse -Force $Venv
    } else {
        Write-Host "==> 已存在，跳过创建（如需重建加 -Force）" -ForegroundColor Yellow
    }
}

if (-not (Test-Path (Join-Path $Venv 'Scripts\python.exe'))) {
    Write-Host "==> 创建虚拟环境" -ForegroundColor Cyan
    & $py -m venv $Venv
    if ($LASTEXITCODE -ne 0) { throw "创建虚拟环境失败" }
}

$vpy = Join-Path $Venv 'Scripts\python.exe'
if (-not (Test-Path $vpy)) { throw "虚拟环境里找不到 python.exe：$vpy" }

Write-Host "==> 升级 pip" -ForegroundColor Cyan
& $vpy -m pip install --upgrade pip -q
if ($LASTEXITCODE -ne 0) { throw "pip 升级失败" }

Write-Host "==> 安装 paddlepaddle==$PaddleVersion / paddleocr==$PaddleOcrVersion / pymupdf" -ForegroundColor Cyan
& $vpy -m pip install "paddlepaddle==$PaddleVersion" "paddleocr==$PaddleOcrVersion" pymupdf
if ($LASTEXITCODE -ne 0) { throw "依赖安装失败" }

Write-Host "==> 校验" -ForegroundColor Cyan
& $vpy -c "import paddleocr, paddle, fitz; print('paddleocr', paddleocr.__version__); print('paddle', paddle.__version__); print('pymupdf', fitz.__doc__.split()[1] if fitz.__doc__ else 'ok')"
if ($LASTEXITCODE -ne 0) { throw "校验失败" }

Write-Host ""
Write-Host "安装完成。" -ForegroundColor Green
Write-Host "用法："
Write-Host '  python "<技能目录>\scripts\smartedu.py" ocr <教材.pdf> --text --bookmarks'
Write-Host ""
Write-Host "模型首次运行会自动从百度 BOS 下载（国内直连，无需梯子），缓存在 %USERPROFILE%\.paddlex\official_models。"
Write-Host "想让脚本自动找到这个环境（可选，不设脚本也会找默认路径）："
Write-Host '  setx SMARTEDU_OCR_PYTHON "' + $vpy + '"'
