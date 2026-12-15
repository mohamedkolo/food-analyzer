# -*- coding: utf-8 -*-
"""‏أول شاشة: الحجز باين من غير تمرير، وشريط "ثبّت التطبيق" مايغطّيش حاجة.

‏مراجعة ١٠ ديسمبر على آيفون ١٣:
  ١. ‏زرار "احجز استشارة" كان أول ظهور له في قسم الخدمات، على بعد
     ٣٥٠٠ بكسل (٤ شاشات) تحت مشهد اللوجو. الزائر اللي جاي يحجز كان
     لازم يعرف إن فيه لينك "اعرف الخدمة" ويدوس عليه.
  ٢. ‏شريط التثبيت كان بيطلع على آيفون بعد ٢.٥ ثانية من أول زيارة،
     وبيغطّي لينك "اعرف الخدمة" في الصفحة الرئيسية ونتيجة المحلل في
     /whey. زائر لسه مايعرفش الموقع مش هيثبّته، والشريط بيقفل له المحتوى.

Run with:  python3 tests/test_first_screen.py
"""

import json
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

os.environ.setdefault("SECRET_KEY", "test-key")
os.environ.setdefault("ADMIN_PASSWORD", "pw123456")
os.environ["NUTRAX_DB"] = "/tmp/nutrax_first_screen_test.db"

import app as A  # noqa: E402

A.app.config["WTF_CSRF_ENABLED"] = False


def _page(path, lang="ar"):
    c = A.app.test_client()
    c.get("/lang/" + lang)
    return c.get(path).get_data(as_text=True)


def test_booking_is_on_the_first_screen():
    for lang in ("ar", "en"):
        html = _page("/", lang)
        hero = html[html.index('id="cap0"'):html.index('id="cap1"')]
        assert 'href="/book"' in hero, "زرار الحجز مش في أول شاشة (%s)" % lang
        assert 'href="#services"' in hero, "اختصار الخدمة اتشال (%s)" % lang
    en = _page("/", "en")
    hero = en[en.index('id="cap0"'):en.index('id="cap1"')]
    assert not re.search(r"[؀-ۿ]", re.sub(r"<[^>]+>", "", hero)), "عربي في النسخة الإنجليزي"


