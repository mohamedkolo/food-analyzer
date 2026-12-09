# -*- coding: utf-8 -*-
"""‏الصفحة الرئيسية: خفيفة، وبتقول الخدمة إيه، والـsplash مرة مع كل فتحة للموقع.

‏مراجعة تصميم ٢٦ نوفمبر (صاحب المشروع: "صلّح التلاتة على طول"):
  ١. ‏مشهد الـ3D كان بيحمّل three.module.js كامل -- ١.٢٧ ميجا من غير ضغط،
     لأن الملفات الثابتة كانت بتعدّي من غير gzip. صاحب المشروع اشتكى قبل
     كده إن الموقع تقيل من الأنيميشن.
  ٢. ‏الزائر الجديد كان بيشوف "NX في مشهد واحد" وجملة مصمم ("إضاءة، عمق،
     وحركة مربوطة بالتمرير")، ومفيش كلمة عن الخطط الغذائية مع الدكتور --
     المنتج اللي بيتباع.
  ٣. ‏شاشة الـsplash (١.٥ ثانية) كانت بتظهر في أول صفحة في كل تاب، حتى
     للي جاي من جوجل.

Run with:  python3 tests/test_landing_speed.py
"""

import gzip
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

os.environ.setdefault("SECRET_KEY", "test-key")
os.environ.setdefault("ADMIN_PASSWORD", "pw123456")
os.environ["NUTRAX_DB"] = "/tmp/nutrax_landing_speed_test.db"

import app as A  # noqa: E402

A.app.config["WTF_CSRF_ENABLED"] = False


def _landing(lang="ar"):
    c = A.app.test_client()
    c.get("/lang/" + lang)
    return c.get("/").get_data(as_text=True)


def test_the_3d_library_is_the_minified_build():
    html = _landing()
    m = re.search(r'"three"\s*:\s*"([^"]+)"', html)
    assert m and m.group(1).endswith(".min.js"), m and m.group(1)
    size = os.path.getsize(os.path.join(ROOT, m.group(1).lstrip("/")))
    assert size < 800_000, size


def test_static_scripts_go_out_compressed():
    c = A.app.test_client()
    r = c.get("/static/js/three.module.min.js", headers={"Accept-Encoding": "gzip"})
    assert r.status_code == 200 and r.headers.get("Content-Encoding") == "gzip", r.headers
    body = gzip.decompress(r.get_data())
    assert body == open(os.path.join(ROOT, "static/js/three.module.min.js"), "rb").read()
    assert len(r.get_data()) < 250_000, len(r.get_data())
    # ‏من غير Accept-Encoding: الملف زي ما هو
    r = c.get("/static/js/three.module.min.js")
    assert "Content-Encoding" not in r.headers and len(r.get_data()) > 600_000


def test_the_landing_says_what_the_service_is():
    html = _landing()
    assert "مربوطة بالتمرير" not in html and "في مشهد واحد" not in html, "لسه كلام المصمم"
    box = html[html.index('id="services"'):]
    for href in ("/book", "/pricing", "/foods", "/whey"):
        assert 'href="%s"' % href in box, href
    assert "د. محمد" in box
    # ‏الزائر مش لازم يعدّي المشهد كله (٥٢٠vh) عشان يوصل للخدمة
    assert re.search(r'href="#services"', html), "مفيش اختصار للخدمة من أول الصفحة"
    en = _landing("en")
    box = en[en.index('id="services"'):en.index("</section>", en.index('id="services"'))]
    assert not re.search(r"[؀-ۿ]", box), "عربي في النسخة الإنجليزي"


