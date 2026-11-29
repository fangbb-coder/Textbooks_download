#!/usr/bin/env bash
# 给 smartedu-download 技能安装本地 OCR 依赖（PaddleOCR 官方上游，纯 CPU 推理）。
#
# 装到独立虚拟环境（默认 ~/.minimax/smartedu-ocr-venv），不污染系统 Python。
# smartedu.py 检测到自己没有 OCR 依赖时会自动转交到该环境执行。
#
# 上游版本：
#   paddleocr    3.7.0（GitHub PaddlePaddle/PaddleOCR 最新 release，Apache-2.0）
#   paddlepaddle 3.2.0（官方兼容范围 >= 3.0.0；3.3.x 在 CPU 推理上有已知崩溃）
set -euo pipefail

VENV="${1:-$HOME/.minimax/smartedu-ocr-venv}"
PADDLEOCR_VERSION="${PADDLEOCR_VERSION:-3.7.0}"
PADDLE_VERSION="${PADDLE_VERSION:-3.2.0}"

PY_BIN=""
for c in python3 python; do
  if command -v "$c" >/dev/null 2>&1; then PY_BIN="$c"; break; fi
done
if [ -z "$PY_BIN" ]; then echo "找不到 python3" >&2; exit 1; fi

echo "==> 目标虚拟环境：$VENV"
if [ ! -x "$VENV/bin/python" ]; then
  "$PY_BIN" -m venv "$VENV"
else
  echo "==> 已存在，跳过创建（删掉目录可重建）"
fi

VPY="$VENV/bin/python"
echo "==> 升级 pip"
"$VPY" -m pip install --upgrade pip -q
echo "==> 安装 paddlepaddle==$PADDLE_VERSION / paddleocr==$PADDLEOCR_VERSION / pymupdf"
"$VPY" -m pip install "paddlepaddle==$PADDLE_VERSION" "paddleocr==$PADDLEOCR_VERSION" pymupdf
echo "==> 校验"
"$VPY" -c "import paddleocr, paddle, fitz; print('paddleocr', paddleocr.__version__); print('paddle', paddle.__version__)"

echo ""
echo "安装完成。"
echo "用法："
echo '  python3 "<技能目录>/scripts/smartedu.py" ocr <教材.pdf> --text --bookmarks'
echo ""
echo "模型首次运行会自动从百度 BOS 下载（国内直连），缓存在 ~/.paddlex/official_models。"
echo "想让脚本自动找到这个环境（可选，不设脚本也会找默认路径）："
echo '  export SMARTEDU_OCR_PYTHON="$VPY"'
