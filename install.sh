#!/usr/bin/env bash
# 把 smartedu-download 技能安装到本机各 AI Agent 的技能目录。
# 用法: ./install.sh [--dry-run] [--force] [--local] [--targets mcode,claude,opencode]
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SOURCE="${SCRIPT_DIR}/skills/smartedu-download"
DRYRUN=0; FORCE=0; LOCAL=0; TARGETS=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run) DRYRUN=1 ;;
    --force)   FORCE=1 ;;
    --local)   LOCAL=1 ;;
    --targets) shift; TARGETS="${1:-}"
               [[ -n "$TARGETS" ]] || { echo "--targets 需要一个值（如 --targets mcode,claude）" >&2; exit 1; } ;;
    -h|--help) sed -n '2,4p' "$0"; exit 0 ;;
    *) echo "未知参数: $1" >&2; exit 1 ;;
  esac
  shift
done

[[ -f "${SOURCE}/SKILL.md" ]] || { echo "找不到技能源目录: ${SOURCE}" >&2; exit 1; }

IFS=',' read -ra WANT <<< "${TARGETS}"
copy_to() {
  local label="$1" dest="$2"
  local parent; parent="$(dirname "$dest")"
  if [[ ! -d "$parent" && $FORCE -eq 0 ]]; then
    echo "[跳过] ${label}: 未找到 ${parent}（加 --force 可强制创建）"
    return
  fi
  if [[ $DRYRUN -eq 1 ]]; then echo "[试运行] ${label} -> ${dest}"; return; fi
  mkdir -p "$dest"
  cp -R "${SOURCE}/." "$dest/"
  find "$dest" -name '__pycache__' -type d -prune -exec rm -rf {} + 2>/dev/null || true
  echo "[完成] ${label} -> ${dest}"
}

echo "源目录: ${SOURCE}"
echo

if [[ -z "${TARGETS}" ]]; then
  copy_to "MiniMax Code (MCode)" "$HOME/.minimax/skills/smartedu-download"
  copy_to "Claude Code"           "$HOME/.claude/skills/smartedu-download"
  copy_to "OpenCode"              "$HOME/.config/opencode/skill/smartedu-download"
else
  for t in "${WANT[@]}"; do
    case "$t" in
      mcode)    copy_to "MiniMax Code (MCode)" "$HOME/.minimax/skills/smartedu-download" ;;
      claude)   copy_to "Claude Code"           "$HOME/.claude/skills/smartedu-download" ;;
      opencode) copy_to "OpenCode"              "$HOME/.config/opencode/skill/smartedu-download" ;;
      *) echo "未知目标: $t" >&2; exit 1 ;;
    esac
  done
fi

if [[ $LOCAL -eq 1 ]]; then
  copy_to "Claude Code (repo-local)" "${SCRIPT_DIR}/.claude/skills/smartedu-download"
  copy_to "MCode (repo-local)"       "${SCRIPT_DIR}/.minimax/skills/smartedu-download"
fi

echo
echo '用法自检: python3 "<技能目录>/scripts/smartedu.py" search --help'
echo "提示: Codex / Cursor / Copilot / Cline 等读 AGENTS.md 的 agent，在仓库根直接用即可，无需安装。"
