#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""国家中小学智慧教育平台（basic.smartedu.cn）教材检索与 PDF 下载。

只用标准库，无第三方依赖。Windows 下用 python 或 py 调用。

子命令:
  search    按学段/年级/学科/版本/册次/关键词检索教材
  download  按 contentId 或检索条件下载教材 PDF
  info      查看单本教材的详细信息（含直链）
"""
import argparse
import io
import json
import os
import re
import shutil
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
HEADERS = {
    "User-Agent": UA,
    "Referer": "https://basic.smartedu.cn/",
    "Origin": "https://basic.smartedu.cn",
    "Accept-Language": "zh-CN,zh;q=0.9",
}
VERSION_URL = ("https://s-file-1.ykt.cbern.com.cn/zxx/ndrs/resources/"
               "tch_material/version/data_version.json")
DETAIL_URL = ("https://s-file-{host}.ykt.cbern.com.cn/zxx/ndrv2/resources/"
              "tch_material/details/{cid}.json")
CACHE_TTL = 24 * 3600
SAMPLE_ID = "654e3d1e-c995-4340-81c5-abd7881d835b"


def cache_dir():
    """缓存目录：Windows 用 %LOCALAPPDATA%，POSIX 用 ~/.cache；可用 SMARTEDU_CACHE 覆盖。"""
    override = os.environ.get("SMARTEDU_CACHE")
    if override:
        return override
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        return os.path.join(base, "smartedu-cache")
    base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return os.path.join(base, "smartedu-download")

TAG_DIMS = {
    "zxxxd": "学段",
    "zxxnj": "年级",
    "zxxcc": "册次",
    "zxxbb": "版本",
    "zxxxk": "学科",
}


def http_get(url, timeout=90):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def cache_file(name):
    return os.path.join(cache_dir(), name)


def load_index(refresh=False):
    """拉取教材总索引，带本地缓存。返回 (records, meta)。"""
    os.makedirs(cache_dir(), exist_ok=True)
    ver = json.loads(http_get(VERSION_URL).decode("utf-8"))
    parts = [u.strip() for u in ver.get("urls", "").split(",") if u.strip()]
    meta_path = cache_file("index_meta.json")
    meta = {}
    if os.path.exists(meta_path) and not refresh:
        try:
            with open(meta_path, encoding="utf-8") as fh:
                meta = json.load(fh)
        except Exception:
            meta = {}
    fresh = (time.time() - meta.get("ts", 0) < CACHE_TTL
             and meta.get("module_version") == ver.get("module_version"))
    records = []
    if fresh:
        try:
            for part in parts:
                path = cache_file(os.path.basename(part))
                with open(path, encoding="utf-8") as fh:
                    records += json.load(fh)
            return records, ver
        except Exception:
            records = []
    for part in parts:
        data = json.loads(http_get(part).decode("utf-8"))
        path = cache_file(os.path.basename(part))
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False)
        records += data
    with open(meta_path, "w", encoding="utf-8") as fh:
        json.dump({"ts": time.time(), "module_version": ver.get("module_version")},
                  fh)
    return records, ver


def title_of(rec):
    return (rec.get("global_title") or {}).get("zh-CN") or rec.get("title") or ""


def tags_of(rec):
    out = {}
    for tag in rec.get("tag_list") or []:
        dim = tag.get("tag_dimension_id")
        if dim in TAG_DIMS:
            out[TAG_DIMS[dim]] = tag.get("tag_name") or ""
    return out


def publisher_of(rec):
    names = [p.get("name") for p in (rec.get("provider_list") or []) if p.get("name")]
    if names:
        return names[0]
    prov = rec.get("provider")
    if isinstance(prov, dict):
        return prov.get("name") or ""
    if isinstance(prov, str):
        return prov
    return ""


def status_of(rec):
    rc = rec.get("resource_custom_properties") or {}
    cp = rec.get("custom_properties") or {}
    return rc.get("audit_status") or cp.get("audit_status") or rec.get("status") or ""


def size_mb(rec):
    cp = rec.get("custom_properties") or {}
    try:
        return round(int(cp.get("size") or 0) / 1048576.0, 1)
    except Exception:
        return 0.0


def human_bytes(n):
    return "%.1fMB" % (n / 1048576.0)


def extract_content_id(value):
    """接受 contentId 或 basic.smartedu.cn 详情页 URL。"""
    if not value:
        return None
    value = value.strip()
    m = re.search(r"contentId=([0-9a-fA-F-]{36})", value)
    if m:
        return m.group(1)
    if re.fullmatch(r"[0-9a-fA-F-]{36}", value):
        return value
    return None


def _pdf_complete(path):
    """PDF 完整性粗判：正常 PDF 结尾有 %%EOF。"""
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as fh:
            fh.seek(max(0, size - 8192))
            return b"%%EOF" in fh.read()
    except Exception:
        return False


def download_with_resume(url, dest, timeout=180, progress=True):
    """带 Range 断点续传的下载；大文件被截断时自动续传，完成后才落到 dest。

    PDF 额外做尾部 %%EOF 完整性校验：服务器返回 206 但不给 Content-Length 时，
    光看字节数无法判断是否收满，靠完整性校验兜住，不把截断文件当成功。
    """
    part = dest + ".part"
    is_pdf = dest.lower().endswith(".pdf")
    for attempt in range(6):
        have = os.path.getsize(part) if os.path.exists(part) else 0
        headers = dict(HEADERS)
        if have:
            headers["Range"] = "bytes=%d-" % have
        try:
            resp = urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout)
        except Exception:
            if attempt == 5:
                raise
            time.sleep(1)
            continue
        with resp:
            status = getattr(resp, "status", 200)
            clen = int(resp.headers.get("Content-Length") or 0)
            total = None
            if have and status == 206:
                mode, done = "ab", have
                # 206 的总长度优先从 Content-Range 取，其次才用 Content-Length
                m = re.search(r"/(\d+)\s*$", resp.headers.get("Content-Range") or "")
                if m:
                    total = int(m.group(1))
                elif clen:
                    total = have + clen
            else:
                mode, done = "wb", 0
                if clen:
                    total = clen
            read_error = None
            with open(part, mode) as out:
                while True:
                    try:
                        chunk = resp.read(262144)
                    except Exception as exc:
                        read_error = exc
                        break
                    if not chunk:
                        break
                    out.write(chunk)
                    done += len(chunk)
                    if total and progress:
                        sys.stdout.write(chr(13) + "    %5.1f%%  %s/%s" % (
                            done * 100.0 / total, human_bytes(done), human_bytes(total)))
                        sys.stdout.flush()
            if progress:
                sys.stdout.write(chr(13) + chr(10))
            if read_error is not None:
                # 连接中途断开：保留 .part，下一轮用 Range 续传
                time.sleep(1)
                continue
            if total is not None and done < total:
                time.sleep(1)
                continue           # 未收满 → 下一轮用 Range 续传
            if is_pdf and not _pdf_complete(part):
                time.sleep(1)
                continue           # 截断的响应 → 不落盘，重试
            os.replace(part, dest)
            return done
    raise RuntimeError("下载未完成且续传失败")


def _strip_ws(s):
    return re.sub(r"\s+", "", s or "")


def _page_lines(doc, index):
    """某页的所有文本行。"""
    out = []
    try:
        data = doc[index].get_text("dict")
    except Exception:
        return out
    for block in data.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            txt = "".join(s.get("text", "") for s in line.get("spans", []))
            if txt.strip():
                out.append(txt)
    return out


TOC_HINT = re.compile(r"^[^0-9]{2,48}[.．·‧…・\s]{1,}\d{1,4}$")


def _toc_pages(doc):
    """找出目录页。

    两种版式：
      1) 文字目录——行内「标题 + 引导点 + 页码」，按命中行数判定连续页；
      2) 图解目录——整页只有「目录」二字（数学四上），按标题页判定。
    """
    n = min(doc.page_count, 40)
    marked, dense = [], []
    for i in range(n):
        lines = _page_lines(doc, i)
        if any(_strip_ws(ln) == "目录" for ln in lines):
            marked.append(i)
        if sum(1 for ln in lines if TOC_HINT.match(ln.strip())) >= 3:
            dense.append(i)
    best, cur = [], []
    for i in dense:
        if cur and i != cur[-1] + 1:
            if len(cur) > len(best):
                best = cur
            cur = []
        cur.append(i)
    if len(cur) > len(best):
        best = cur
    if marked:
        near = set(marked)
        for i in dense:
            if any(abs(i - m) <= 2 for m in marked):
                near.add(i)
        return sorted(near)
    return best


GROUP_WORDS = {
    "阅读", "习作", "口语交际", "交流平台", "综合学习", "回顾与思考",
    "积累与运用", "语文园地", "快乐读书吧", "例文", "写作", "主题阅读",
    "拓展阅读", "单元复习", "复习", "小结",
}
UNIT_RE = re.compile(r"^第[一二三四五六七八九十百零]+单元")
UNIT_EN_RE = re.compile(r"^(unit|module)\s*\d+", re.I)
SECTION_RE = re.compile(r"^(appendix|revision|review|index|glossary)\b", re.I)
LEADER_RE = re.compile(r"[.．·‧…・]{2,}")
SPACE_RE = re.compile(r"[\s\u00a0\u2000-\u200f\u3000]+")


def _is_leader(text):
    """是否是引导点 / 空白（不是标题文字）。"""
    s = (text or "").strip()
    if not s:
        return True
    return all(c in ".．·‧…・" for c in s)


def _toc_lines(doc, pg):
    """把目录页拆成行级记录：文字、字号、缩进 x、是否带页码。"""
    try:
        data = doc[pg].get_text("dict")
    except Exception:
        return []
    out = []
    for bi, block in enumerate(data.get("blocks", [])):
        if block.get("type") != 0:
            continue
        for li, line in enumerate(block.get("lines", [])):
            spans = line.get("spans", [])
            if not spans:
                continue
            texts = [s.get("text", "") for s in spans]
            last = texts[-1].strip()
            has_page = last.isdigit() and len(last) <= 4
            body = spans[:-1] if has_page else spans
            meaningful = [s for s in body if not _is_leader(s.get("text", ""))]
            if not meaningful:
                continue
            raw = LEADER_RE.sub("", "".join(s.get("text", "") for s in body))
            rec = _record_from_text(
                pg, raw, int(last) if has_page else None,
                round(meaningful[-1].get("size", 0), 1),
                round(min(s.get("bbox", [0, 0, 0, 0])[0] for s in meaningful), 1),
                block=bi, line=li)
            if rec:
                out.append(rec)
    return out


OCR_NOISE_WORDS = ("仅供个人学习", "未经授权", "出版社", "义务教育教科书",
                   "教科书", "版权", "印刷", "ISBN")


def _is_noise(r, ocr=False):
    """目录页里的水印、页脚说明、目录大标题等非条目行。

    OCR 路径（ocr=True）不能靠「长度 > 8」判噪声：识别质量差时标题会丢掉页码，
    真正的条目名（如 Unit 1 Helping at home）也会被误删。改为只按水印关键词过滤。
    """
    name = r["name"]
    if not name:
        return True
    if "仅供个人学习" in name or "未经授权" in name:
        return True
    if name == "目录":
        return True
    if ocr:
        if any(w in name for w in OCR_NOISE_WORDS):
            return True
        return len(name) > 60
    return len(name) > (40 if r["own_printed"] else 8)


def _merge_parts(parts):
    """把被折行拆开的标题合并成一条（如「我和」+「过一天」）。"""
    out = dict(parts[0])
    out["name"] = "".join(p["name"] for p in parts)
    out["label"] = ("%s%s %s" % (out["num"], out["star"], out["name"])) if out["num"] else out["name"]
    out["own_printed"] = parts[-1]["own_printed"]
    out["size"] = max(p["size"] for p in parts)
    out["x0"] = min(p["x0"] for p in parts)
    out["kind"] = "item"
    return out


def _assign_levels(entries):
    """按目录栏位缩进定层级：单元=1；分组标题与◎栏目=2；顶格条目=2；其余=3。"""
    by_page = {}
    for e in entries:
        by_page.setdefault(e["page"], []).append(e)
    for items in by_page.values():
        xs = sorted({e["x0"] for e in items})
        clusters = []
        cur = [xs[0]]
        for x in xs[1:]:
            if x - cur[-1] > 40:
                clusters.append(cur)
                cur = [x]
            else:
                cur.append(x)
        clusters.append(cur)
        left = {}
        for c in clusters:
            for x in c:
                left[x] = c[0]
        for e in items:
            if e["kind"] == "unit":
                e["level"] = 1
            elif e["kind"] in ("group", "circle"):
                e["level"] = 2
            elif abs(e["x0"] - left[e["x0"]]) < 2.5:
                e["level"] = 2
            else:
                e["level"] = 3


def _parse_text_toc(doc, pages):
    """解析目录页 -> 条目列表。

    实测排版（人教语文四上）：
      ['第一单元' 13] | ['...' 13] | ['1' 13]                              单元，有页码
      ['阅读' 11.5] | ['\u2009' 11.5]                                      分组标题，无页码
      ['\u2003' 13] | ['1\t' 13] | ['观潮' 13] | ['...' 13] | ['2' 13]    课文，带课号
      ['\u2003' 13] | [' ' 12] | ['秋晚的江上' 12] | ['...' 13] | ['7' 13] 子课文
      ['\t' 13] | ['◎' 13] | ['语文园地' 13] | ['...' 13] | ['11' 13]

    层级不靠字号（单元与课文同为 13pt），靠「单元标记 / 分组标题 / ◎ / 栏位缩进」。
    返回 (entries, toc_end)；entries 为 dict 列表。
    """
    recs = []
    for pg in pages:
        recs.extend(_toc_lines(doc, pg))
    recs = [r for r in recs if not _is_noise(r)]
    if not recs:
        return [], 0
    _classify_records(recs)
    return _finalize_entries(recs)


CN_NUM = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
          "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}


def _numeric_lines(doc, pg):
    """页面上独立成行的页码及其位置。"""
    out = []
    try:
        data = doc[pg].get_text("dict")
    except Exception:
        return out
    for block in data.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            spans = line.get("spans", [])
            if not spans:
                continue
            flat = _strip_ws("".join(s.get("text", "") for s in spans))
            if flat.isdigit() and len(flat) <= 4:
                bbox = line.get("bbox") or (0, 0, 0, 0)
                out.append({"x0": bbox[0], "text": flat,
                            "yc": (bbox[1] + bbox[3]) / 2.0})
    return out


def _graphical_pages(doc, marked):
    """图解目录页：「目录」标题页 + 紧随其后、页码右对齐成列的续页。"""
    out = list(marked)
    for m in marked:
        for p in (m + 1, m + 2):
            if p >= doc.page_count or p in out:
                continue
            nums = _numeric_lines(doc, p)
            if len(nums) < 3:
                continue
            xs = [n["x0"] for n in nums]
            if max(xs) - min(xs) > 25:      # 页码不成列 -> 不是目录页
                continue
            out.append(p)
    return sorted(out)


def _parse_graphical_toc(doc, pages):
    """图解/表格式目录。

    例：人教数学四上——圆形徽标「一」、右侧标题「万以上数的认识」、最右页码「1」，
    三者是彼此独立的文本块，只能靠纵向位置对齐。
    """
    entries = []
    for pg in pages:
        titles, nums, marks = [], [], []
        try:
            data = doc[pg].get_text("dict")
        except Exception:
            continue
        for block in data.get("blocks", []):
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                spans = line.get("spans", [])
                if not spans:
                    continue
                flat = _strip_ws("".join(s.get("text", "") for s in spans))
                if not flat or flat == "目录" or "仅供个人学习" in flat:
                    continue
                bbox = line.get("bbox") or (0, 0, 0, 0)
                item = {"text": flat, "x0": bbox[0], "y0": bbox[1],
                        "yc": (bbox[1] + bbox[3]) / 2.0,
                        "h": max(1.0, bbox[3] - bbox[1]),
                        "size": max(s.get("size", 0) for s in spans)}
                if flat.isdigit() and len(flat) <= 4:
                    nums.append(item)
                elif flat in CN_NUM:
                    marks.append(item)
                else:
                    titles.append(item)
        if not titles or not nums:
            continue
        sizes = sorted(t["size"] for t in titles)
        med = sizes[len(sizes) // 2]
        badges = [m for m in marks if m["size"] > med]
        titles = [t for t in titles if t["size"] >= med - 2]
        for t in sorted(titles, key=lambda x: x["y0"]):
            tol = max(6.0, 0.5 * t["h"])
            cands = [n for n in nums
                     if abs(n["yc"] - t["yc"]) <= tol and n["x0"] > t["x0"] + 20]
            if not cands:
                continue
            n = min(cands, key=lambda x: abs(x["yc"] - t["yc"]))
            above = [b for b in badges if b["y0"] <= t["y0"] + 3]
            unit = max(above, key=lambda x: x["y0"])["text"] if above else None
            entries.append({"page": pg, "kind": "item", "name": t["text"],
                            "label": t["text"], "own_printed": int(n["text"]),
                            "unit": unit, "size": t["size"], "x0": t["x0"]})
    return entries


def _assemble_graphical(entries):
    """把图解目录条目组装成「单元 -> 课题」两级结构。"""
    out = []
    cur = None
    for e in entries:
        u = e.get("unit")
        if u and u != cur:
            cur = u
            name = "第%s单元" % u
            out.append({"kind": "unit", "level": 1, "name": name, "label": name,
                        "own_printed": e["own_printed"], "printed": e["own_printed"],
                        "verify": False, "size": e["size"], "x0": e["x0"], "page": e["page"]})
        out.append({"kind": "item", "level": 2, "name": e["name"], "label": e["label"],
                    "own_printed": e["own_printed"], "printed": e["own_printed"],
                    "verify": True, "size": e["size"], "x0": e["x0"], "page": e["page"]})
    return out


def parse_toc(doc):
    """解析目录页 -> 条目列表。

    支持两种版式：
      1) 文字目录（人教语文四上）——行内「标题 + 引导点 + 页码」，两栏排版；
      2) 图解目录（人教数学四上）——徽标/标题/页码各占独立文本块，纵向对齐。
    返回 (entries, toc_end)；entries 为 dict 列表。
    """
    pages = _toc_pages(doc)
    if not pages:
        return [], 0
    entries = _parse_text_toc(doc, pages)
    used = list(pages)          # 实际解析过的目录页
    got = [e for e in entries if e.get("own_printed") is not None]
    if len(got) < 3:
        marked = [p for p in pages if any(_strip_ws(ln) == "目录" for ln in _page_lines(doc, p))]
        gpages = _graphical_pages(doc, marked) if marked else []
        g = _assemble_graphical(_parse_graphical_toc(doc, gpages))
        if len([e for e in g if e.get("own_printed") is not None]) > len(got):
            entries = g
            used = gpages
    # toc_end 必须覆盖所有解析过的目录页：图解目录跨页时，
    # 少了它会把「目录续页」当正文，标题在目录页也出现时书签会指回目录页
    return entries, (max(used) + 1 if used else 0)


def _record_from_text(page, raw, printed, size, x0, block=0, line=0, keep_space=False):
    """把一行原始文字变成目录条目记录（PDF 文本层与 OCR 结果共用同一套字段）。"""
    if keep_space:
        flat = re.sub(r"[\u00a0\u2000-\u200f\u3000]+", " ", raw).replace("◎", "").strip()
    else:
        flat = SPACE_RE.sub("", raw).replace("◎", "")
    m = re.match(r"^(\d+)(\*?)(.*)$", flat)
    num = m.group(1) if m else ""
    star = m.group(2) if m else ""
    name = (m.group(3) if m else flat).strip()
    if not name:
        return None
    label = ("%s%s %s" % (num, star, name)) if num else name
    return {
        "page": page, "block": block, "line": line,
        "label": label, "name": name, "num": num, "star": star,
        "own_printed": printed,
        "circle": "◎" in raw,
        "size": round(size, 1), "x0": round(x0, 1),
    }


def _classify_records(recs):
    """给目录记录分类：unit / circle / group / item / wrap。

    层级不靠字号（人教教材里单元与课文同为 13pt），靠「单元标记 / 分组标题 / ◎ / 课号」。
    """
    for i, r in enumerate(recs):
        if UNIT_RE.match(r["name"]) or UNIT_EN_RE.match(r["name"]):
            r["kind"] = "unit"
        elif SECTION_RE.match(r["name"]):
            r["kind"] = "unit"
        elif r["circle"]:
            r["kind"] = "circle"
        elif r["name"] in GROUP_WORDS:
            r["kind"] = "group"
        elif r["own_printed"] is not None:
            r["kind"] = "item"
        elif r["size"] < 12.5:
            r["kind"] = "group"
        else:
            prev = recs[i - 1] if i else None
            r["kind"] = "wrap" if (prev and prev["kind"] == "group") else "group"


def _finalize_entries(recs):
    """合并折行标题 -> 定层级 -> 分组标题借用其后条目的页码。"""
    entries = []
    i = 0
    while i < len(recs):
        r = recs[i]
        if r["kind"] == "wrap":
            parts = [r]
            j = i + 1
            while j < len(recs) and recs[j]["kind"] == "wrap":
                parts.append(recs[j])
                j += 1
            if j < len(recs) and recs[j]["own_printed"] is not None:
                parts.append(recs[j])
                entries.append(_merge_parts(parts))
                i = j + 1
                continue
            r["kind"] = "group"
        entries.append(r)
        i += 1
    _assign_levels(entries)
    for e in entries:
        e["printed"] = e["own_printed"]
        e["verify"] = e["own_printed"] is not None
    for i, e in enumerate(entries):
        if e["printed"] is None:
            for j in range(i + 1, len(entries)):
                if entries[j]["printed"] is not None:
                    e["printed"] = entries[j]["printed"]
                    break
    return entries


OCR_TOC_WORDS = ("目录", "contents", "tableofcontents", "目錄")


def _ocr_rows(items):
    """把 OCR 结果按行聚合（纵向重叠超过一半算同一行）。"""
    boxes = [(it["box"], it["text"]) for it in items if it.get("box") and it.get("text")]
    boxes.sort(key=lambda b: (b[0][1] + b[0][3]) / 2.0)
    rows = []
    for box, text in boxes:
        y0, y1 = box[1], box[3]
        hit = None
        for row in rows:
            overlap = min(y1, row["y1"]) - max(y0, row["y0"])
            if overlap > 0.5 * max(1.0, min(y1 - y0, row["y1"] - row["y0"])):
                hit = row
                break
        if hit is None:
            rows.append({"y0": y0, "y1": y1, "cells": [(box, text)]})
        else:
            hit["cells"].append((box, text))
            hit["y0"] = min(hit["y0"], y0)
            hit["y1"] = max(hit["y1"], y1)
    rows.sort(key=lambda r: r["y0"])
    return rows


def _ocr_records(page, items, dpi):
    """OCR 结果 -> 目录条目记录（字段与 _toc_lines 一致）。

    行内最右侧的纯数字当作印刷页码；行高换算成近似字号（用于层级判定）。
    """
    out = []
    for ri, row in enumerate(_ocr_rows(items)):
        cells = sorted(row["cells"], key=lambda c: c[0][0])
        printed = None
        if len(cells) > 1:
            tail = cells[-1][1].strip()
            if tail.isdigit() and len(tail) <= 4:
                printed = int(tail)
                cells = cells[:-1]
        raw = " ".join(c[1].strip() for c in cells)
        raw = re.sub(r"\s{2,}", " ", raw).strip()
        if not raw:
            continue
        if printed is None:
            # 识别质量差时页码会粘在标题尾巴上（如 "…community38"），把它拆出来
            m = re.match(r"^(.*\D)(\d{1,4})$", raw)
            if m and not m.group(1).endswith(" "):
                raw = m.group(1).strip()
                printed = int(m.group(2))
        h = max(c[0][3] - c[0][1] for c in cells)
        # PP-OCR 的检测框纵向留白较大，0.45 是按实测校准的字号换算系数
        size = h * 72.0 / float(dpi) * 0.45
        x0 = min(c[0][0] for c in cells)
        rec = _record_from_text(page, raw, printed, size, x0, block=0, line=ri,
                                keep_space=True)
        if rec:
            out.append(rec)
    return out


def _ocr_toc_pages(ocr_pages):
    """从 OCR 结果里找目录页（页面上有「目录」或「Contents」）。"""
    out = []
    for pno, items in sorted(ocr_pages.items()):
        for it in items:
            t = _strip_ws(it.get("text") or "").lower()
            if t in OCR_TOC_WORDS:
                out.append(pno)
                break
    return out


def _parse_ocr_toc(ocr_pages, dpi):
    """用 OCR 识别结果解析目录 -> 条目列表（与文本层解析同一套判定规则）。"""
    pages = _ocr_toc_pages(ocr_pages)
    if not pages:
        return [], 0
    recs = []
    for pg in pages:
        recs.extend(_ocr_records(pg, ocr_pages.get(pg, []), dpi))
    recs = [r for r in recs if not _is_noise(r, ocr=True)]
    recs = [r for r in recs if _strip_ws(r["name"]).lower() not in OCR_TOC_WORDS]
    if not recs:
        return [], 0
    _classify_records(recs)
    entries = _finalize_entries(recs)
    # OCR 目录里没有页码的条目，只有已知分组词才留（其余是页眉/出版社字样等噪声）
    entries = [e for e in entries
               if not (e["kind"] == "group" and e["own_printed"] is None
                       and e["name"] not in GROUP_WORDS)]
    return entries, (max(pages) + 1 if pages else 0)


def _ocr_page_lines(ocr_pages, page_count):
    """OCR 结果 -> 每页的文本行列表（供页码定位用）。"""
    lines = []
    for i in range(page_count):
        lines.append([_strip_ws(it.get("text") or "") for it in ocr_pages.get(i, [])])
    return lines
def _title_on_page(title, lines, flat=None, loose=False):
    """标题是否出现在该页。

    三种情况：整行命中；被逐字拆行渲染（如单元封面「第」「一」「单」「元」）
    → 整页拼接后命中；标题被折成两段 → 按顺序在两行里找到。
    loose=True 时再放宽一档：标题被拆成多个词时，只要每个长词都出现在该页就算命中
    （OCR 结果里「Unit 1」「Helping at home」常是分开的两行）。
    """
    if not title:
        return False
    if any(title in ln for ln in lines):
        return True
    if flat and title in flat:
        return True
    if loose:
        low = re.sub(r"\s+", "", flat or "").lower()
        toks = [re.sub(r"\s+", "", t).lower() for t in title.split() if len(t) >= 3]
        if toks and all(t in low for t in toks):
            return True
    n = len(title)
    for cut in (n // 2, max(1, n // 3)):
        if cut >= n:
            continue
        parts = [title[:cut], title[cut:]]
        idx = 0
        ok = True
        for part in parts:
            found = False
            while idx < len(lines):
                if part in lines[idx]:
                    idx += 1
                    found = True
                    break
                idx += 1
            if not found:
                ok = False
                break
        if ok:
            return True
    return False


def _pdf_page_lines(doc):
    """PDF 文本层 -> 每页文本行（行内空白已去掉）。"""
    page_lines = []
    page_flat = []
    for i in range(doc.page_count):
        lines = [_strip_ws(l) for l in _page_lines(doc, i)]
        page_lines.append(lines)
        page_flat.append("".join(lines))
    return page_lines, page_flat


def _locate(page_lines, page_flat, entries, toc_end, loose=False):
    """把目录条目定位到正文页（0 基）。

    主用「印刷页码 + 偏移量」：目录里的页码是印刷页码，与 PDF 页序差一个常数，
    用中位数求出该偏移（排除书末索引造成的离群值），再逐条校验标题是否真在该页。
    """
    first = []
    for e in entries:
        hit = None
        if e["name"]:
            for i in range(toc_end, len(page_lines)):
                if _title_on_page(e["name"], page_lines[i], page_flat[i], loose):
                    hit = i
                    break
        first.append(hit)
    lim = int(len(page_lines) * 0.85)
    diffs = [first[i] - entries[i]["own_printed"]
             for i in range(len(entries))
             if first[i] is not None and entries[i]["own_printed"] is not None
             and first[i] < lim]
    offset = int(statistics.median(diffs)) if diffs else 0
    pages = []
    for i, e in enumerate(entries):
        printed = e.get("printed")
        cand = None
        if printed:
            c = printed + offset
            if 0 <= c < len(page_lines):
                if not e.get("verify"):
                    cand = c
                elif _title_on_page(e["name"], page_lines[c], page_flat[c], loose):
                    cand = c
                else:
                    for d in (1, -1, 2, -2, 3, -3, 4, -4):
                        c2 = c + d
                        if (toc_end <= c2 < len(page_lines)
                                and _title_on_page(e["name"], page_lines[c2], page_flat[c2], loose)):
                            cand = c2
                            break
        if cand is None:
            cand = first[i]
        pages.append(cand)
    return pages


def add_bookmarks(pdf_path):
    """给教材 PDF 写入章节书签（解析目录页 -> 定位正文页 -> 写 outline）。"""
    try:
        import fitz
    except ImportError:
        return {"ok": False, "note": "未安装 PyMuPDF，无法加书签"}
    try:
        doc = fitz.open(pdf_path)
    except Exception as exc:
        return {"ok": False, "note": "无法打开 PDF：%s" % exc}
    try:
        if getattr(doc, "needs_pass", False):
            return {"ok": False, "note": "该 PDF 已加密，需要密码才能读取"}
        if not getattr(doc, "is_pdf", True):
            return {"ok": False, "note": "该文件不是 PDF，无法解析目录"}
        try:
            has_text = any((doc[i].get_text() or "").strip()
                           for i in range(min(6, doc.page_count)))
        except Exception as exc:
            return {"ok": False, "note": "无法读取 PDF 内容：%s" % exc}
        if not has_text:
            return {"ok": False, "note": "该 PDF 无文字层（图片版），无法解析目录"}
        entries, toc_end = parse_toc(doc)
        if not entries:
            return {"ok": False, "note": "未找到可解析的目录页"}
        page_lines, page_flat = _pdf_page_lines(doc)
        resolved = _locate(page_lines, page_flat, entries, toc_end)
        toc = []
        prev = 1
        missing = 0
        for e, pg in zip(entries, resolved):
            if pg is None:
                missing += 1
                continue
            lv = min(e.get("level", 3), prev + 1)
            toc.append([lv, e["label"], pg + 1])
            prev = lv
        if not toc:
            return {"ok": False, "note": "目录条目未能定位到正文页"}
        doc.set_toc(toc)
        saved = False
        try:
            doc.save(pdf_path, incremental=True, encryption=fitz.PDF_ENCRYPT_KEEP)
            saved = True
        except Exception:
            pass
        if not saved:
            # 增量保存失败（xref 损坏等）：退化为整份重写，再原子替换
            tmp = pdf_path + ".rewrite.tmp"
            try:
                doc.save(tmp, garbage=3, deflate=True)
            except Exception:
                try:
                    os.remove(tmp)
                except Exception:
                    pass
                raise
            doc.close()
            os.replace(tmp, pdf_path)
        return {"ok": True, "count": len(toc), "levels": sorted({t[0] for t in toc}),
                "missing": missing, "note": "已写入 %d 个书签" % len(toc)}
    finally:
        doc.close()


def matches(rec, args):
    tg = tags_of(rec)
    title = title_of(rec)
    if args.stage and args.stage not in (tg.get("学段") or ""):
        return False
    if args.grade and args.grade not in (tg.get("年级") or ""):
        return False
    if args.volume and args.volume not in (tg.get("册次") or ""):
        return False
    if args.subject and args.subject not in (tg.get("学科") or ""):
        return False
    if args.version and args.version not in (tg.get("版本") or ""):
        return False
    if getattr(args, "publisher", None) and args.publisher not in publisher_of(rec):
        return False
    if args.q and args.q not in title:
        return False
    return True


def row_of(rec):
    tg = tags_of(rec)
    return {
        "contentId": rec.get("id"),
        "title": title_of(rec),
        "stage": tg.get("学段", ""),
        "grade": tg.get("年级", ""),
        "volume": tg.get("册次", ""),
        "subject": tg.get("学科", ""),
        "version": tg.get("版本", ""),
        "publisher": publisher_of(rec),
        "sizeMB": size_mb(rec),
        "audit": status_of(rec),
        "status": rec.get("status") or "",
        "detailUrl": ("https://basic.smartedu.cn/tchMaterial/detail?contentType=assets_document"
                      "&contentId=%s&catalogType=tchMaterial&subCatalog=tchMaterial" % rec.get("id")),
    }


def print_table(rows):
    if not rows:
        print("没有匹配的教材。放宽条件再试（例如去掉 --version 或 --volume）。")
        return
    print("%-38s %-14s %-12s %-8s %-8s" % ("标题", "版本", "学科", "年级", "册次"))
    print("-" * 84)
    for r in rows:
        t = re.sub(r"\s+", " ", r["title"])[:36]
        print("%-38s %-14s %-12s %-8s %-8s" % (
            t, r["version"][:12], r["subject"][:10], r["grade"], r["volume"]))
        print("    id=%s  出版社=%s  大小=%sMB  状态=%s" % (
            r["contentId"], r["publisher"] or "-", r["sizeMB"], r["status"] or r["audit"]))


def cmd_search(args):
    records, _ = load_index(refresh=args.refresh)
    rows = [row_of(r) for r in records if matches(r, args)]
    rows.sort(key=lambda r: (r["stage"], r["grade"], r["subject"], r["version"], r["title"]))
    if args.limit and args.limit > 0:
        rows = rows[:args.limit]
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    else:
        print_table(rows)
        print("")
        print("共 %d 条。" % len(rows))
    return 0


def fetch_detail(content_id):
    last = None
    for host in ("2", "1", "3"):
        url = DETAIL_URL.format(host=host, cid=content_id)
        try:
            return json.loads(http_get(url).decode("utf-8"))
        except Exception as exc:
            last = exc
    raise RuntimeError("详情接口不可达: %s" % last)


def pdf_candidates(detail):
    """从详情 JSON 里取 PDF 直链；优先公开 CDN 主机。"""
    urls = []
    for item in detail.get("ti_items") or []:
        for u in item.get("ti_storages") or []:
            if u.lower().split("?")[0].endswith(".pdf"):
                urls.append(u)
    ordered = []
    for u in urls:
        pub = u.replace("-ndr-private.", "-ndr.")
        if pub not in ordered:
            ordered.append(pub)
    for u in urls:
        if u not in ordered:
            ordered.append(u)
    return ordered


def image_bases(detail):
    """页面图目录（公开 CDN 可读）。返回若干候选基址。"""
    paths = []
    for item in detail.get("ti_items") or []:
        st = (item.get("ti_storage") or "").replace("cs_path:${ref-path}", "")
        if "/transcode/image" in st:
            paths.append(st.rstrip("/"))
    preview = (detail.get("custom_properties") or {}).get("preview") or {}
    for key in sorted(preview):
        u = preview.get(key) or ""
        if "/transcode/image/" in u:
            paths.append(u.rsplit("/", 1)[0])
    bases = []
    for path in paths:
        for host in ("r1-ndr.ykt.cbern.com.cn", "r2-ndr.ykt.cbern.com.cn",
                     "r3-ndr.ykt.cbern.com.cn"):
            base = "https://%s%s" % (host, path)
            if base not in bases:
                bases.append(base)
    return bases


def assemble_from_images(detail, content_id, out_dir, pages, args):
    """源 PDF 需登录时的兜底：下载公开页面图并合成 PDF。"""
    bases = image_bases(detail)
    if not bases:
        raise RuntimeError("没有页面图目录，无法兜底合成")
    os.makedirs(out_dir, exist_ok=True)
    title = (detail.get("global_title") or {}).get("zh-CN") or content_id
    tg = tags_of(detail)
    ver = re.sub(r"[（(].*?[）)]", "", tg.get("版本", "") or "").strip()
    fname = "_".join([p for p in (ver, tg.get("学科", ""), tg.get("年级", ""),
                                 tg.get("册次", ""), content_id[:8], "图片版") if p]) + ".pdf"
    dest = os.path.join(out_dir, safe_name(fname))
    try:
        import fitz
    except ImportError:
        fitz = None
    doc = fitz.open() if fitz else None
    blobs = []
    for idx in range(1, pages + 1):
        data = None
        for base in bases:
            try:
                data = http_get(base + "/%d.jpg" % idx, timeout=90)
                break
            except Exception:
                continue
        if data is None:
            if doc is not None:
                doc.close()
            raise RuntimeError("第 %d 页图片下载失败（共 %d 页）" % (idx, pages))
        if args.progress:
            sys.stdout.write(chr(13) + "    页面图 %d/%d" % (idx, pages))
            sys.stdout.flush()
        if fitz:
            pix = fitz.Pixmap(io.BytesIO(data))
            pw, ph = pix.width, pix.height
            page = doc.new_page(width=595, height=842)
            page.insert_image(fitz.Rect(0, 0, 595, 842), pixmap=pix)
        else:
            blobs.append(data)
    if args.progress:
        sys.stdout.write(chr(13) + chr(10))
    if fitz:
        doc.save(dest, deflate=True)
        doc.close()
    else:
        from PIL import Image
        imgs = [Image.open(io.BytesIO(b)).convert("RGB") for b in blobs]
        imgs[0].save(dest, save_all=True, append_images=imgs[1:], resolution=150)
    return {"file": dest, "pages": pages, "mode": "images"}


def meta_requirements(detail):
    """平台在详情 JSON 里声明的页数与文件大小（不下载即可核对版本）。"""
    pages = size = None
    for item in detail.get("ti_items") or []:
        reqs = (item.get("custom_properties") or {}).get("requirements") or []
        for req in reqs:
            name = (req.get("name") or "").lower()
            val = req.get("value")
            try:
                val = int(val)
            except (TypeError, ValueError):
                continue
            if name == "pagesize" and pages is None:
                pages = val
            elif name == "filesize" and size is None:
                size = val
    return pages, size


def safe_name(name, maxlen=120):
    # 前导数字（ISBN 等）刻意保留，便于回溯是哪一本；这里只做非法字符与空白清理
    name = re.sub(r'[<>:"/\\|?*]', "_", name)
    name = re.sub(r"[（(）)]", "_", name)
    name = re.sub(r"[：:]", "_", name)
    name = re.sub(r"\s+", "_", name)
    name = re.sub(r"_+", "_", name).strip(" ._")
    return name[:maxlen] or "book.pdf"


def pdf_page_count(path):
    """页数：优先 PyMuPDF（准确），退回正则（部分 PDF 用压缩对象流，正则数不出）。"""
    try:
        import fitz
        with fitz.open(path) as doc:
            return doc.page_count
    except Exception:
        pass
    try:
        with open(path, "rb") as fh:
            blob = fh.read()
        m = re.findall(rb"/Type\s*/Page[^s]", blob)
        if m:
            return len(m)
    except Exception:
        pass
    return 0


def download_one(content_id, out_dir, args):
    detail = fetch_detail(content_id)
    urls = pdf_candidates(detail)
    if not urls:
        raise RuntimeError("该资源没有 PDF 文件项（可能是视频/音频类资源）")
    declared_pages, declared_size = meta_requirements(detail)
    if args.dry_run:
        print((detail.get("global_title") or {}).get("zh-CN", ""))
        for u in urls:
            print("  ", u)
        return None
    os.makedirs(out_dir, exist_ok=True)
    last = None
    for url in urls:
        quoted = urllib.parse.quote(url, safe=":/?&=%")
        try:
            fname = os.path.basename(urllib.parse.unquote(url.split("?")[0]))
            dest = os.path.join(out_dir, safe_name(fname))
            download_with_resume(quoted, dest, args.timeout, args.progress)
            with open(dest, "rb") as fh:
                magic = fh.read(5)
            if magic[:4] != b"%PDF":
                raise RuntimeError("下载内容不是 PDF (%r)" % magic)
            actual_bytes = os.path.getsize(dest)
            actual_pages = pdf_page_count(dest)
            warn = []
            if declared_size and declared_size != actual_bytes:
                warn.append("字节数与平台声明不符(平台 %d / 实际 %d)" % (declared_size, actual_bytes))
            if declared_pages and actual_pages and declared_pages != actual_pages:
                warn.append("页数与平台声明不符(平台 %d / 实际 %d)" % (declared_pages, actual_pages))
            bm = None
            notes = []
            if getattr(args, "bookmarks", True):
                bm = add_bookmarks(dest)
                if not bm.get("ok"):
                    warn.append("书签未添加：%s" % bm.get("note"))
                else:
                    notes.append("已加章节书签 %d 个（%d 级层级）" % (bm["count"], len(bm["levels"])))
            final_bytes = os.path.getsize(dest)
            return {
                "contentId": content_id,
                "title": (detail.get("global_title") or {}).get("zh-CN", ""),
                "file": dest,
                "sizeMB": round(final_bytes / 1048576.0, 2),
                "bytes": final_bytes,
                "downloadedBytes": actual_bytes,
                "pages": actual_pages,
                "declaredPages": declared_pages,
                "declaredBytes": declared_size,
                "bookmarks": bm,
                "notes": notes,
                "warn": warn,
                "url": url,
            }
        except Exception as exc:
            last = exc
    if not getattr(args, "no_image_fallback", False) and declared_pages:
        print("  源 PDF 不可公开下载(%s)，改用页面图合成" % last)
        res = assemble_from_images(detail, content_id, out_dir, declared_pages, args)
        size = os.path.getsize(res["file"])
        res.update({
            "contentId": content_id,
            "title": (detail.get("global_title") or {}).get("zh-CN", ""),
            "sizeMB": round(size / 1048576.0, 2),
            "bytes": size,
            "declaredPages": declared_pages,
            "declaredBytes": declared_size,
            "warn": ["源 PDF 需登录，本次为页面图合成版（无文本层）"],
        })
        return res
    raise RuntimeError("下载失败: %s" % last)


def cmd_download(args):
    if args.content_id:
        cid = extract_content_id(args.content_id)
        if not cid:
            print("无法解析 contentId：支持 UUID，或 basic.smartedu.cn 的详情页 URL", file=sys.stderr)
            return 2
        targets = [cid]
    else:
        records, _ = load_index(refresh=args.refresh)
        targets = [r.get("id") for r in records if matches(r, args)]
        if not targets:
            print("没有匹配的教材，未下载任何文件。")
            return 1
        if not args.all:
            targets = targets[:1]
    out_dir = os.path.abspath(args.out)
    results, failed = [], []
    for cid in targets:
        try:
            print("下载 %s ..." % cid)
            res = download_one(cid, out_dir, args)
            if res:
                results.append(res)
                print("  OK  %s" % res["file"])
                print("      %sMB / %s 页（平台声明 %s 页）" % (
                    res["sizeMB"], res["pages"] or "?", res["declaredPages"] or "?"))
                for n in res.get("notes") or []:
                    print("      -- " + n)
                for w in res.get("warn") or []:
                    print("      !! " + w)
        except Exception as exc:
            failed.append((cid, str(exc)))
            print("  失败 %s: %s" % (cid, exc))
    if args.json:
        print(json.dumps({"ok": results, "failed": failed}, ensure_ascii=False, indent=2))
    elif args.dry_run:
        print("")
        print("已列出直链，未下载（dry-run）。")
    else:
        print("")
        print("成功 %d / 失败 %d，目录：%s" % (len(results), len(failed), out_dir))
    return 0 if (results or args.dry_run) else 1


def cmd_info(args):
    cid = extract_content_id(args.content_id)
    if not cid:
        print("无法解析 contentId：支持 UUID，或 basic.smartedu.cn 的详情页 URL", file=sys.stderr)
        return 2
    try:
        detail = fetch_detail(cid)
    except Exception as exc:
        print("查询失败：%s" % exc, file=sys.stderr)
        return 2
    pages, size = meta_requirements(detail)
    row = {
        "contentId": args.content_id,
        "title": (detail.get("global_title") or {}).get("zh-CN", ""),
        "status": detail.get("status", ""),
        "tags": tags_of(detail),
        "declaredPages": pages,
        "declaredBytes": size,
        "pdfUrls": pdf_candidates(detail),
    }
    if args.json:
        print(json.dumps(row, ensure_ascii=False, indent=2))
    else:
        print(row["title"])
        print("  status:", row["status"])
        print("  tags:", row["tags"])
        print("  页数(平台声明):", row["declaredPages"])
        print("  字节(平台声明):", row["declaredBytes"])
        for u in row["pdfUrls"]:
            print("  pdf:", u)
    return 0


def cmd_doctor(args):
    """环境自检：Python / 缓存目录 / 索引 / 网络 / 可选依赖。"""
    rows = []
    rows.append(("Python 版本", "%d.%d.%d" % sys.version_info[:3], sys.version_info[:2] >= (3, 7)))
    cdir = cache_dir()
    try:
        os.makedirs(cdir, exist_ok=True)
        probe = os.path.join(cdir, ".probe")
        with open(probe, "w") as fh:
            fh.write("x")
        os.remove(probe)
        rows.append(("缓存目录", cdir, True))
    except Exception as exc:
        rows.append(("缓存目录", "%s（%s）" % (cdir, exc), False))
    try:
        records, _ = load_index()
        rows.append(("教材索引", "%d 条记录（缓存 24h）" % len(records), len(records) > 0))
    except Exception as exc:
        rows.append(("教材索引", "拉取失败：%s" % exc, False))
    for name, url in (("索引接口", VERSION_URL),
                      ("详情接口", DETAIL_URL.format(host="1", cid=SAMPLE_ID))):
        try:
            http_get(url, timeout=30)
            rows.append((name, "可访问", True))
        except Exception as exc:
            rows.append((name, "不可访问：%s" % exc, False))
    try:
        import fitz  # noqa: F401
        rows.append(("PyMuPDF", "已安装（页数统计 / 图片合成可用）", True))
    except ImportError:
        rows.append(("PyMuPDF", "未安装（页数统计与图片合成会降级）", False))
    try:
        import importlib.util
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import ocr_engine
        if importlib.util.find_spec("paddleocr") is not None:
            rows.append(("本地 OCR", "可用（当前解释器已装 paddleocr）", True))
        else:
            py = ocr_engine.default_ocr_python()
            if py:
                rows.append(("本地 OCR", "可用（自动转交 %s）" % py, True))
            else:
                rows.append(("本地 OCR", "未安装 —— 图片版教材需要它（跑技能目录下的 scripts/install-ocr.ps1）", None))
    except Exception as exc:
        rows.append(("本地 OCR", "检测失败：%s" % exc, False))
    width = max(len(r[0]) for r in rows)
    bad = 0
    for name, val, good in rows:
        if good is None:
            mark = "-- "          # 可选项：不算失败，但也不能显示 OK
        elif good:
            mark = "OK "
        else:
            mark = "!! "
            bad += 1
        print("[%s] %-*s  %s" % (mark, width, name, val))
    print("")
    print("全部通过。" if not bad else "%d 项需要留意。" % bad)
    return 0 if not bad else 1


def _parse_page_spec(spec, count):
    """页范围：'all' / '1-10' / '1,3,5'（1 基入参，0 基出参）。"""
    spec = (spec or "all").strip().lower()
    if spec in ("all", "*", ""):
        return list(range(count))
    out = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            try:
                a, b = int(a), int(b)
            except ValueError:
                continue
            out.extend(range(max(1, a) - 1, min(count, b)))
        else:
            try:
                n = int(part)
            except ValueError:
                continue
            if 1 <= n <= count:
                out.append(n - 1)
    return sorted(set(p for p in out if 0 <= p < count))


def _ocr_pdf_pages(doc, engine, pages, dpi, progress):
    """渲染 + 逐页 OCR，返回 {页号: [识别项]}。"""
    import tempfile
    # 每次调用用独立临时文件：并发跑两个 OCR 时共用固定名会互相覆盖/删除
    fd, tmp = tempfile.mkstemp(prefix="smartedu_ocr_", suffix=".png")
    os.close(fd)
    out = {}
    try:
        for pno in pages:
            pix = doc[pno].get_pixmap(dpi=dpi)
            pix.save(tmp)
            out[pno] = engine.recognize(tmp)
            if progress:
                sys.stdout.write(chr(13) + "    OCR %d/%d 页" % (len(out), len(pages)))
                sys.stdout.flush()
        if progress:
            sys.stdout.write(chr(13) + chr(10))
    finally:
        try:
            os.remove(tmp)
        except Exception:
            pass
    return out


def _write_ocr_text(path, ocr_pages, order):
    with open(path, "w", encoding="utf-8") as fh:
        for pno in order:
            items = ocr_pages.get(pno) or []
            fh.write("\n===== 第 %d 页 =====\n" % (pno + 1))
            for it in items:
                fh.write(it.get("text", "") + "\n")
    return path


def _write_searchable_pdf(src, dest, ocr_pages, dpi):
    """把 OCR 文本以不可见文字层写回 PDF，使其可搜索、可复制。"""
    import fitz
    try:
        dpi = int(dpi)
    except (TypeError, ValueError):
        raise ValueError("dpi 必须是整数")
    if not (36 <= dpi <= 600):
        raise ValueError("dpi 需在 36-600 之间（当前 %d）" % dpi)
    shutil.copy2(src, dest)
    doc = fitz.open(dest)
    scale = 72.0 / float(dpi)
    n = 0
    for pno, items in ocr_pages.items():
        page = doc[pno]
        for it in items:
            box = it.get("box")
            txt = (it.get("text") or "").strip()
            if not box or not txt:
                continue
            x0, y0, x1, y1 = box
            size = max(3.0, (y1 - y0) * scale * 0.85)
            font = "china-s" if any("\u4e00" <= ch <= "\u9fff" for ch in txt) else "helv"
            try:
                page.insert_text(fitz.Point(x0 * scale, y1 * scale), txt,
                                 fontname=font, fontsize=size, render_mode=3)
                n += 1
            except Exception:
                pass
    try:
        doc.save(dest, incremental=True, encryption=fitz.PDF_ENCRYPT_KEEP)
    except Exception:
        doc.save(dest, incremental=True)
    doc.close()
    return n


def cmd_ocr(args):
    """本地 OCR：图片版教材 -> 全文文本 / 可搜索 PDF / 章节书签。"""
    path = os.path.abspath(args.pdf)
    if not os.path.exists(path):
        print("文件不存在：%s" % path, file=sys.stderr)
        return 2
    try:
        dpi = int(args.dpi)
    except (TypeError, ValueError):
        dpi = 0
    if not (36 <= dpi <= 600):
        print("--dpi 需在 36-600 之间（当前 %s）" % args.dpi, file=sys.stderr)
        return 2
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import ocr_engine
    ocr_engine.reexec_if_needed(__file__)
    try:
        import fitz
    except ImportError:
        print("需要 PyMuPDF：pip install pymupdf", file=sys.stderr)
        return 2
    try:
        doc = fitz.open(path)
    except Exception as exc:
        print("无法打开文件：%s" % exc, file=sys.stderr)
        return 2
    if not getattr(doc, "is_pdf", True):
        doc.close()
        print("输入不是 PDF 文件：%s" % path, file=sys.stderr)
        return 2
    # 页范围先校验：--pages 写错时不该先加载 OCR 模型（medium 加载要好几秒）
    pages = _parse_page_spec(args.pages, doc.page_count)
    if not pages:
        doc.close()
        print("没有要处理的页：%s" % args.pages, file=sys.stderr)
        return 2
    try:
        engine = ocr_engine.make_engine(model=args.model, engine=args.engine,
                                        prefer=args.backend)
    except Exception as exc:
        doc.close()
        print("OCR 引擎不可用：%s" % exc, file=sys.stderr)
        return 2
    try:
        print("OCR 引擎：%s（模型 %s / %s），共 %d 页"
              % (engine.name, args.model, args.engine, len(pages)))
        ocr_pages = _ocr_pdf_pages(doc, engine, pages, args.dpi, args.progress)
    finally:
        doc.close()
    base = os.path.splitext(os.path.basename(path))[0]
    out_dir = os.path.abspath(args.out) if args.out else os.path.dirname(path)
    os.makedirs(out_dir, exist_ok=True)
    done = []
    if args.text:
        dest = os.path.join(out_dir, safe_name(base + "_OCR全文.txt"))
        _write_ocr_text(dest, ocr_pages, pages)
        done.append(dest)
    if args.searchable:
        dest = os.path.join(out_dir, safe_name(base + "_可搜索.pdf"))
        n = _write_searchable_pdf(path, dest, ocr_pages, args.dpi)
        done.append("%s（%d 段文本）" % (dest, n))
    if args.bookmarks:
        entries, toc_end = _parse_ocr_toc(ocr_pages, args.dpi)
        if not entries:
            print("OCR 结果里没找到目录页，无法生成书签。")
        else:
            doc = fitz.open(path)
            try:
                page_lines = _ocr_page_lines(ocr_pages, doc.page_count)
                page_flat = ["".join(l) for l in page_lines]
                resolved = _locate(page_lines, page_flat, entries, toc_end, loose=True)
                toc = []
                prev = 1
                missing = 0
                for e, pg in zip(entries, resolved):
                    if pg is None:
                        missing += 1
                        continue
                    lv = min(e.get("level", 3), prev + 1)
                    toc.append([lv, e["label"], pg + 1])
                    prev = lv
                if toc:
                    doc.set_toc(toc)
                    dest = os.path.join(out_dir, safe_name(base + "_带书签.pdf"))
                    doc.save(dest)
                    doc.close()
                    done.append("%s（%d 个书签）" % (dest, len(toc)))
                    if missing:
                        print("  未能定位到正文页的条目：%d / %d" % (missing, len(entries)))
                else:
                    doc.close()
                    print("目录条目未能定位到正文页。")
            except Exception:
                doc.close()
                raise
    if not done:
        print("没指定任何输出（--text / --searchable / --bookmarks）。", file=sys.stderr)
        return 2
    for d in done:
        print("  " + d)
    return 0


def cmd_bookmarks(args):
    """给已下载的教材 PDF 加章节书签。"""
    path = os.path.abspath(args.pdf)
    if not os.path.exists(path):
        print("文件不存在：%s" % path, file=sys.stderr)
        return 2
    res = add_bookmarks(path)
    if not res.get("ok"):
        print("未添加书签：%s" % res.get("note"))
        return 1
    print(res.get("note"))
    print("书签数：%d   层级：%s" % (res["count"], res["levels"]))
    if res.get("missing"):
        print("未能定位到正文页的条目：%d" % res["missing"])
    try:
        import fitz
        d = fitz.open(path)
        print("回读校验：outline %d 项" % len(d.get_toc()))
        d.close()
    except Exception as exc:
        print("回读失败：%s" % exc)
    return 0


def main():
    parser = argparse.ArgumentParser(
        description="国家中小学智慧教育平台教材检索与下载")
    sub = parser.add_subparsers(dest="cmd", required=True)

    def add_filters(p):
        p.add_argument("--stage", help="学段，如 小学/初中/高中")
        p.add_argument("--grade", help="年级，如 四年级")
        p.add_argument("--subject", help="学科，如 数学/语文/英语")
        p.add_argument("--version", help="版本，如 人教版/统编版")
        p.add_argument("--publisher", help="出版社，如 人民教育出版社")
        p.add_argument("--volume", help="册次，如 上册/下册")
        p.add_argument("--q", help="标题关键词")
        p.add_argument("--refresh", action="store_true", help="强制刷新索引缓存")
        p.add_argument("--json", action="store_true", help="输出 JSON")

    sp = sub.add_parser("search", help="检索教材")
    add_filters(sp)
    sp.add_argument("--limit", type=int, default=20, help="最多显示条数")
    sp.set_defaults(func=cmd_search)

    dp = sub.add_parser("download", help="下载教材 PDF")
    add_filters(dp)
    dp.add_argument("--id", dest="content_id", help="指定 contentId")
    dp.add_argument("--out", default=".", help="下载目录")
    dp.add_argument("--all", action="store_true", help="下载全部匹配项")
    dp.add_argument("--dry-run", action="store_true", help="只打印直链不下载")
    dp.add_argument("--timeout", type=int, default=180)
    dp.add_argument("--no-progress", dest="progress", action="store_false")
    dp.add_argument("--no-image-fallback", dest="no_image_fallback", action="store_true",
                    help="源 PDF 不可公开下载时不改用页面图合成")
    dp.add_argument("--no-bookmarks", dest="bookmarks", action="store_false",
                    help="不加章节书签（默认加）")
    dp.set_defaults(func=cmd_download, progress=True, bookmarks=True)

    op = sub.add_parser("ocr", help="本地 OCR：图片版教材 -> 文本/可搜索 PDF/章节书签")
    op.add_argument("pdf", help="教材 PDF 路径")
    op.add_argument("--out", default="", help="输出目录（默认与 PDF 同目录）")
    op.add_argument("--pages", default="all", help="页范围：all / 1-10 / 1,3,5（1 基）")
    op.add_argument("--dpi", type=int, default=150, help="渲染 DPI，默认 150")
    op.add_argument("--model", default="medium", choices=["tiny", "small", "medium"],
                    help="PP-OCRv6 档位：medium 最准，small 快 3 倍，tiny 最快")
    op.add_argument("--engine", default="onnxruntime", choices=["onnxruntime", "paddle"],
                    help="推理引擎；onnxruntime 在 CPU 上快约 9 倍")
    op.add_argument("--backend", default="auto", choices=["auto", "paddle", "rapid"],
                    help="OCR 后端：paddle（PaddleOCR 官方）/ rapid（RapidOCR 轻量）")
    op.add_argument("--text", action="store_true", help="输出全文文本")
    op.add_argument("--searchable", action="store_true", help="输出带隐藏文本层的可搜索 PDF")
    op.add_argument("--bookmarks", action="store_true", help="用 OCR 目录生成章节书签")
    op.add_argument("--no-progress", dest="progress", action="store_false")
    op.set_defaults(func=cmd_ocr, progress=True)

    bp = sub.add_parser("bookmarks", help="给已下载的教材 PDF 加章节书签")
    bp.add_argument("pdf", help="PDF 文件路径")
    bp.set_defaults(func=cmd_bookmarks)

    ip = sub.add_parser("info", help="查看单本教材详情")
    ip.add_argument("content_id", help="contentId 或详情页 URL")
    ip.add_argument("--json", action="store_true")
    ip.set_defaults(func=cmd_info)

    dp2 = sub.add_parser("doctor", help="环境自检（Python/缓存/网络/依赖）")
    dp2.set_defaults(func=cmd_doctor)

    args = parser.parse_args()
    try:
        return args.func(args)
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        print("错误: %s" % exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
