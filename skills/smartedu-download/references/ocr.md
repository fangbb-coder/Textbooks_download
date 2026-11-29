# 本地 OCR（PaddleOCR 官方上游 · 纯 CPU）

用于**图片版教材**（平台只给页面图、无文本层）做文字识别与目录解析。

---

## 上游核对结果（2026-11-29）

| 项 | 值 |
|---|---|
| 仓库 | [PaddlePaddle/PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) |
| 最新 release | **v3.7.0**（2026-06-11），PyPI `paddleocr==3.7.0` 一致 |
| 协议 | Apache-2.0（代码与模型权重） |
| 默认模型 | **PP-OCRv6_medium**（PPLCNetV4 骨干，34.5M 参数，单模型覆盖中英日 + 46 种拉丁语系共 50 种语言） |
| 兼容矩阵（上游文档） | PaddleOCR 3.7.x → PaddleX `>=3.7.0,<3.8.0` → 飞桨 `>=3.0.0` |
| 模型下载源 | 默认 HuggingFace；**国内请用 `PADDLE_PDX_MODEL_SOURCE=bos`**（百度对象存储，直连） |

本项目锁 `paddlepaddle==3.2.0`：飞桨 3.3.x 与 PaddleOCR 3.7 搭配时 CPU 推理会崩
（`ConvertPirAttribute2RuntimeAttribute not support`），3.2.0 是官方兼容范围内的稳定版本。
脚本已在 `ocr_engine.py` 里把模型源默认设为 `bos`，并跳过源连通性检查，用户无需配置。

## 性能（本机实测，16 核 CPU / 150 DPI 教材页）

| 模型档位 | 引擎 | 单页耗时 | 说明 |
|---|---|---|---|
| PP-OCRv6_medium | `onnxruntime`（CPUExecutionProvider） | **4–10 s** | 默认，精度最好（目录页实测 4.1 s，正文页约 9.5 s） |
| PP-OCRv6_small | `onnxruntime` | 1.3 s | 快 3 倍，但**目录页会出错**，见下 |
| PP-OCRv6_tiny | `onnxruntime` | ~0.6 s | 端侧档 |
| PP-OCRv6_medium | `paddle`（默认） | 37 s | 上游「常规模式」，CPU 上很慢 |

整本实测：人教英语 PEP 四上（94 页）用 medium 跑完全书约 **15 分钟**。

`engine="onnxruntime"` + `providers=["CPUExecutionProvider"]` 是 PaddleOCR 上游文档明确支持的
CPU 推理引擎，比飞桨静态图快约 9 倍。

## 安装

独立虚拟环境（不污染系统 Python）。安装脚本在**技能目录的 `scripts/` 下**，跟着技能一起装：

```powershell
powershell "<技能目录>\scripts\install-ocr.ps1"
```

```bash
bash "<技能目录>/scripts/install-ocr.sh"
```

（在仓库根也有同名转发脚本，作用一样。）

等价手动步骤：

```powershell
python -m venv "$HOME\.minimax\smartedu-ocr-venv"
"$HOME\.minimax\smartedu-ocr-venv\Scripts\python.exe" -m pip install "paddlepaddle==3.2.0" "paddleocr==3.7.0" pymupdf
```

装完设 `SMARTEDU_OCR_PYTHON` 指向该解释器即可；不设也能用——脚本会先找环境变量，
再找默认路径 `~/.minimax/smartedu-ocr-venv`，找不到时用当前 Python 直接跑（会提示缺依赖）。

轻量替代：已装 `rapidocr-onnxruntime`（模型 ~15MB）时可用 `--backend rapid`。

## 命令

```powershell
python skills/smartedu-download/scripts/smartedu.py ocr <教材.pdf> --text --bookmarks
```

