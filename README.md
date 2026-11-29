# Textbooks_download

**国家中小学智慧教育平台（basic.smartedu.cn）电子教材检索与下载** —— 一个可被任意 AI Agent 调用的 Skill，外加一条独立可跑的 CLI。

不碰浏览器、不用 Selenium、不用登录。三个公开只读接口直接定位官方电子教材，按「学段 / 年级 / 学科 / 版本 / 册次」检索，核对版本后下载 PDF。

> 平台实测索引 **3565 条**教材记录，覆盖小学到高中全学科。

---

## 目录

- [30 秒上手](#30-秒上手)
- [它能做什么](#它能做什么)
- [安装](#安装)
- [各 AI Agent 适配](#各-ai-agent-适配)
- [使用方式](#使用方式)
- [章节书签](#章节书签)
- [图片版教材的本地 OCR](#图片版教材的本地-ocr)
- [工作原理](#工作原理)
- [已知限制](#已知限制)
- [目录结构](#目录结构)
- [合规与免责](#合规与免责)

---

## 30 秒上手

**给 AI Agent 一句话**（推荐，会自动走「检索 → 确认 → 下载」）：

```
下载人教版（主编吴欣）小学四年级上册《英语》电子教材。
先到国家中小学智慧教育平台检索并把候选版本发我确认，确认后下载到 D:\教学资料。
```

**直接跑 CLI：**

```bash
python skills/smartedu-download/scripts/smartedu.py search \
  --stage 小学 --grade 四年级 --subject 数学 --version 人教版 --volume 上册

python skills/smartedu-download/scripts/smartedu.py download \
  --stage 小学 --grade 四年级 --subject 数学 --version 人教版 --volume 上册 \
  --out "./教学资料"
```

macOS / Linux 把 `python` 换成 `python3`；Windows 下 `py` 也可以。

---

## 它能做什么

| 能力 | 说明 |
|---|---|
| 五维检索 | 学段 / 年级 / 学科 / 版本 / 册次；`--version` 支持用**主编名**做子串匹配（`--version 吴欣`） |
| 版本核对 | 同一册可能有多个版本、甚至两个系列（人教 PEP vs 人教精通）。脚本列全候选，**由人确认后**才下载 |
| 下载 PDF | 优先取平台源文件；取不到时自动用公开页面图合成 A4 PDF |
| 自动校验 | 校验 `%PDF` 魔数、实际页数 vs 平台声明页数、实际字节数 vs 平台声明字节数，不符就报警 |
| 本地缓存 | 教材索引缓存在 `%LOCALAPPDATA%/smartedu-cache`（Linux/macOS 为 `~/.cache/smartedu-download`），24 小时自动刷新；`SMARTEDU_CACHE` 可改位置 |
| 断点续传 | 大文件被截断会自动用 HTTP Range 续传，完成后才落盘，中断留下 `.part` 残留下次继续 |
| 章节书签 | 下载后自动解析教材目录页并写成 PDF outline，阅读器左侧目录树直接跳课文；`--no-bookmarks` 可关闭 |
| 本地 OCR | 图片版教材（无文本层）本地 OCR：PaddleOCR 官方上游 3.7.0，纯 CPU，出全文文本 / 章节书签 / 可搜索 PDF |
| 环境自检 | `doctor` 子命令一次报出缓存、索引、接口可达性、PyMuPDF 状态 |
| 零依赖 | 纯 Python 标准库；合成 PDF 时可选 PyMuPDF / Pillow（都没有会自动降级） |

---

## 安装

### 方式一：一键脚本（推荐）

Windows（PowerShell）：

```powershell
.\install.ps1
```

macOS / Linux：

```bash
chmod +x install.sh && ./install.sh
```

常用参数：

```powershell
.\install.ps1 -DryRun              # 只看会装到哪，不实际复制
.\install.ps1 -Targets mcode,claude  # 只装指定 agent
.\install.ps1 -Force              # 即使没检测到 agent 目录也创建
.\install.ps1 -Local              # 额外在本仓库内建 .claude/ 与 .minimax/ 副本
```

### 方式二：手动复制

把 `skills/smartedu-download/` 整个目录复制到你的 agent 的技能目录即可（见下一节）。

### 方式三：不用 skill，直接用 CLI

任何能执行 shell 命令的 agent 都能直接用，不装 skill 也行：

```bash
python <本仓库>/skills/smartedu-download/scripts/smartedu.py --help
```

---

## 各 AI Agent 适配

| AI Agent | 识别机制 | 安装位置 |
|---|---|---|
| MiniMax Code (MCode) | 用户级技能目录 | `~/.minimax/skills/smartedu-download/` |
| Claude Code | `.claude/skills/<name>/SKILL.md` | `~/.claude/skills/smartedu-download/` |
| OpenCode | `~/.config/opencode/skill/<name>/SKILL.md` | `~/.config/opencode/skill/smartedu-download/` |
| Codex / Cursor / Copilot / Cline / Roo / Aider… | 读仓库根 `AGENTS.md` | 本仓库已自带，无需安装 |
| GitHub Copilot | `.github/copilot-instructions.md` | 本仓库已自带 |
| Cursor | `.cursor/rules/*.mdc` | 本仓库已自带 |
| 任意有 shell 的 agent | 直接调 CLI | 无需安装 |

> 不确定你的 agent 怎么找技能目录？跑一次 `install.ps1`，它会打印装到了哪些位置。

**各 Agent 的差异与适配方式：**

- **技能型 agent**（MCode / Claude Code / OpenCode）：把目录塞进技能目录即可，`SKILL.md` 的 frontmatter 描述会决定何时触发。
- **读 `AGENTS.md` 型**（Codex、OpenCode、Cline、Roo、Aider、Continue 等）：本仓库根目录的 `AGENTS.md` 写明了触发条件、确认流程和硬规则，agent 进到仓库里就能读到。
- **IDE 型**（Cursor、Copilot）：本仓库已带 `.cursor/rules/smartedu-download.mdc` 与 `.github/copilot-instructions.md`。
- **纯工具型**：直接调 `scripts/smartedu.py`，三个子命令 `search` / `download` / `info`，`--json` 输出机器可读结果，方便 agent 解析。

---

## 使用方式

### 检索

```bash
# 精确：版本用出版社名
python scripts/smartedu.py search --stage 小学 --grade 四年级 --subject 数学 --version 人教版 --volume 上册

# 用主编名精确锁定
python scripts/smartedu.py search --stage 小学 --grade 四年级 --subject 英语 --version 吴欣 --volume 上册

# 反查：同册次全部版本（确认唯一性）
python scripts/smartedu.py search --stage 小学 --grade 四年级 --subject 语文 --volume 上册

# 机器可读
python scripts/smartedu.py search --grade 四年级 --subject 数学 --json
```

### 下载

```bash
# 按条件（默认只下第一条匹配）
python scripts/smartedu.py download --stage 小学 --grade 四年级 --subject 数学 --version 人教版 --volume 上册 --out "./教学资料"

# 批量：同条件下全部命中项
python scripts/smartedu.py download --grade 四年级 --volume 上册 --subject 语文 --version 统编 --all --out "./教学资料"

# 指定 contentId（也可以直接粘平台详情页 URL）
python scripts/smartedu.py download --id 654e3d1e-c995-4340-81c5-abd7881d835b --out "./教学资料"
python scripts/smartedu.py download --id "https://basic.smartedu.cn/tchMaterial/detail?contentId=654e3d1e-c995-4340-81c5-abd7881d835b" --out "./教学资料"

# 按出版社过滤（标签里的「版本」不含出版社）
python scripts/smartedu.py search --grade 四年级 --subject 数学 --publisher 人民教育出版社

# 环境自检
python scripts/smartedu.py doctor

# 只看直链不下载
python scripts/smartedu.py download --id <contentId> --dry-run
```

### 单本详情

```bash
python scripts/smartedu.py info <contentId>
```

输出含：标题、上下架状态、平台声明的页数与字节数、全部 PDF 直链（含公开 CDN 与需登录的私有 CDN 两组）。

---

## 章节书签

下载完成后脚本会自动解析教材的**目录页**，写成 PDF outline（书签），
在 Edge / Chrome / Acrobat / 福昕 的左侧目录树里点一下就跳到对应课文，老师不用翻页找课文。

支持两种目录版式，均已实测通过：

| 版式 | 代表教材 | 产出 |
|---|---|---|
| 文字目录（两栏，行内「标题 + 引导点 + 页码」） | 人教版语文四上 | 90 条 / 3 级：单元 → 阅读·习作·口语交际·语文园地 → 课文 |
| 图解目录（圆圈徽标 / 标题 / 页码各占独立文本块，纵向对齐） | 人教版数学四上 | 16 条 / 2 级：单元 → 课题 |

工程要点：

- **层级不靠字号**（实测单元与课文同为 13pt），靠「单元标记 / 分组标题 / ◎ 栏目 / 栏位缩进」判定；
- **页码定位**用「印刷页码 + 偏移量中位数」，并逐条校验标题是否真在该页，避免被书末索引带偏；
- 单元标题在正文里是逐字分行渲染的（`第` `一` `单` `元`），匹配时按整页拼接文本兜底。

限制：

- **图片版（无文本层）无法解析目录** → 不加书签，属正常，脚本会提示；
- 少数书目录版式特殊，可能只解析出单元级或课题级条目（信息更少，但不会错位）；
- 书签失败**不中断下载**，只输出警告，可事后跑 `bookmarks <pdf>` 重试；
- 重复对同一文件执行会再次增量追加，体积缓慢变大，页数与内容不变。

单独使用：

```bash
python scripts/smartedu.py bookmarks "./教学资料/某教材.pdf"
```

---

## 图片版教材的本地 OCR

平台的**源 PDF 需登录**时，只能下到「页面图合成版」——没有文本层，搜不了、复制不了、也没有书签。
`ocr` 子命令用**本地** OCR 把它补成可用文本（数据不出本机，不调云 API）。

```bash
python skills/smartedu-download/scripts/smartedu.py ocr "./教学资料/某图片版教材.pdf" \
  --text --bookmarks --out "./教学资料"
```

| 项 | 说明 |
|---|---|
| 引擎 | **PaddleOCR 官方上游 v3.7.0**（Apache-2.0），默认模型 PP-OCRv6_medium（单模型覆盖 50 种语言） |
| 运行设备 | **纯 CPU**；引擎用 `onnxruntime` + `CPUExecutionProvider`（上游文档支持的 CPU 引擎，比飞桨静态图快约 9 倍） |
| 实测速度 | 16 核 CPU / 150 DPI：medium 约 4–10 秒/页（整本 94 页实测约 15 分钟），small 约 1.3 秒/页 |
| 模型来源 | 默认百度 BOS（国内直连，不用梯子），首次运行自动下载约 60MB，缓存在 `~/.paddlex/official_models` |
| 安装 | `skills/smartedu-download/scripts/install-ocr.ps1`（Windows）/ `install-ocr.sh`（macOS/Linux），装到独立虚拟环境 |

产出三种东西：

- `--text` 全文文本（按页分节）；
- `--bookmarks` 用 OCR 出来的目录页生成章节书签——**图片版教材也有目录树**；
- `--searchable` 额外产出一份带隐藏文本层的可搜索 PDF（原图不动，可选中可搜索）。

限制：生成书签要**整本 OCR**（要靠正文页校验才能把目录条目定位到正文），94 页实测约 15 分钟；
OCR 有个别错字（封面艺术字、页脚水印最明显）。**small 档不要用来生成书签**——实测会漏页码。
细节见 `skills/smartedu-download/references/ocr.md`。

---

## 回归门禁

改动脚本后跑一遍（退出码非 0 = 有回归）：

```bash
python tests/test_smartedu.py
```

断言写的是「结构对不对」而不是「有没有崩」，覆盖页范围解析、文件名安全化、检索过滤、
OCR 行聚合与页码拆分、标题定位、CLI 边界（非 PDF / 加密 PDF / 非法 DPI / 空输出）、
下载完整性（截断响应不得当成成功）、OCR 并发临时文件唯一性。

自带样本目录时还会跑真实教材的书书签回归：

```bash
SMARTEDU_BOOK_DIR=/path/to/教学资料 python tests/test_smartedu.py
```

变异自检（把某条断言的期望翻转，确认门禁确实会红）：

```bash
MUTATE=dl/trunc-rejected python tests/test_smartedu.py
```

---

## 工作原理

三个公开只读接口，全部免鉴权：

```
① 教材总索引（检索用）
   https://s-file-1.ykt.cbern.com.cn/zxx/ndrs/resources/tch_material/version/data_version.json
   → 4 个分片 part_100~103.json，共 3565 条教材记录

② 单本教材详情（取 PDF 直链）
   https://s-file-{1|2|3}.ykt.cbern.com.cn/zxx/ndrv2/resources/tch_material/details/{contentId}.json
   → ti_items[].ti_storages[] 里 .pdf 那条是原书

③ PDF 文件直链
   https://r{1|2|3}-ndr.ykt.cbern.com.cn/edu_product/esp/assets/{contentId}.pkg/{文件名}.pdf
```

**两个关键细节：**

1. 详情接口路径是 `ndrv2` + `details`（复数），跟列表接口的 `ndrs` 不一样，写错直接 403。
2. 详情里给的 host 是 `r*-ndr-private`（需登录，401）。把 `-ndr-private.` 换成 `-ndr.` 就是公开 CDN，免登录直下。

**标签维度**（教材记录用 `tag_list[]` 携带）：

| tag_dimension_id | 含义 | 示例 |
|---|---|---|
| `zxxxd` | 学段 | 小学 / 初中 / 高中 |
| `zxxnj` | 年级 | 四年级 |
| `zxxcc` | 册次 | 上册 / 下册 |
| `zxxbb` | 版本 | 人教版（主编：吴欣）/ 统编版 |
| `zxxxk` | 学科 | 数学 / 语文 / 英语 |

详见 `skills/smartedu-download/references/endpoints.md`。

---

## 已知限制

| 现象 | 原因 | 处理 |
|---|---|---|
| `--version 人教版` 查语文是 0 条 | 平台把语文标成**统编版**（人教社编），不是「人教版」 | 放宽一档：`--version 统编` |
| 小学英语出现两个「人教版」 | PEP（吴欣）与精通版（苗兴伟）是两套教材 | 看标题区分，或用 `--version 吴欣` / `--version 苗兴伟` |
| 某些书下载 401 / 403 | 该书的**源 PDF** 在公开 CDN 没有副本（网页端需登录），但**页面图**是公开的 | 脚本自动兜底：下载全部页面图合成 A4 PDF，并标注「图片版（无文本层）」 |
| 图片版 PDF 搜不到字 | 图片 PDF 没有文本层 | 需要出题/检索时先 OCR；或用浏览器登录平台手动下载带文本层的原版 |
| `basic.smartedu.cn` 页面路由 403 | 平台 WAF 拦截脚本请求 | 不要抓页面 HTML，走上面的数据接口 |

**实测差异（2026-11）**：人教版数学四年级上册源 PDF 公开可下、15MB、**带文本层**；人教版英语 PEP 四年级上册源 PDF 需登录，脚本自动合成了 94 页图片版。

---

## 目录结构

```
Textbooks_download/
├── README.md                       # 本文件（人类 + agent 通用说明）
├── AGENTS.md                       # 给读 AGENTS.md 的 agent（Codex/OpenCode/Cline…）
├── install.ps1 / install.sh        # 一键装进各 agent 的技能目录
├── .github/copilot-instructions.md # GitHub Copilot
├── .cursor/rules/                  # Cursor
├── skills/smartedu-download/
│   ├── SKILL.md                    # 技能说明：触发条件、执行流程、失败处理
│   ├── scripts/smartedu.py         # 检索/下载/详情 CLI
│   └── references/endpoints.md     # 接口速查与踩坑记录
└── 教学资料/                        # 下载产物（.gitignore 已排除）
```

---

## 合规与免责

- 本工具只下载**国家中小学智慧教育平台**公开发布的电子教材，供**个人学习与教学准备**使用。请遵守平台使用协议，不批量囤积、不再分发。
- 教材著作权归各出版社所有（人民教育出版社等）。本仓库**不含任何教材文件**，只提供下载工具。
- 平台接口与路径可能变更，接口细节记录在 `references/endpoints.md`，失效时按该文档重新定位。
- 本仓库未附开源许可证，默认保留全部权利。若要让他人合法复用，请自行添加 LICENSE（如 MIT / Apache-2.0）。
