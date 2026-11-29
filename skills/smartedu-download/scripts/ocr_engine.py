# -*- coding: utf-8 -*-
"""本地 OCR 引擎封装（纯 CPU，不联网推理）。

主引擎是 **PaddleOCR 官方上游**（Apache-2.0，pip 包 `paddleocr`），CPU 推理；
备选是 **RapidOCR**（Apache-2.0，ONNX 运行时，模型 ~15MB，装得快）。

实测（本机 16 核 CPU / 150 DPI 教材页 / PaddleOCR 3.7.0 + PP-OCRv6）：

    PP-OCRv6_medium + onnxruntime(CPU)   ≈ 4.1 秒/页
    PP-OCRv6_small  + onnxruntime(CPU)   ≈ 1.3 秒/页
    PP-OCRv6_medium + paddle(默认)        ≈ 37  秒/页

因此默认用 `onnxruntime` 引擎 + `CPUExecutionProvider`，这是 PaddleOCR 上游
文档明确支持的 CPU 引擎（engine="onnxruntime"）。

模型下载源默认走百度 BOS（国内直连，无需梯子）；可用环境变量
`PADDLE_PDX_MODEL_SOURCE` 改成 huggingface / modelscope / aistudio。

如果当前解释器里没有 paddleocr，可用 `SMARTEDU_OCR_PYTHON` 指向另一个装了
OCR 依赖的解释器（推荐独立 venv），`reexec_if_needed()` 会自动转交执行。
"""

import os
import sys

DEFAULT_MODEL = "medium"
DEFAULT_ENGINE = "onnxruntime"

# PaddleOCR 3.7 默认模型 PP-OCRv6：单一模型覆盖中英日 + 46 种拉丁语系共 50 种语言
MODEL_NAMES = {
    "medium": ("PP-OCRv6_medium_det", "PP-OCRv6_medium_rec"),
    "small": ("PP-OCRv6_small_det", "PP-OCRv6_small_rec"),
    "tiny": ("PP-OCRv6_tiny_det", "PP-OCRv6_tiny_rec"),
}

# 常见安装位置：install-ocr 脚本默认装到这里
VENV_CANDIDATES = [
    os.path.join(os.path.expanduser("~"), ".minimax", "smartedu-ocr-venv"),
]

INSTALL_HINT = """没有可用的本地 OCR 引擎。装一个（推荐独立虚拟环境，不污染系统 Python）：

    python -m venv "%(venv)s"
    "%(venv)s\Scripts\python.exe" -m pip install "paddlepaddle==3.2.0" "paddleocr==3.7.0" pymupdf

macOS / Linux 用 ~/.minimax/smartedu-ocr-venv/bin/python。
装完让本脚本能找到它：设置环境变量 SMARTEDU_OCR_PYTHON 指向该解释器，
或直接用那个解释器运行本脚本。

只想要轻量替代（模型 ~15MB，已装 rapidocr-onnxruntime 时直接可用）：
    pip install rapidocr-onnxruntime
"""


def _venv_python(root):
    if os.name == "nt":
        return os.path.join(root, "Scripts", "python.exe")
    return os.path.join(root, "bin", "python")


def default_ocr_python():
    """找一个装了 OCR 依赖的解释器：环境变量优先，其次是默认 venv 位置。"""
    env = os.environ.get("SMARTEDU_OCR_PYTHON")
    if env and os.path.exists(env):
        return env
    for root in VENV_CANDIDATES:
        py = _venv_python(root)
        if os.path.exists(py):
            return py
    return None


def reexec_if_needed(script=None):
    """当前解释器没有 paddleocr 时，转交给装了依赖的解释器执行同一脚本。

    用 subprocess 而不是 os.execve——后者在 Windows 上会触发访问冲突（0xC0000005）。
    script 是要重跑的入口脚本；不传时退回 sys.argv[0]。被当库导入时必须显式传，
    否则会把宿主脚本整个重跑一遍。
    """
    if os.environ.get("SMARTEDU_OCR_REEXEC"):
        return
    import importlib.util
    if importlib.util.find_spec("paddleocr") is not None:
        return
    py = default_ocr_python()
    if not py or os.path.abspath(py) == os.path.abspath(sys.executable):
        return
    env = dict(os.environ)
    env["SMARTEDU_OCR_REEXEC"] = "1"
    script = os.path.abspath(script or sys.argv[0])
    import subprocess
    print("当前解释器没有 OCR 依赖，转交到 %s 执行 ..." % py)
    try:
        proc = subprocess.run([py, script] + sys.argv[1:], env=env)
    except Exception as exc:
        raise RuntimeError("无法转交到 OCR 解释器 %s 执行：%s" % (py, exc))
    sys.exit(proc.returncode)


