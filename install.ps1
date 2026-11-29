<#
.SYNOPSIS
  把 smartedu-download 技能安装到本机各 AI Agent 的技能目录。
.EXAMPLE
  .\install.ps1 -DryRun              # 只看会装到哪
  .\install.ps1 -Targets mcode,claude
  .\install.ps1 -Force -Local
#>
[CmdletBinding()]
param(
  [string[]]$Targets = @(),
  [switch]$Force,
  [switch]$DryRun,
  [switch]$Local,
  [string]$Source
)

$ErrorActionPreference = 'Stop'
$scriptRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $Source) { $Source = Join-Path $scriptRoot 'skills\smartedu-download' }
if (-not (Test-Path (Join-Path $Source 'SKILL.md'))) {
  throw "找不到技能源目录（需要 SKILL.md）: $Source"
}

$userTargets = @(
  [pscustomobject]@{ Key = 'mcode';    Name = 'MiniMax Code (MCode)'; Path = (Join-Path $HOME '.minimax\skills\smartedu-download') }
  [pscustomobject]@{ Key = 'claude';   Name = 'Claude Code';           Path = (Join-Path $HOME '.claude\skills\smartedu-download') }
  [pscustomobject]@{ Key = 'opencode'; Name = 'OpenCode';              Path = (Join-Path $HOME '.config\opencode\skill\smartedu-download') }
)
$repoTargets = @(
  [pscustomobject]@{ Key = 'local-claude'; Name = 'Claude Code (repo-local)'; Path = (Join-Path $scriptRoot '.claude\skills\smartedu-download') }
  [pscustomobject]@{ Key = 'local-mcode';  Name = 'MCode (repo-local)';       Path = (Join-Path $scriptRoot '.minimax\skills\smartedu-download') }
)

# 注意：PowerShell 变量名大小写不敏感，不能用 $targets 覆盖参数 $Targets
# 兼容 `pwsh -File` 传参（此时 "a,b" 是单个字符串，需自行拆分）
$wanted = @()
foreach ($t in $Targets) {
  $wanted += @($t -split ',' | ForEach-Object { $_.Trim() } | Where-Object { $_ })
}
$plan = @($userTargets)
if ($wanted.Count -gt 0) {
  $plan = @($userTargets | Where-Object { $wanted -contains $_.Key })
  if ($plan.Count -eq 0) {
    throw "未知的目标: $($wanted -join ',')（可选: $($userTargets.Key -join ',')）"
  }
}
if ($Local) { $plan = @($plan) + @($repoTargets) }

Write-Host ''
Write-Host "源目录: $Source" -ForegroundColor Cyan
Write-Host ''

foreach ($t in $plan) {
  $parent = Split-Path -Parent $t.Path
  if (-not (Test-Path $parent) -and -not $Force) {
    Write-Host ("[跳过] {0}：未找到 {1}（加 -Force 可强制创建）" -f $t.Name, $parent) -ForegroundColor DarkGray
    continue
  }
  if ($DryRun) {
    Write-Host ("[试运行] {0} -> {1}" -f $t.Name, $t.Path) -ForegroundColor Yellow
    continue
  }
  New-Item -ItemType Directory -Force -Path $t.Path | Out-Null
  # 逐文件复制并跳过 __pycache__（顶层过滤会漏掉 scripts\__pycache__）
  $srcRoot = (Resolve-Path -LiteralPath $Source).Path
  Get-ChildItem -LiteralPath $Source -Recurse -Force -File |
    Where-Object { $_.FullName -notmatch '[\\/]__pycache__[\\/]' } |
    ForEach-Object {
      $rel = $_.FullName.Substring($srcRoot.Length).TrimStart([char[]]'\\/')
      $dstFile = Join-Path $t.Path $rel
      $dstDir = Split-Path -Parent $dstFile
      if (-not (Test-Path -LiteralPath $dstDir)) {
        New-Item -ItemType Directory -Force -Path $dstDir | Out-Null
      }
      Copy-Item -LiteralPath $_.FullName -Destination $dstFile -Force
    }
  Write-Host ("[完成] {0} -> {1}" -f $t.Name, $t.Path) -ForegroundColor Green
}

Write-Host ''
Write-Host '用法自检：' -ForegroundColor Cyan
Write-Host '  python "<技能目录>\scripts\smartedu.py" search --help'
Write-Host '提示：Codex / Cursor / Copilot / Cline 等读 AGENTS.md 的 agent，在仓库根直接用即可，无需安装。'