| 参数 | 说明 |
|---|---|
| `--pages` | 页范围：`all` / `1-10` / `1,3,5`（1 基） |
| `--text` | 输出全文文本（每页分节） |
| `--searchable` | 输出带**不可见文本层**的可搜索 PDF（原图不动，可选中可搜索） |
| `--bookmarks` | 用 OCR 出来的目录页生成章节书签 |
| `--model` | `medium`（默认）/ `small` / `tiny` |
| `--engine` | `onnxruntime`（默认）/ `paddle` |
| `--backend` | `auto` / `paddle` / `rapid` |
| `--dpi` | 渲染 DPI，默认 150（有效范围 36-600，越界报错退出） |
| `--out` | 输出目录，默认与 PDF 同目录 |

## 目录解析怎么做的

OCR 出来的只有「文字 + 坐标」，没有 PDF 的 span/字号信息，所以解析走另一条路，
但**判定规则与文本层解析完全一致**：

1. 按纵向重叠把 OCR 结果聚成**行**；
2. 行内最右侧的纯数字 = **印刷页码**，其余是标题；
3. 行高换算成近似字号（`h × 72 / dpi / 0.78`），用于层级判定；
4. 用栏位缩进聚类还原两栏目录，顶格条目 = 上一级，其余为下一级；
5. 分类规则：单元标记（`第X单元` / `Unit N`）= 1 级；分组标题（阅读/习作/口语交际）与
   `◎` 栏目 = 2 级；其余 = 3 级；
6. 页码定位：印刷页码 + 偏移量中位数，并逐条校验标题是否真在该页（OCR 场景放宽为
   「每个长词都出现在该页」，因为 `Unit 1` 和 `Helping at home` 常是分开的两个框）。

## 已知限制

- **只对无文本层的图片版有意义**；本来就有文本层的教材直接跑 `bookmarks` 更快更准。
- 生成书签必须**整本 OCR**（要靠正文页校验定位），只 OCR 目录页时定位不到正文页。
- **small 档不要用来生成书签**：实测它会把页码粘进标题尾巴（`…community38`）、
  甚至整条漏掉页码（Unit 1 的「2」直接消失），目录条目会丢。
  正文识别用 small 没问题。
- OCR 会有个别错字：封面艺术字最明显（如「人民教育出版社」被读成「人民為育出颇社」），
  页脚水印也常出错（「个人学习」→ 「个大学习」）。
- 不可见文本层是按坐标近似还原的，字号是估算值——搜索没问题，逐字复制可能与原排版有出入。
- 首次运行会下载模型（PP-OCRv6_medium 约 60MB），缓存在 `~/.paddlex/official_models`。
- 输入校验：不是 PDF 的文件直接报错退出（PyMuPDF 会把纯文本当文档打开，不拦会产出假结果）；
  `--dpi` 越界（<36 或 >600）直接报错——`--dpi 1` 实际只渲染出 9×12 像素，OCR 结果是噪声但命令会「成功」。
- 目录条目**丢了页码也不会被当噪声丢弃**：噪声判定改为只按水印关键词
  （出版社 / 仅供个人学习 / 未经授权 等），不再用「长度 > 8 且无页码」这种启发式，
  否则 OCR 质量稍差时真条目（如 Unit 1 Helping at home）会被整条丢掉。

## 实测验收（2026-11-29）

人教英语 PEP 四年级上册（图片版，94 页，源 PDF 需登录，公开区只有页面图）：

- 全书 OCR（medium + onnxruntime）→ 94 页全部识别；
- OCR 出的目录页（PDF 第 5 页）解析出 **11 条**：6 个 Unit + Revision + 4 个 Appendix，
  标题与印刷页码全对（2 / 14 / 26 / 38 / 50 / 62 / 74 / 78 / 80 / 83 / 86）；
- 页码定位：印刷页码 + 偏移量（实测偏移恒为 +5），11 条**全部命中**，
  抽样核对 PDF 第 7 页 = 「Unit 1 Helping at home」、第 19 页 = 「Unit 2 My friends」；
- 书签写回后 `get_toc()` 回读 11 项，页数仍为 94，页面图未受影响；
- 可搜索 PDF：原图保留，叠加隐形文本层后该页可检索出「Unit 1 Helping at home」。
