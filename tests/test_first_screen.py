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


def _install_bar(path, seen_before, ios=True, dismissed=False):
    """‏بيشغّل سكريبت الشريط من الصفحة نفسها في node، ويرجّع هل ظهر."""
    html = _page(path)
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


def test_install_bar_close_button_has_a_name():
    html = _page("/pricing")
    m = re.search(r'<button id="pwaInstallClose"[^>]*>', html)
    assert m and "aria-label=" in m.group(0), "زرار ✕ من غير اسم لقارئ الشاشة"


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
