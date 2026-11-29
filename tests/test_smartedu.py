# -*- coding: utf-8 -*-
"""smartedu-download 回归门禁。

断言写的是「结构对不对」，不是「有没有崩」。每条都是实际值 == 期望值。

用法：
    python tests/test_smartedu.py
    MUTATE=<断言名> python tests/test_smartedu.py    # 变异检查：翻转期望，必须变红

退出码非 0 才能当回归门禁用。
"""
import importlib.util, os, sys, io, shutil, tempfile, threading, time
import contextlib, http.server, socketserver

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
SCRIPT = os.path.join(REPO, "skills", "smartedu-download", "scripts", "smartedu.py")
TMP = os.path.join(tempfile.gettempdir(), "smartedu-gate")
os.makedirs(TMP, exist_ok=True)

spec = importlib.util.spec_from_file_location("smartedu", SCRIPT)
se = importlib.util.module_from_spec(spec); sys.modules["smartedu"] = se
spec.loader.exec_module(se)
sys.path.insert(0, os.path.dirname(SCRIPT))
import ocr_engine, fitz

FAILS = []
MUTATE = os.environ.get("MUTATE", "")
MUTATED = []

def check(name, actual, expected):
    ok = (actual == expected)
    if MUTATE == name:
        ok = not ok
        MUTATED.append(name)
    if ok:
        print("  PASS  %-42s %r" % (name, actual))
    else:
        print("  FAIL  %-42s actual=%r expected=%r" % (name, actual, expected))
        FAILS.append(name)

def section(t):
    print("\n=== %s ===" % t)

def run(fn, *a, **kw):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        try:
            rc = fn(*a, **kw)
        except SystemExit as e:
            rc = e.code
        except Exception as e:
            rc = "EXC:%s:%s" % (type(e).__name__, e)
    return rc, buf.getvalue()

def mkargs(**kw):
    class A: pass
    a = A()
    b = dict(pdf="", out="", pages="all", dpi=150, model="medium", engine="onnxruntime",
             backend="auto", text=False, searchable=False, bookmarks=False, progress=False,
             content_id="", json=False, dry_run=False, all=False, refresh=False, timeout=10,
             no_image_fallback=False, stage=None, grade=None, subject=None, version=None,
             publisher=None, volume=None, q=None, limit=20)
    b.update(kw)
    for k, v in b.items():
        setattr(a, k, v)
    return a

def mkpdf(path, pages=6, text="Unit 1"):
    d = fitz.open()
    for i in range(pages):
        p = d.new_page(width=595, height=842)
        p.insert_text((72, 100), text, fontsize=14)
    d.save(path); d.close()
    return path

# 屏蔽 reexec：cmd_ocr 内部会重跑入口脚本，测试里必须挡住
ORIG_REEXEC = ocr_engine.reexec_if_needed      # 保留原函数供源码断言用
ocr_engine.reexec_if_needed = lambda *a, **k: None

class Stub:
    name = "stub"
    def recognize(self, path):
        return [{"text": "目录", "box": (10, 10, 60, 40)},
                {"text": "Unit 1", "box": (10, 60, 90, 90)},
                {"text": "Helping at home", "box": (100, 60, 300, 90)},
                {"text": "2", "box": (400, 60, 430, 90)}]
ocr_engine.make_engine = lambda **kw: Stub()

plain = mkpdf(os.path.join(TMP, "plain.pdf"), 6)
txtf = os.path.join(TMP, "notpdf.txt")
open(txtf, "w").write("nope")
imgpdf = os.path.join(TMP, "imageonly.pdf")
d = fitz.open()
for i in range(3):
    p = d.new_page(width=595, height=842)
    p.draw_rect(fitz.Rect(0, 0, 595, 842), fill=(0.9, 0.9, 0.9))
d.save(imgpdf); d.close()
encpdf = os.path.join(TMP, "enc.pdf")
d = fitz.open()
for i in range(3):
    p = d.new_page(width=595, height=842)
    p.insert_text((72, 100), "s", fontsize=14)
d.save(encpdf, encryption=fitz.PDF_ENCRYPT_AES_256, owner_pw="o", user_pw="u")
d.close()

