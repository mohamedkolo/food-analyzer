# -*- coding: utf-8 -*-
"""‏الهيدر العام على الموبايل: سطرين بالكتير.

‏تقييم ١٥ ديسمبر: /book على موبايل ٣٧٥px الهيدر طلع ٣ سطور (١١٥px): اللوجو،
وبعده اللينكات الأربعة، وزرار «تسجيل الدخول» لوحده في سطر تالت. السبب إن
اللينكات والزرار في نفس الصف وبيلفّوا مع بعض. دلوقتي اللوجو والزرار في سطر،
واللينكات في سطر واحد مابيلفّش (بيتسحب بالعرض لو العرض ضاق).

‏المقاس نفسه اتشاف بالمتصفح (Playwright ٣٧٥px)؛ الاختبار هنا بيمسك البنية
اللي بتضمنه، عشان الطقم مافيهوش متصفح.

Run with:  python3 tests/test_public_header_mobile.py
"""

import contextlib
import io
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("SECRET_KEY", "test-key")
os.environ.setdefault("ADMIN_PASSWORD", "pw123456")
os.environ["NUTRAX_DB"] = "/tmp/nutrax_public_header_test.db"

with contextlib.redirect_stdout(io.StringIO()):
    import app as A  # noqa: E402

TPL = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "templates", "_public_header.html")


def _book_html():
    with A.app.test_client() as c:
        r = c.get("/book")
        assert r.status_code == 200, r.status_code
        return r.get_data(as_text=True)


def test_the_page_links_sit_together_in_one_nav():
    html = _book_html()
    nav = re.search(r'<nav class="pub-links"[^>]*>(.*?)</nav>', html, re.S)
    assert nav, "‏اللينكات لازم تبقى في nav واحد لوحدها"
    for href in ("/foods", "/book", "/pricing", "/lang/"):
        assert 'href="%s' % href in nav.group(1), href
    assert 'href="/login"' not in nav.group(1), "‏زرار الدخول بره سطر اللينكات"


def test_on_a_phone_the_links_stay_on_one_line():
    css = open(TPL, encoding="utf-8").read()
    mobile = re.search(r"@media \(max-width:600px\)\{(.*?)\n  \}", css, re.S).group(1)
    rule = re.search(r"\.pub-links\{([^}]*)\}", mobile).group(1)
    assert "flex-wrap:nowrap" in rule and "overflow-x:auto" in rule, rule
    h = int(re.search(r"--header-h:(\d+)px", mobile).group(1))
    assert h <= 100, h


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
