<#
.SYNOPSIS
  转发到技能目录里的 OCR 依赖安装脚本（保持仓库根也能一键安装）。

.EXAMPLE
  .\install-ocr.ps1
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
$target = Join-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) 'skills\smartedu-download\scripts\install-ocr.ps1'
if (-not (Test-Path $target)) { throw "找不到安装脚本：$target" }

$argv = @{
    Venv             = $Venv
    Python           = $Python
    PaddleOcrVersion = $PaddleOcrVersion
    PaddleVersion    = $PaddleVersion
}
if ($Force) { $argv['Force'] = $true }
& $target @argv
# 子脚本是 .ps1，$LASTEXITCODE 不会回传（它只由外部命令设置），显式返回 0
exit 0