def _install_bar(path, seen_before, ios=True, dismissed=False, src=None):
    """‏بيشغّل سكريبت الشريط من الصفحة نفسها في node، ويرجّع هل ظهر.
    ‏src: صفحة تانية ناخد منها السكريبت لما path محتاجة تسجيل دخول."""
    html = _page(src or path)
    start = html.index('<div id="pwaInstallBar"')
    script = html[html.index("<script>", start) + 8:html.index("</script>", start)]
    harness = """
const els = {};
const el = id => els[id] || (els[id] = { id, style: {}, textContent: '', offsetHeight: 64,
  addEventListener() {} });
const store = {};
if (%s) store.pwaSeen = '1';
if (%s) store.pwaDismissed = String(Date.now());
global.localStorage = { getItem: k => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } };
global.window = global;
global.addEventListener = () => {};
global.matchMedia = () => ({ matches: false });
Object.defineProperty(global, 'navigator', { value: { standalone: false,
  userAgent: %s }, configurable: true });
global.location = { pathname: %s };
global.document = { getElementById: el, body: el('body') };
const timers = []; global.setTimeout = f => timers.push(f);
%s
timers.forEach(f => f());
console.log(JSON.stringify({ shown: els.pwaInstallBar.style.display === 'flex',
  pad: els.body.style.paddingBottom || '', seen: store.pwaSeen || null }));
""" % ("true" if seen_before else "false", "true" if dismissed else "false",
       json.dumps("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)" if ios else "Mozilla/5.0 (X11; Linux)"),
       json.dumps(path), script)
    out = subprocess.run(["node", "-e", harness], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_install_bar_waits_for_a_returning_visitor():
    if not shutil.which("node"):
        print("  (node not installed -- skipped)")
        return
    first = _install_bar("/pricing", seen_before=False)
    assert not first["shown"], "الشريط طالع لزائر أول مرة"
    assert first["seen"] == "1", "الزيارة الأولى مااتسجّلتش، فالشريط مش هيطلع أبدًا"
    again = _install_bar("/pricing", seen_before=True)
    assert again["shown"], "الشريط اختفى خالص حتى للي راجع"
    assert again["pad"], "الشريط بيغطّي آخر الصفحة -- مفيش مسافة تحت المحتوى"
    assert not _install_bar("/pricing", seen_before=True, dismissed=True)["shown"], "رجع بعد ما اتقفل"


def test_install_bar_never_covers_the_landing_or_the_analyzer():
    if not shutil.which("node"):
        print("  (node not installed -- skipped)")
        return
    for path in ("/", "/whey"):
        assert not _install_bar(path, seen_before=True)["shown"], path


# ‏مراجعة ١٥ ديسمبر: الشريط كان بيطلع أول ما العميل يسجّل دخول، فوق آخر
# كروت لوحة التحكم. دي الصفحة اللي جاي يشتغل فيها، مش وقت إعلان.
def test_install_bar_never_covers_the_dashboard():
    if not shutil.which("node"):
        print("  (node not installed -- skipped)")
        return
    assert not _install_bar("/dashboard", seen_before=True, src="/pricing")["shown"]


# ‏نفس المراجعة: الخدمة والسعر كانوا بيبتدوا بعد مشهد الـ3D (٥٢٠vh) -- ٥
# شاشات تمرير على الموبايل. بلوك قصير بيطلع في تاني شاشة فوق المشهد.
def test_service_and_price_are_on_the_second_screen():
    from payments import PLAN_PRICES
    egp = PLAN_PRICES["consultation"]["EGP"]
    for lang in ("ar", "en"):
        html = _page("/", lang)
        story = html[html.index('id="sc3Story"'):html.index('id="services"')]
        assert 'id="quickService"' in story, "مفيش بلوك خدمة وسعر في تاني شاشة (%s)" % lang
        block = story[story.index('id="quickService"'):]
        block = block[:block.index("</aside>")]
        assert str(egp) in block, "السعر مش في البلوك (%s)" % lang
        assert 'href="/book"' in block and 'href="/pricing"' in block
    rule = _css_rule(_page("/"), ".sc3-quick")
    assert re.search(r"top:\s*100vh", rule), rule


def test_install_bar_close_button_has_a_name():
    html = _page("/pricing")
    m = re.search(r'<button id="pwaInstallClose"[^>]*>', html)
    assert m and "aria-label=" in m.group(0), "زرار ✕ من غير اسم لقارئ الشاشة"


# ‏مراجعة ١١ ديسمبر (صاحب المشروع وافق على البنود): على ديسكتوب ١٤٤٠ العنوان
# كان ١٢٠ بكسل لازق في الحافتين وأكبر من زرار الحجز واللوجو، ولينكات الشريط
# ١٢ بكسل جنبه، واسم البراند متكرر ٣ مرات في أول شاشة.

def _css_rule(html, selector):
    m = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", html)
    assert m, selector
    return m.group(1)


def test_desktop_headline_leaves_room_for_the_button():
    rule = _css_rule(_page("/"), ".sc3-cap-hero h1")
    top = re.search(r"font-size:\s*clamp\([^,]+,[^,]+,\s*(\d+)px\)", rule)
    assert top and int(top.group(1)) <= 96, rule


def test_desktop_nav_links_are_readable():
    html = _page("/")
    m = re.search(r"@media \(min-width: 761px\) \{[^@]*?\.sc-links a \{[^}]*font-size:\s*(\d+)px", html)
    assert m and int(m.group(1)) >= 15, "لينكات الشريط لسه ١٢ بكسل على الديسكتوب"


def test_the_brand_is_not_repeated_above_the_logo():
    assert "N U T R A X" not in _page("/"), "سطر N U T R A X لسه موجود"


def test_install_bar_uses_the_icon_set_and_theme_colours():
    html = _page("/pricing")
    bar = html[html.index('<div id="pwaInstallBar"'):html.index("</div>\n<script>", html.index('<div id="pwaInstallBar"'))]
    assert "📲" not in bar, "إيموجي بدل أيقونة"
    assert "fa-" in bar, "مفيش أيقونة من مكتبة الأيقونات"
    close = re.search(r'<button id="pwaInstallClose"[^>]*>', bar).group(0)
    assert "#fff" not in close, "لون ✕ ثابت مش من الثيم"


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
