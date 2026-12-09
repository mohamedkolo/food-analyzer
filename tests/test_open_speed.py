# -*- coding: utf-8 -*-
"""‏فتح التطبيق من الموبايل: الشاشة كانت بتفضل سودا ٦ ثواني.

‏تسجيل شاشة من صاحب المشروع (٩ ديسمبر، ٦:٢٤ الصبح، Render مدفوع مابينامش):
من لمسة الأيقونة لحد أول حاجة تتشاف (اللوجو) = ٦.٢ ثانية شاشة سودا،
وبعدها اللوجو ١.١ ثانية ولوحة التحكم. يعني الوقت كله قبل ما الصفحة توصل.

‏اللي في الكود:
  ١. ‏ملف الخطوط من Google كان بيوقّف رسم الصفحة لحد ما ينزل -- اتصال
     لدومين تاني (DNS + TLS) قبل أي بكسل. الخطوط نفسها display=swap أصلًا،
     يعني الصفحة كانت هتتعرض بخط النظام وتبدّل؛ الملف بس هو اللي كان بيحجز.
  ٢. ‏مافيش طريقة تعرف منها الوقت بيروح فين على السيرفر الحقيقي: لوحة
     التحكم ٢٦ استعلام ورا بعض، وNeon بينام بعد ٥ دقايق. /health?db=1 بقى
     بيقول أول استعلام خد قد إيه (فيه صحيان القاعدة) والتاني (رحلة واحدة).

Run with:  python3 tests/test_open_speed.py
"""

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

os.environ.setdefault("SECRET_KEY", "test-key")
os.environ.setdefault("ADMIN_PASSWORD", "pw123456")
os.environ["NUTRAX_DB"] = "/tmp/nutrax_open_speed_test.db"

import app as A  # noqa: E402

A.app.config["WTF_CSRF_ENABLED"] = False


def _font_links(html):
    return [tag for tag in re.findall(r"<link\b[^>]*>", html)
            if "fonts.googleapis.com/css" in tag]


def test_google_fonts_do_not_block_the_first_paint():
    pages = {"/login": A.app.test_client().get("/login").get_data(as_text=True)}
    c = A.app.test_client()
    uid = A.db_row("SELECT id FROM users WHERE email='admin@nutrax.com'")["id"]
    with c.session_transaction() as s:
        s["uid"] = uid
    pages["/dashboard"] = c.get("/dashboard").get_data(as_text=True)
    for url, html in pages.items():
        head = html[:html.index("</head>")]
        # ‏<noscript> بيتحسب بس لو الجافاسكربت مقفول
        live = re.sub(r"<noscript>.*?</noscript>", "", head, flags=re.S)
        links = _font_links(live)
        assert links, "%s: الخطوط اختفت" % url
        for tag in links:
            assert 'media="print"' in tag and "onload=" in tag, "%s: %s" % (url, tag)


def test_health_db_reports_how_long_the_database_took():
    r = A.app.test_client().get("/health?db=1")
    body = r.get_json()
    assert body["db"] == "ok", body
    ms = body.get("db_ms")
    assert isinstance(ms, dict) and set(ms) == {"first", "second"}, body
    assert all(isinstance(v, (int, float)) and v >= 0 for v in ms.values()), ms
    # ‏/health العادية مابتلمسش القاعدة (docs/keep-awake.md)
    assert "db_ms" not in A.app.test_client().get("/health").get_json()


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