def _get(obj, key, default=None):
    try:
        val = obj[key]
    except Exception:
        return default
    return default if val is None else val


class PaddleEngine(object):
    """PaddleOCR 官方上游，CPU 推理。"""

    name = "paddleocr"

    def __init__(self, model=DEFAULT_MODEL, engine=DEFAULT_ENGINE, threads=None):
        model = (model or DEFAULT_MODEL).lower()
        if model not in MODEL_NAMES:
            raise ValueError("未知模型档位 %r，可选：%s" % (model, "/".join(MODEL_NAMES)))
        det, rec = MODEL_NAMES[model]
        # 模型源：默认百度 BOS（国内直连）
        os.environ.setdefault("PADDLE_PDX_MODEL_SOURCE", "bos")
        os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
        from paddleocr import PaddleOCR
        kwargs = {
            "use_doc_orientation_classify": False,
            "use_doc_unwarping": False,
            "use_textline_orientation": False,
            "device": "cpu",
            "text_detection_model_name": det,
            "text_recognition_model_name": rec,
        }
        if engine == "onnxruntime":
            cfg = {"providers": ["CPUExecutionProvider"]}
            if threads:
                cfg["intra_op_num_threads"] = int(threads)
            kwargs["engine"] = "onnxruntime"
            kwargs["engine_config"] = cfg
        self.model = model
        self.engine = engine
        self._ocr = PaddleOCR(**kwargs)

    def recognize(self, path):
        out = []
        for res in self._ocr.predict(input=path):
            texts = _get(res, "rec_texts", []) or []
            scores = _get(res, "rec_scores", []) or []
            polys = _get(res, "rec_polys", []) or []
            for i, txt in enumerate(texts):
                txt = (txt or "").strip()
                if not txt:
                    continue
                box = None
                if i < len(polys):
                    try:
                        pts = polys[i]
                        xs = [float(p[0]) for p in pts]
                        ys = [float(p[1]) for p in pts]
                        box = (min(xs), min(ys), max(xs), max(ys))
                    except Exception:
                        box = None
                score = float(scores[i]) if i < len(scores) else 0.0
                out.append({"text": txt, "score": score, "box": box})
        return out


class RapidEngine(object):
    """RapidOCR（ONNX 运行时）轻量备选。"""

    name = "rapidocr"

    def __init__(self, **kwargs):
        try:
            from rapidocr_onnxruntime import RapidOCR
        except ImportError:
            from rapidocr import RapidOCR  # 新版包名
        self._ocr = RapidOCR()

    def recognize(self, path):
        res = self._ocr(path)
        rows = res[0] if isinstance(res, tuple) else res
        out = []
        for row in rows or []:
            try:
                box, txt, score = row[0], row[1], row[2]
            except Exception:
                continue
            txt = (txt or "").strip()
            if not txt:
                continue
            xs = [float(p[0]) for p in box]
            ys = [float(p[1]) for p in box]
            out.append({"text": txt, "score": float(score),
                        "box": (min(xs), min(ys), max(xs), max(ys))})
        return out


def make_engine(model=DEFAULT_MODEL, engine=DEFAULT_ENGINE, prefer="auto"):
    """建一个本地 OCR 引擎。prefer: auto / paddle / rapid。"""
    errors = []
    order = ["paddle", "rapid"] if prefer in ("auto", None) else [prefer]
    for kind in order:
        try:
            if kind == "paddle":
                return PaddleEngine(model=model, engine=engine)
            return RapidEngine()
        except Exception as exc:
            errors.append("%s: %s" % (kind, exc))
    raise RuntimeError(INSTALL_HINT % {"venv": VENV_CANDIDATES[0]} +
                       "（各后端错误：%s）" % "; ".join(errors))
