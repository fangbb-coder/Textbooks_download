---
name: smartedu-download
description: Search and download free official electronic textbooks (PDF) from 国家中小学智慧教育平台 (basic.smartedu.cn). Use when the user wants to 下载/查找 电子教材、教科书、课本、教科书PDF、备课资源 for 小学/初中/高中 — e.g. "帮我下载人教版小学四年级上册数学电子教材"、"统编版四年级上册语文电子课本"、"国家智慧教育平台教材下载". Covers 教材 PDF only; not 课程教学视频、课后服务资源、习题资源, and not general web search.
descriptions:
  zh-Hans: "国家中小学智慧教育平台电子教材检索与下载：先确认出版社/主编/册次，检索后把候选发给用户确认，确认后再把 PDF 下载到指定目录。"
displayNames:
  zh-Hans: "智慧教育教材下载"
---

# 国家中小学智慧教育平台教材下载

按「学段 / 年级 / 学科 / 版本 / 册次」定位平台上的官方电子教材，核对版本后下载 PDF 到指定目录。
全部走平台公开数据接口：不需要登录、不需要 Selenium、不打开浏览器。

## 执行流程

### 0. 先补齐版本信息（缺信息先问用户，不要替用户猜）

用户说「下载某某教材」时，先确认这几项：

| 字段 | 示例 | 缺了会怎样 |
|---|---|---|
| 学段 + 年级 | 小学 四年级 | 跨学段同名 |
| 学科 | 数学 / 语文 / 英语 | 关键字段 |
| 册次 | 上册 / 下册 | 一学年两本，最容易下错 |
| **版本（出版社 + 主编）** | 人教版（吴欣）/ 冀教版 / 统编版 | 同一册多个版本，内容完全不同 |

平台的版本标签格式是 `人教版（主编：吴欣）`——**出版社和主编要一起看**才能锁定唯一一本。
小学英语尤其要区分：人教 **PEP**（吴欣）与人教 **精通**（苗兴伟）是两套不同的教材。

缺版本信息时：先 `search` 检索，把同册次的全部版本列出来，用 `ask_user` 让用户选。

问法示例：「小学英语平台上有两套——人教 PEP（吴欣）和人教精通版（苗兴伟），要哪套？册次是上册吗？」

### 1. 按确认后的条件检索

`--version` 是子串匹配，所以可以用主编名精确锁定：`--version 吴欣`。

### 2. **把候选发给用户确认（必做，确认后才下载）**

检索命中后，先把候选表发给用户，不要直接开下：

| 版本 | 主编 | 出版社 | 册次 | 页数 | 大小 | contentId |
|---|---|---|---|---|---|---|
| 人教版（吴欣） | 吴欣 | 人民教育出版社 | 上册 | 94 | 18.7MB | be6e00c8… |

- 命中多条 → 用 `ask_user` 让用户选具体哪一本；
- 命中唯一一条 → 也要把「将要下载的那本」列给用户过目，认可再下；
- 一次下多本 → 先把整张候选表发确认，拿到确认再批量下。

### 3. 下载到用户指定目录

没有指定就用当前工作区下新建的「教学资料」文件夹。

### 4. 校验与回报

- 回报：文件绝对路径、大小（MB）、页数。脚本已内置 %PDF 魔数校验与页数统计。
- 需要视觉确认时，用 read 工具打开该 PDF 的第 1 页看封面，确认确实是目标教材。
- 若脚本输出「页面图合成版」警告，必须在回复里说明：**该 PDF 无文本层**，检索/出题需先 OCR。
- **交付前确认文件名不含空格与全角括号**（交付链接对这两类字符敏感，会显示「文件不存在」）。

### 5. 后续整理（可选）

出题、提取知识点、生成练习卷时，用已下载的本地 PDF 配合 `minimax-pdf` / `minimax-docx` / `word:docx`，不要重新下载。

## 给用户的请求模板

用户自己发起请求时，推荐把「版本 + 主编 + 册次 + 存放目录」一次说清，能省掉一轮问答：

```
帮我下载人教版（主编吴欣）小学四年级上册《英语》电子教材，
先到国家中小学智慧教育平台检索并核对版本和册次，把候选发我确认，
确认后下载到 D:\教学资料。
```

要素：版本（出版社+主编）/ 学段年级 / 学科 / 册次 / 目标目录 / 要确认。

## 命令（Windows / macOS / Linux）

脚本位于**本技能目录下的 `scripts/smartedu.py`**，纯 Python 标准库、无第三方依赖，`python`（或 `py`）即可运行。
Windows 用反斜杠路径与 `py` 命令，macOS / Linux 用正斜杠路径与 `python3`；其余子命令与参数完全一致。

