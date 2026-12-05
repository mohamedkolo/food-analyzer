# -*- coding: utf-8 -*-
"""‏ورقة العميل من غير إيموجي.

‏صاحب المشروع (٥ ديسمبر): "شيل الصور الصغيره جنب الاكل، بحسها مش موقع
برفشنل". الورقة كان فيها إيموجي جنب كل صنف ("🍞 توست أبيض 4 + 🍌 موز")
وجنب اسم كل وجبة (🌅 ☀️ 🌙 🍎)، وفي زرار الـPDF.

‏الإيموجي بيتشال وقت العرض بس: النص المتخزّن بيفضل زي ما هو، لأن
التبديلات الطبية (INGREDIENT_SWAPS) والجداول المحفوظة مكتوبة بيه.

Run with:  python3 tests/test_no_emoji_on_sheet.py
"""

import contextlib
import io
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("SECRET_KEY", "test-key")
os.environ.setdefault("ADMIN_PASSWORD", "pw123456")
os.environ["NUTRAX_DB"] = "/tmp/nutrax_no_emoji_test.db"

with contextlib.redirect_stdout(io.StringIO()):
    import app as A  # noqa: E402

EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿⬀-⯿️]")
MEAL = "🍞 توست أبيض 4 + 🍌 موز 2 + 🥛 زبادي خالي الدسم 330جم"


def _tokens():
    """‏توكن لكل عيّنة: نفس طريقة routes_plans._demo_data في اختيار العميل."""
    import zlib
    import routes_plans as RP
    n = len(RP._DEMO_PROFILES)
    return [next("e%dx%d" % (pi, k) for k in range(1000)
                 if zlib.crc32(("e%dx%d" % (pi, k)).encode()) % n == pi) for pi in range(n)]


def test_a_meal_is_shown_without_emoji_in_both_languages():
    import core
    import routes_plans as RP
    with A.app.test_request_context("/"):
        for fn in (core.meal_sheet, core.meal_en, RP._meal_display):
            out = fn(MEAL)
            assert not EMOJI.search(out), (fn.__name__, out)
            assert out.startswith("توست أبيض 4") and "+ موز 2 +" in out, (fn.__name__, out)
        assert [i["name_label"] for i in core.meal_items(MEAL)][:2] == ["توست أبيض", "موز"]


def test_the_client_sheet_has_no_emoji():
    c = A.app.test_client()
    for tok in _tokens():
        html = c.get("/demo/%s" % tok).get_data(as_text=True)
        found = sorted(set(EMOJI.findall(html)))
        assert not found, (tok, found)


def test_the_pdf_has_no_emoji():
    import routes_plans as RP
    from plan_engine import generate_weekly_plan, sheet_html
    with A.app.test_request_context("/"):
        for tok in _tokens()[:3]:
            data = RP._demo_data(tok)
            data["zigzag"] = RP.zigzag_from_data(data)
            with contextlib.redirect_stdout(io.StringIO()):
                plan = generate_weekly_plan(data, seed="emoji:" + tok)
            found = sorted(set(EMOJI.findall(sheet_html(data, plan))))
            assert not found, (tok, found)


def test_the_stored_meal_keeps_its_text():
    """‏العرض بس اللي بيتغيّر: الوجبة المتخزّنة زي ما هي."""
    import routes_plans as RP
    from plan_engine import generate_weekly_plan
    with A.app.test_request_context("/"):
        data = RP._demo_data(_tokens()[1])
        data["zigzag"] = RP.zigzag_from_data(data)
        with contextlib.redirect_stdout(io.StringIO()):
            plan = generate_weekly_plan(data, seed="emoji-store")
    assert any(EMOJI.search(d.get("lunch") or "") for d in plan)


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print("PASS", name)
        except Exception as e:  # noqa: BLE001
            failed += 1
            print("FAIL", name, "--", repr(e)[:600])
    print("\n%d passed, %d failed" % (len(tests) - failed, failed))
    sys.exit(1 if failed else 0)