# ------------------------------------------------------------------ 纯函数层
section("A 纯函数")
pps = se._parse_page_spec
check("pps/all", pps("all", 94), list(range(94)))
check("pps/range", pps("1-3", 94), [0, 1, 2])
check("pps/list", pps("1,3,5", 94), [0, 2, 4])
check("pps/multi", pps("1-3,7-9", 94), [0, 1, 2, 6, 7, 8])
check("pps/reversed", pps("3-1", 94), [])
check("pps/garbage", pps("abc", 94), [])
check("pps/zero", pps("0", 94), [])
check("pps/overflow", pps("95", 94), [])
check("pps/overflow-range", pps("1-999", 94), list(range(94)))
check("pps/neg", pps("-5", 94), [])
check("pps/open-end", pps("2-", 94), [])
check("pps/zero-pages", pps("all", 0), [])
check("pps/dup", pps("1,1,2", 94), [0, 1])
sn = se.safe_name
check("sn/fullwidth-paren", sn("人教版（吴欣）"), "人教版_吴欣")
check("sn/ascii-paren", sn("a(b)c"), "a_b_c")
check("sn/space", sn("a b"), "a_b")
check("sn/slash", sn("a/b\\c"), "a_b_c")
check("sn/empty", sn(""), "book.pdf")
check("sn/len", len(sn("x" * 300)), 120)
check("sn/keeps-isbn", sn("9787107389160_教科书.pdf"), "9787107389160_教科书.pdf")
eci = se.extract_content_id
check("eci/uuid", eci("5cd7e623-5c38-4602-871a-3fba8a551db2"), "5cd7e623-5c38-4602-871a-3fba8a551db2")
check("eci/url", eci("https://x.cn/d?contentId=5cd7e623-5c38-4602-871a-3fba8a551db2"), "5cd7e623-5c38-4602-871a-3fba8a551db2")
check("eci/none", eci("hello"), None)

def rec(**tags):
    base = {"id": "x", "global_title": {"zh-CN": "义务教育教科书 数学"},
            "provider_list": [{"name": "人民教育出版社"}], "tag_list": []}
    dim = {"学段": "zxxxd", "年级": "zxxnj", "册次": "zxxcc", "版本": "zxxbb", "学科": "zxxxk"}
    for k, v in tags.items():
        base["tag_list"].append({"tag_dimension_id": dim[k], "tag_name": v})
    return base

R = rec(学段="小学", 年级="四年级", 学科="数学", 版本="人教版（主编：吴欣）", 册次="上册")

class A: pass
def A_(**kw):
    a = A()
    for k, v in dict(stage=None, grade=None, subject=None, version=None, volume=None,
                     q=None, publisher=None).items():
        setattr(a, k, v)
    for k, v in kw.items():
        setattr(a, k, v)
    return a

check("mt/full", se.matches(R, A_(stage="小学", grade="四年级", subject="数学",
                                 version="人教版", volume="上册")), True)
check("mt/volume-miss", se.matches(R, A_(stage="小学", grade="四年级", subject="数学",
                                        version="人教版", volume="下册")), False)
check("mt/publisher-hit", se.matches(R, A_(publisher="人民教育出版社")), True)
check("mt/publisher-miss", se.matches(R, A_(publisher="江苏凤凰")), False)
check("mt/q-hit", se.matches(R, A_(q="数学")), True)
check("mt/q-miss", se.matches(R, A_(q="英语")), False)

def box(a, b, c, d):
    return (a, b, c, d)

rows = se._ocr_rows([{"box": box(10, 100, 100, 130), "text": "Unit 1"},
                     {"box": box(150, 105, 200, 133), "text": "Helping"},
                     {"box": box(300, 102, 330, 130), "text": "2"},
                     {"box": box(10, 200, 100, 230), "text": "Unit 2"}])
check("rows/count", len(rows), 2)
check("rows/row0-cells", len(rows[0]["cells"]), 3)
recs = se._ocr_records(0, [{"box": box(10, 100, 100, 130), "text": "Unit 1"},
                            {"box": box(150, 105, 300, 133), "text": "Helping at home"},
                            {"box": box(400, 102, 430, 130), "text": "2"}], 150)