先把技能目录赋给变量，再调用——不同 agent 的安装位置不同，**用实际安装路径替换**：

```powershell
$SKILL = "$HOME\.minimax\skills\smartedu-download"   # 按实际安装位置改
```

| Agent | 技能目录 |
|---|---|
| MiniMax Code (MCode) | `~/.minimax/skills/smartedu-download/` |
| Claude Code | `~/.claude/skills/smartedu-download/` 或仓库内 `.claude/skills/smartedu-download/` |
| OpenCode | `~/.config/opencode/skill/smartedu-download/` |
| 其它 agent | 见仓库 README 的「各 AI Agent 适配」一节，或用 `install.ps1` / `install.sh` 自动安装 |

检索教材：

```powershell
python "$SKILL\scripts\smartedu.py" search `
  --stage 小学 --grade 四年级 --subject 数学 --version 人教版 --volume 上册
```

下载（按条件，默认只下第一条匹配）：

```powershell
python "$SKILL\scripts\smartedu.py" download `
  --stage 小学 --grade 四年级 --subject 数学 --version 人教版 --volume 上册 `
  --out "D:\教学资料"
```

批量下载（同一条件下全部命中项）与指定书号下载：

```powershell
python "$SKILL\scripts\smartedu.py" download --grade 四年级 --volume 上册 --subject 语文 --version 统编 --all --out "D:\教学资料"
python "$SKILL\scripts\smartedu.py" download --id 654e3d1e-c995-4340-81c5-abd7881d835b --out "D:\教学资料"
```

macOS / Linux 用 `python3` 与正斜杠路径即可，脚本本身跨平台。

其它子命令与开关：

| 命令 | 用途 |
|---|---|
| `search` | 检索。`--stage/--grade/--subject/--version/--publisher/--volume/--q` 可任意组合，`--json` 输出机器可读结果，`--limit N` 控制条数 |
| `download` | 下载。`--out` 目录、`--all` 全部命中、`--id` 指定 contentId 或**详情页 URL**、`--dry-run` 只打印直链 |
| `info <contentId\|URL>` | 单本详情：状态、标签、PDF 直链 |
| `doctor` | 环境自检：Python 版本 / 缓存目录可写 / 索引条数 / 接口可达 / PyMuPDF 是否安装 |

全平台索引（学段/年级/学科/版本/册次）已缓存在 `%LOCALAPPDATA%\smartedu-cache`（Linux/macOS 为 `~/.cache/smartedu-download`），24 小时自动刷新一次；加 `--refresh` 强制更新；用环境变量 `SMARTEDU_CACHE` 可改缓存位置。

**其它行为：**

- `--id` 可直接粘平台详情页 URL，会自动从中解析 contentId。
- `--publisher` 按出版社过滤（标签里的「版本」不含出版社，很多老师只记得出版社名）。
- 下载带 **Range 断点续传**：大文件被截断会自动续传，完成后才落盘，中断留下 `.part` 残留，下次继续。
- 排障先跑 `doctor`，它会一次报出缓存、索引、接口、依赖的状态。

## 失败处理

| 现象 | 原因 | 处理 |
|---|---|---|
| 检索 0 条 | 版本名写法不一致（如平台写「人教版」，用户说「人教」） | 去掉 `--version` 放宽一档再查，用标题/年级/册次定位 |
| 下载 401 / 403 | 该书的**源 PDF** 在公开 CDN 上没有副本（网页端需登录才可看），但**页面图**是公开的 | 脚本会自动兜底：下载全部页面图并合成 A4 PDF，输出会标注「页面图合成版（无文本层）」。要带文本层的原版，就用浏览器打开 `detailUrl` 登录后手动下载 |
| 下载 403 / 连接超时 | 平台 WAF 拦截或网络问题 | 用 `info` 拿直链，在浏览器里打开；或稍后重试 |
| 资源无 PDF | 该条目是视频/音频类资源 | 明确告知用户本技能只覆盖电子教材 PDF |

## 边界

- 只处理**电子教材 PDF**。课程教学视频、课后服务、实验教学、习题资源不在本技能范围内。
- **下载前必须先把候选发给用户确认**（版本 / 主编 / 出版社 / 册次 / 页数 / 大小 / contentId），确认后再下。不要替用户做版本决定。
- 资源属教育部国家中小学智慧教育平台，仅用于个人学习与教学准备，遵守平台使用协议，不批量囤积或再分发。
- 下载下来的文件名会被清理成**无空格、无全角括号**的形式（`人教版_英语_四年级_上册_<id>_图片版.pdf`），保证交付链接可点。

## 接口速查

见 `references/endpoints.md`（三个端点、字段映射、PDF 直链构造规则）。
