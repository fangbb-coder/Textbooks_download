#!/usr/bin/env bash
# 转发到技能目录里的 OCR 依赖安装脚本（保持仓库根也能一键安装）。
set -euo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec bash "${DIR}/skills/smartedu-download/scripts/install-ocr.sh" "$@"