def _splash_runs(standalone, seen_local=False, seen_session=False, local_blocked=False):
    js = open(os.path.join(ROOT, "static/js/nx-splash.js"), encoding="utf-8").read()
    harness = """
const added = []; const writes = [];
const el = () => ({ style: {}, classList: { add() {} }, setAttribute() {}, addEventListener() {}, remove() {} });
const store = seen => ({ getItem() { return seen ? '1' : null; }, setItem(k) { writes.push(k); } });
global.sessionStorage = store(%s);
if (%s) { Object.defineProperty(global, 'localStorage', { get() { throw new Error('blocked'); } }); }
else { global.localStorage = store(%s); }
global.navigator = { standalone: false };
global.window = global;
global.matchMedia = q => ({ matches: q.includes('display-mode') ? %s : false });
global.document = { createElement: el, head: { appendChild: x => added.push(x) },
  body: { appendChild: x => added.push(x) }, documentElement: {} };
global.setTimeout = () => 0;
%s
console.log(added.length);
""" % (*(("true" if v else "false") for v in (seen_session, local_blocked, seen_local, standalone)), js)
    out = subprocess.run(["node", "-e", harness], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return int(out.stdout.strip())


def test_the_splash_shows_on_every_fresh_open_but_not_inside_one():
    """‏صاحب المشروع (٨ ديسمبر): اللوجو يظهر مع كل مرة يفتح فيها الموقع،
    مسجّل دخول ولا لأ -- مش أول زيارة على الجهاز بس. بس مش لما يرجع لتاب
    مفتوح في الخلفية، ولا مع كل ضغطة لينك جوه الموقع. ده بالظبط عمر
    sessionStorage: بيتمسح مع قفل التاب، وبيفضل لو الموبايل رجّع التاب."""
    if not shutil.which("node"):
        print("  (node not installed -- skipped)")
        return
    assert _splash_runs(standalone=False) > 0, "fresh browser open has no splash"
    assert _splash_runs(standalone=False, seen_local=True) > 0, "a visitor who came before must still get it on a new open"
    assert _splash_runs(standalone=False, seen_session=True) == 0, "it replays on every page inside the same open"
    assert _splash_runs(standalone=False, local_blocked=True) > 0, "blocked localStorage breaks the splash"
    assert _splash_runs(standalone=True) > 0, "the splash disappeared from the app"
    assert _splash_runs(standalone=True, seen_session=True) == 0, "app repeats within a session"
    assert _splash_runs(standalone=True, seen_local=True) > 0, "app launch must not depend on the browser flag"


# ‏شاشة الافتتاح بقت بترسم اللوجو (طلب صاحب المشروع ٨ ديسمبر، بفيديو
# مرجعي): خطوط إنشاء، بعدين محيط الـNX بيترسم، بعدين بيتملي، بعدين
# الاسم. الشكل لازم يكون اللوجو الرسمي نفسه، مش رسمة شبهه.

def _splash_dom(reduce=False):
    js = open(os.path.join(ROOT, "static/js/nx-splash.js"), encoding="utf-8").read()
    harness = """
const added = []; const waits = []; let clicks = 0;
const el = () => ({ style: {}, classList: { add() {} }, setAttribute() {},
  addEventListener(ev) { if (ev === 'click') clicks++; }, remove() {} });
const store = () => ({ getItem() { return null; }, setItem() {} });
global.sessionStorage = store(); global.localStorage = store();
global.navigator = { standalone: false };
global.window = global;
global.matchMedia = q => ({ matches: q.includes('reduced-motion') ? %s : false });
global.document = { createElement: el, head: { appendChild: x => added.push(x) },
  body: { appendChild: x => added.push(x) }, documentElement: {} };
global.setTimeout = (f, ms) => { waits.push(ms); return 0; };
%s
console.log(JSON.stringify({ css: added[0].textContent, html: added[1].innerHTML, waits, clicks }));
""" % ("true" if reduce else "false", js)
    out = subprocess.run(["node", "-e", harness], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    import json
    return json.loads(out.stdout)


def _landing_logo_box():
    src = open(os.path.join(ROOT, "templates/landing.html"), encoding="utf-8").read()
    pts = re.findall(r"\[([\d.]+),([\d.]+)\]", src[src.index("const LOGO_PTS"):src.index("];", src.index("const LOGO_PTS"))])
    xs = [float(x) for x, _ in pts]; ys = [float(y) for _, y in pts]
    return min(xs), min(ys), max(xs), max(ys)


def test_the_splash_draws_the_official_nx_mark():
    if not shutil.which("node"):
        print("  (node not installed -- skipped)")
        return
    d = _splash_dom()
    m = re.search(r'<path[^>]*class="mk"[^>]*\sd="([^"]+)"', d["html"]) or \
        re.search(r'<path[^>]*\sd="([^"]+)"[^>]*class="mk"', d["html"])
    assert m, "مفيش path للوجو في الـsplash"
    nums = [float(v) for v in re.findall(r"-?[\d.]+", m.group(1))]
    xs, ys = nums[0::2], nums[1::2]
    want = _landing_logo_box()
    got = (min(xs), min(ys), max(xs), max(ys))
    assert all(abs(a - b) < 1.5 for a, b in zip(got, want)), (got, want)
    # ‏المحيط بيترسم الأول (stroke) وبعدين بيتملي
    assert "stroke-dashoffset" in d["css"], "المحيط مش بيترسم"
    assert re.search(r"fill-opacity", d["css"]), "مفيش مرحلة ملء"
    assert 'class="gd' in d["html"], "مفيش خطوط إنشاء"
    assert "nx-icon-v2-512.png" not in d["html"], "لسه الصورة الثابتة"


def test_the_drawn_splash_still_gets_out_of_the_way():
    if not shutil.which("node"):
        print("  (node not installed -- skipped)")
        return
    d = _splash_dom()
    assert d["clicks"] == 1, "الضغطة مابقتش بتعدّي الـsplash"
    # ‏صاحب المشروع (٨ ديسمبر): "جامد بس عايزه يفتح أسرع" -- الرسم كله
    # بقى في ١.٢ ثانية بدل ٢.٤، وآخر حرف لازم يكون اتكتب قبل ما الشاشة تمشي.
    # ‏وبعدها (٩ ديسمبر): "الدخلة بقت سريعة جدًا، عايزها أبطأ شوية -- اللي
    # عايزه سريع هو فتح الموقع نفسه". فبقت ١.٨: نص المسافة بين الاتنين.
    hide = max(d["waits"])
    assert 1700 <= hide <= 1900, d["waits"]
    last = max(float(x) for x in re.findall(r"animation-delay:([\d.]+)s", d["html"]))
    assert last * 1000 + 300 <= hide, (last, hide)
    r = _splash_dom(reduce=True)
    assert max(r["waits"]) <= 700, r["waits"]
    # ‏اللي طالب حركة أقل بيشوف اللوجو مرسوم على طول، من غير رسم
    assert re.search(r"prefers-reduced-motion:reduce\)\{[^}]*animation:none", r["css"]), r["css"][-300:]


def test_the_splash_outline_has_no_trace_jitter():
    """‏صاحب المشروع شاف المعاينة (٨ ديسمبر): "حلو بس حاسه مبكسل". التتبّع
    الأصلي للأيقونة متاخد من صورة ٥١٢ بكسل، وفيه تعرّجات صغيرة (لفّة يمين
    وبعدها على طول لفّة شمال) بتبان على حافة اللوجو لما يتكبّر. أي تعرّج
    من النوع ده أكبر من ٨ درجات في الاتجاهين يبقى سِنّة."""
    if not shutil.which("node"):
        print("  (node not installed -- skipped)")
        return
    import math
    d = _splash_dom()
    m = re.search(r'class="mk"[^>]*\sd="([^"]+)"', d["html"])
    v = [float(x) for x in re.findall(r"-?[\d.]+", m.group(1))]
    P = list(zip(v[0::2], v[1::2])); n = len(P)
    turn = []
    for k in range(n):
        a, b, c = P[k - 1], P[k], P[(k + 1) % n]
        v1 = (b[0] - a[0], b[1] - a[1]); v2 = (c[0] - b[0], c[1] - b[1])
        turn.append(math.degrees(math.atan2(v1[0] * v2[1] - v1[1] * v2[0], v1[0] * v2[0] + v1[1] * v2[1])))
    zig = [P[k] for k in range(n) if turn[k] * turn[(k + 1) % n] < 0
           and abs(turn[k]) > 8 and abs(turn[(k + 1) % n]) > 8]
    assert not zig, "تعرّجات في حافة اللوجو عند: %s" % zig


def test_the_3d_scene_stops_drawing_when_it_is_off_screen():
    """‏المشهد كان بيرسم ٦٠ مرة في الثانية طول ما الصفحة مفتوحة، حتى بعد ما
    الزائر ينزل لقسم الخدمات والمشهد يختفي. قياس ٨ ديسمبر على موبايل
    (Pixel 7، معالج أبطأ ٤ مرات): وهو واقف تحت الصفحة، ٨٨٢ ms من كل ٢٠٠٠
    كانت فريمات متأخرة -- التمرير بيتقطّع والبطارية بتخلص والمشهد مش باين."""
    html = _landing()
    script = html[html.index('<script type="module">'):]
    assert "IntersectionObserver" in script, "مفيش مراقبة لظهور المشهد"
    assert "setAnimationLoop(null)" in script, "الرسم مابيقفش"


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print("PASS", name)
        except Exception as e:  # noqa: BLE001
            failed += 1
            print("FAIL", name, "--", repr(e)[:300])
    print("\n%d passed, %d failed" % (len(tests) - failed, failed))
    sys.exit(1 if failed else 0)
