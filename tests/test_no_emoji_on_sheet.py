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


def _template(name):
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    src = open(os.path.join(root, "templates", name), encoding="utf-8").read()
    return re.sub(r"\{#.*?#\}|<!--.*?-->", "", src, flags=re.S)


def test_pricing_and_welcome_have_no_emoji():
    """‏صاحب المشروع (٢٥ ديسمبر): شيل الإيموجي من الأسعار والترحيب وأعلام
    المطابخ. علامة ✓ حرف في الخط، مش إيموجي."""
    from payments import PRICING
    for name in ("pricing.html", "subscription_required.html", "onboarding.html", "request_plan.html"):
        found = sorted(set(EMOJI.findall(_template(name).replace("✓", ""))))
        assert not found, (name, found)
    assert not EMOJI.search(repr(PRICING)), EMOJI.findall(repr(PRICING))


def test_cuisines_have_no_flags():
    flags = re.compile("[\U0001F1E6-\U0001F1FF\U0001F30D]")
    for name in ("generate.html", "preview.html", "knowledge_hub.html"):
        lines = [l.strip()[:80] for l in _template(name).splitlines()
                 if flags.search(l) and re.search("مصري|خليجي|شامي|مغربي|عالمي", l)]
        assert not lines, (name, lines)


def test_the_welcome_page_says_the_doctor_reviews_every_plan():
    """‏الموقع بيعمل مسودة ود. محمد بيراجعها، فـ"مش خوارزمية" ماكانتش دقيقة."""
    src = _template("onboarding.html")
    assert "خوارزمية" not in src and "algorithm" not in src
    assert "كل خطة بيراجعها د. محمد بنفسه" in src


def _edit_js(case):
    """‏كود "دوس عشان تعدّل" من preview.html، شغّال على node."""
    import json
    import subprocess
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    src = open(os.path.join(here, "templates", "preview.html"), encoding="utf-8").read()
    a = src.index("function nxPlain(")
    b = src.index("\n}\n", a) + 3
    code = src[a:b] + "\n" + case
    out = subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_the_edit_box_shows_the_meal_without_emoji():
    """‏صاحب المشروع (٧ ديسمبر): "شيل الصور من خانة التعديل كمان". الخانة
    بتبدأ من النص المتخزّن، فكانت بتطلّع الإيموجي اللي اتشال من العرض."""
    shown = _edit_js("console.log(JSON.stringify(nxPlain(%s)))" % __import__("json").dumps(MEAL, ensure_ascii=False))
    assert shown == "توست أبيض 4 + موز 2 + زبادي خالي الدسم 330جم", shown
    src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "templates", "preview.html"), encoding="utf-8").read()
    assert "textarea.value = nxPlain(nxHide(currentText, textarea._nxAllowed));" in src


def test_opening_and_closing_the_edit_box_does_not_rewrite_the_meal():
    """‏الخانة بتحفظ لما تتقفل. لو الدكتور فتحها وقفلها من غير ما يغيّر حاجة،
    الوجبة بتتحفظ زي ما كانت (بإيموجيها)، مش بالنص اللي اتعرض في الخانة."""
    src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "templates", "preview.html"), encoding="utf-8").read()
    assert "if (textarea.value === shownText) newText = currentText;" in src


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
