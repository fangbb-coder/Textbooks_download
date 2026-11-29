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


def download_with_resume(url, dest, timeout=180, progress=True):
    """带 Range 断点续传的下载；大文件被截断时自动续传，完成后才落到 dest。"""
    part = dest + ".part"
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
            if have and status == 206:
                mode, done, total = "ab", have, have + clen
            else:
                mode, done, total = "wb", 0, clen
            with open(part, mode) as out:
                while True:
                    chunk = resp.read(262144)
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
            # 无 Content-Length（分块传输）时无法判断是否收满，按读完即完成处理
            if (not total) or done >= total:
                os.replace(part, dest)
                return done
        # 未收满 → 下一轮用 Range 续传
        time.sleep(1)
    raise RuntimeError("下载未完成且续传失败")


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
    if args.limit:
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
    name = re.sub(r"^(\d)\1{6,}_", "", name)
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
            return {
                "contentId": content_id,
                "title": (detail.get("global_title") or {}).get("zh-CN", ""),
                "file": dest,
                "sizeMB": round(actual_bytes / 1048576.0, 2),
                "bytes": actual_bytes,
                "pages": actual_pages,
                "declaredPages": declared_pages,
                "declaredBytes": declared_size,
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
    detail = fetch_detail(cid)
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
    width = max(len(r[0]) for r in rows)
    bad = 0
    for name, val, good in rows:
        if not good:
            bad += 1
        print("[%s] %-*s  %s" % ("OK " if good else "!! ", width, name, val))
    print("")
    print("全部通过。" if not bad else "%d 项需要留意。" % bad)
    return 0 if not bad else 1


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
    dp.set_defaults(func=cmd_download, progress=True)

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
