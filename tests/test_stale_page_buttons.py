# -*- coding: utf-8 -*-
"""أزرار المعاينة لازم تفضل شغالة لو الصفحة مفتوحة من بدري.

‏الدكتور (١٣ ديسمبر): "الزراير دي مش شغالة" -- الحذف والزايد والناقص،
والجرامات لما بتتكتب مابتتحفظش. السبب: توكن CSRF في الصفحة كان عمره
ساعة (افتراضي Flask-WTF). الصفحة اللي اتفتحت من أكتر من ساعة كل طلب
منها بيرجع 400، والجافاسكربت كانت بتبلع الغلط -- فالزرار بيبان إنه
مش بيعمل حاجة. اتكرر في متصفح حقيقي بتوكن عمره ٦ ثواني.

Run with:  python3 tests/test_stale_page_buttons.py
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("SECRET_KEY", "test-key")
os.environ.setdefault("ADMIN_PASSWORD", "pw123456")

import app as A   # noqa: E402

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_a_token_from_hours_ago_is_still_accepted():
    from flask_wtf.csrf import generate_csrf, validate_csrf
    real = time.time
    with A.app.test_request_context("/"):
        tok = generate_csrf()
        try:
            time.time = lambda: real() + 5 * 3600
            validate_csrf(tok)          # ‏بيرمي ValidationError لو انتهى
        finally:
            time.time = real


def test_a_failed_click_says_so_instead_of_doing_nothing():
    src = open(os.path.join(HERE, "templates", "preview.html"),
               encoding="utf-8").read()
    assert 'class="pv-err"' in src and 'role="alert"' in src, (
        "‏مافيش مكان يقول إن الضغطة فشلت")
    body = src[src.index("async function postSlot"):]
    body = body[:body.index("\n}\n")]
    assert "nxFail(" in body, "‏postSlot لسه بتبلع الغلط"


if __name__ == "__main__":
    import traceback
    ok = bad = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); ok += 1; print("  PASS ", name)
            except Exception:
                bad += 1; print("  FAIL ", name); traceback.print_exc()
    print("\n%d passed, %d failed" % (ok, bad))
    sys.exit(1 if bad else 0)
