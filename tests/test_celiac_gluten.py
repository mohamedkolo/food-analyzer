# -*- coding: utf-8 -*-
"""‏السيلياك: كل قمح ممنوع -- مش "خبز" و"توست" بس.

‏مراجعة ١ ديسمبر: UNSAFE_FOODS["جلوتين"] كان فيها "خبز" و"توست"، بس مش
"عيش" (عيش بلدي/شامي/محمص -- قمح)، ولا "قمح"/"بليلة"، ولا الشوفان والكورن
فليكس. فـ١٩ وجبة طفل فيها عيش كانت بتوصل لطفل عنده سيلياك. صاحب المشروع قرر
تتقفل (١ ديسمبر). المصدر: NIDDK -- القمح والشعير والجاودار ممنوعين،
والشوفان بس لو مكتوب عليه خالي من الجلوتين (التلوّث)، والكورن فليكس العادي
فيه شعير (مالت).

Run with:  python3 tests/test_celiac_gluten.py
"""

import contextlib
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("SECRET_KEY", "test-key")
os.environ.setdefault("ADMIN_PASSWORD", "pw123456")
os.environ["NUTRAX_DB"] = "/tmp/nutrax_celiac_test.db"

with contextlib.redirect_stdout(io.StringIO()):
    import app as A  # noqa: E402,F401
import meal_database as M  # noqa: E402

KEY = "جلوتين"


def test_wheat_by_any_name_is_banned():
    for t in ("🍞 عيش بلدي 45جم", "🫓 عيش شامي 60جم", "🍞 عيش محمص 45جم", "🥣 بليلة قمح 120جم",
              "🥣 بليلة باللبن 150جم", "🌾 قمح مسلوق 100جم", "🥣 شوفان خام 40جم", "🥣 كورن فليكس 30جم",
              "🥣 هريس 150جم", "🍲 جريش 150جم", "🍲 شوربة شعرية 200مل", "🍲 كسكس 150جم",
              "🍞 خبز ثريد 60جم", "🫓 مرقوق 150جم"):
        assert M._contains_unsafe(t, KEY), t


def test_oats_and_cornflakes_labelled_gluten_free_stay():
    for t in ("🥣 شوفان خالي من الجلوتين 40جم", "🥣 كورن فليكس خالي من الجلوتين 30جم",
              "🥣 شوفان (خالي من الجلوتين) 40جم"):
        assert not M._contains_unsafe(t, KEY), t


def test_naturally_gluten_free_food_is_not_caught():
    for t in ("🍚 أرز أبيض مطبوخ 150جم", "🥔 بطاطس مسلوقة 150جم", "🍗 صدر دجاج 150جم", "🫓 رقاق أرز 2",
              "🌽 ذرة 100جم", "🥗 سلطة خضراء 150جم"):
        assert not M._contains_unsafe(t, KEY), t


def test_other_conditions_are_untouched():
    assert not M._contains_unsafe("🍞 عيش بلدي 45جم", "ضغط")
    assert not M._contains_unsafe("🥣 شوفان خام 40جم", "سكري")



def test_a_plain_bread_side_becomes_sweet_potato_for_celiac():
    """‏غدا المغربي للتضخيم نزل لـ٨ وجبات آمنة للسيلياك (أقل من ١٠)، وأغلب اللي
    اتشال فيه "🍞 خبز 60جم" جنب الطبق. الخبز الجانبي بيتبدّل بطاطا حلوة بنفس
    النشويات (بديل نشويات: ٣٠ جم خبز = ١٥ جم كارب ≈ ٧٥ جم بطاطا حلوة)،
    والبطاطا الحلوة مش ممنوعة على أي حالة."""
    meals = [{"meal": "🥩 طاجين لحم 220جم + 🍞 خبز 60جم + 🥗 سلطة خضراء 150جم", "cal": 600, "p": 45},
             {"meal": "🍗 رفيسة دجاج 200جم + خبز قديم 60جم", "cal": 500, "p": 35}]
    out = [m["meal"] for m in M.filter_by_conditions(meals, ["الداء الزلاقي"])]
    assert "🥩 طاجين لحم 220جم + 🍠 بطاطا حلوة 150جم + 🥗 سلطة خضراء 150جم" in out, out
    assert not any("رفيسة" in t for t in out), out           # ‏الخبز جوه الطبق: بيتشال
    # ‏ومريض السكر + السيلياك: البطاطا الحلوة بتعدّي الاتنين
    out = [m["meal"] for m in M.filter_by_conditions(meals[:1], ["الداء الزلاقي", "سكري النوع الثاني"])]
    assert out and "بطاطا حلوة 150جم" in out[0], out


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