check("orec/printed", recs[0]["own_printed"], 2)
check("orec/name", recs[0]["name"], "Unit 1 Helping at home")
g = se._ocr_records(0, [{"box": box(10, 100, 300, 130), "text": "Helping in the community38"}], 150)
check("orec/glued-printed", g[0]["own_printed"], 38)
check("orec/glued-name", g[0]["name"], "Helping in the community")
sp = se._ocr_records(0, [{"box": box(10, 100, 200, 130), "text": "Unit 1"}], 150)
check("orec/no-false-split", sp[0]["own_printed"], None)
check("orec/digit-only", len(se._ocr_records(0, [{"box": box(10, 100, 60, 130), "text": "38"}], 150)), 0)
tp = se._title_on_page
check("tp/exact", tp("Helping at home", ["Unit 1 Helping at home"], "x"), True)
check("tp/split", tp("我和过一天", ["我和", "过一天"], "x"), True)
check("tp/absent", tp("观潮", ["Unit 1"], "x"), False)
check("tp/loose", tp("Unit 1 Helping at home", ["Unit 1", "Helping at home"],
                     "Unit 1Helping at home", loose=True), True)
pages = [[] for _ in range(30)]
pages[5] = ["Unit 1"]; pages[17] = ["Unit 2"]
flat = ["".join(p) for p in pages]
check("loc/offset", se._locate(pages, flat,
      [{"name": "Unit 1", "own_printed": 2, "printed": 2, "verify": True, "label": "U1"},
       {"name": "Unit 2", "own_printed": 14, "printed": 14, "verify": True, "label": "U2"}], 3),
      [5, 17])

# ------------------------------------------------------------------ CLI 层
section("B CLI 边界")
rc, out = run(se.cmd_ocr, mkargs(pdf=txtf, text=True, out=os.path.join(TMP, "o1")))
check("ocr/nonpdf-rc", rc, 2)
check("ocr/nonpdf-msg", "不是 PDF" in out, True)
rc, out = run(se.cmd_ocr, mkargs(pdf=txtf, searchable=True, out=os.path.join(TMP, "o2")))
check("ocr/nonpdf-searchable-rc", rc, 2)
for dpi in (0, -1, 1, 601, 10000):
    rc, out = run(se.cmd_ocr, mkargs(pdf=plain, dpi=dpi, text=True, out=os.path.join(TMP, "d%d" % dpi)))
    check("ocr/dpi%s-rc" % dpi, rc, 2)
rc, out = run(se.cmd_ocr, mkargs(pdf=plain, dpi=72, text=True, out=os.path.join(TMP, "d72")))
check("ocr/dpi72-rc", rc, 0)
res = se.add_bookmarks(encpdf)
check("enc/not-ok", res.get("ok"), False)
check("enc/msg", "加密" in (res.get("note") or ""), True)
res = se.add_bookmarks(imgpdf)
check("img/not-ok", res.get("ok"), False)
check("img/msg", "文字层" in (res.get("note") or ""), True)
orig = se.fetch_detail
se.fetch_detail = lambda cid: (_ for _ in ()).throw(RuntimeError("boom"))
try:
    rc, out = run(se.cmd_info, mkargs(content_id="5cd7e623-5c38-4602-871a-3fba8a551db2", json=True))
    check("info/rc", rc, 2)
    check("info/msg", "boom" in out, True)
    rc, out = run(se.cmd_download, mkargs(content_id="5cd7e623-5c38-4602-871a-3fba8a551db2", out=TMP))
    check("dl/rc", rc, 1)
finally:
    se.fetch_detail = orig
rc, out = run(se.cmd_download, mkargs(content_id="not-a-uuid", out=TMP))
check("dl/bad-id-rc", rc, 2)
rc, out = run(se.cmd_ocr, mkargs(pdf=plain, pages="1"))
check("ocr/no-output-rc", rc, 2)
rc, out = run(se.cmd_search, mkargs(stage="小学", grade="四年级", subject="数学",
                                     version="人教版", volume="上册", limit=-1, json=True))
check("search/neg-limit-not-drop", out.count('"contentId"') >= 1, True)

section("C doctor 表述")
saved = list(ocr_engine.VENV_CANDIDATES)
env = os.environ.pop("SMARTEDU_OCR_PYTHON", None)
ocr_engine.VENV_CANDIDATES = []
try:
    rc, out = run(se.cmd_doctor, mkargs())
finally:
    ocr_engine.VENV_CANDIDATES = saved
    if env is not None:
        os.environ["SMARTEDU_OCR_PYTHON"] = env
line = [l for l in out.splitlines() if "本地 OCR" in l]
check("doctor/line", len(line), 1)
check("doctor/not-ok-marked", (line and "OK" not in line[0]), True)
check("doctor/install-path", (line and "scripts/install-ocr.ps1" in line[0]), True)

section("D 下载完整性")
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass
    def do_GET(self):
        if self.headers.get("Range"):
            self.send_response(206)
            self.send_header("Content-Range", "bytes 5-9/10")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Length", "10")
        self.end_headers()
        self.wfile.write(b"%PDF-1.7XY")
class S(socketserver.TCPServer):
    allow_reuse_address = True
srv = S(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
dest = os.path.join(TMP, "trunc.pdf")
open(dest + ".part", "wb").write(b"%PDF-")
try:
    se.download_with_resume("http://127.0.0.1:%d/x.pdf" % srv.server_address[1],
                            dest, timeout=10, progress=False)
    got = "ACCEPTED"
except Exception:
    got = "REJECTED"
finally:
    srv.shutdown(); srv.server_close()
check("dl/trunc-rejected", got, "REJECTED")
check("dl/trunc-no-file", os.path.exists(dest), False)

section("E 并发临时文件")
seen = []; lock = threading.Lock()
class Slow:
    name = "slow"
    def recognize(self, path):
        with lock:
            seen.append(path)
        time.sleep(0.25)
        with open(path, "rb") as fh:
            fh.read(8)
        return []
p2 = os.path.join(TMP, "two.pdf")
d = fitz.open(); [d.new_page(width=595, height=842) for _ in range(2)]
d.save(p2); d.close()
doc = fitz.open(p2)
ts = [threading.Thread(target=se._ocr_pdf_pages, args=(doc, Slow(), [0], 72, False)),
      threading.Thread(target=se._ocr_pdf_pages, args=(doc, Slow(), [1], 72, False))]
[t.start() for t in ts]; [t.join() for t in ts]
doc.close()
check("ocr/tmp-distinct", len(set(seen)), 2)

section("F reexec 目标")
import inspect
src = inspect.getsource(ORIG_REEXEC)
check("reexec/param", "script=None" in src, True)
check("reexec/uses-arg", "script or sys.argv[0]" in src, True)

section("G cmd_ocr 完整流程")
outdir = os.path.join(TMP, "flow")
if os.path.isdir(outdir):
    shutil.rmtree(outdir)
rc, out = run(se.cmd_ocr, mkargs(pdf=plain, out=outdir, text=True, searchable=True,
                                 bookmarks=True, pages="1-4"))
check("flow/rc", rc, 0)
files = sorted(os.listdir(outdir))
check("flow/3-files", len(files), 3)
tf = [f for f in files if f.endswith("_OCR全文.txt")]
if tf:
    c = open(os.path.join(outdir, tf[0]), encoding="utf-8").read()
    check("flow/sections", c.count("===== 第 "), 4)
bm = [f for f in files if f.endswith("_带书签.pdf")]
if bm:
    doc = fitz.open(os.path.join(outdir, bm[0])); toc = doc.get_toc(); doc.close()
    check("flow/toc-nonempty", len(toc) >= 1, True)

# ------------------------------------------------------------------ 真实教材
section("H 真实教材书签（文件在才跑）")
BOOKS = [
    ("语文", "义务教育教科书•语文_四年级_上册_人民教育出版社_5cd7e623.pdf", 90, [1, 2, 3]),
    ("数学", "9787107389160_义务教育教科书•数学_四年级_上册_人民教育出版社_1787020736474.pdf", 16, [1, 2]),
]
BOOK_DIR = os.environ.get("SMARTEDU_BOOK_DIR", "")
for label, fname, want_n, want_lv in BOOKS:
    srcp = os.path.join(BOOK_DIR, fname) if BOOK_DIR else ""
    if not srcp or not os.path.exists(srcp):
        print("  SKIP  %s（未找到样本，设 SMARTEDU_BOOK_DIR 可跑）" % label)
        continue
    work = os.path.join(TMP, "book_%s.pdf" % label)
    shutil.copy2(srcp, work)
    r = se.add_bookmarks(work)
    check("book/%s-count" % label, r.get("count"), want_n)
    check("book/%s-levels" % label, r.get("levels"), want_lv)
    d = fitz.open(work)
    check("book/%s-reread" % label, len(d.get_toc()), want_n)
    d.close()

print("\n---- fails=%d ----" % len(FAILS))
if MUTATED:
    print("MUTATED:", MUTATED)
if FAILS:
    print("FAILED:", ", ".join(FAILS))
    sys.exit(1)
