# -*- coding: utf-8 -*-
"""‏القولون التقرحي وكرون: الخبز المسموح هو الأبيض بس.

‏UNSAFE_FOODS["تقرحي"] كان فيها "خبز اسمر" بالنص، فـ"خبز ٢" من غير نوع (وجدول
الأكل بيحسبها خبز أسمر) و"توست أسمر" و"خبز كامل" كانوا بيوصلوا للمريض.
صاحب المشروع قرر يتقفل (٢٥ ديسمبر). النظام قليل البقايا بيطلب المكرر، فالأبيض
بيفضل مسموح، والخبز الجانبي بيتبدّل بيه بدل ما الوجبة تتشال.

Run with:  python3 tests/test_colitis_bread.py
"""

import contextlib
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("SECRET_KEY", "test-key")
os.environ.setdefault("ADMIN_PASSWORD", "pw123456")
os.environ["NUTRAX_DB"] = "/tmp/nutrax_colitis_bread_test.db"

with contextlib.redirect_stdout(io.StringIO()):
    import app as A  # noqa: E402
import meal_database as M  # noqa: E402

KEY = "تقرحي"
COND = "التهاب الأمعاء"


def _side(text):
    out = M.filter_by_conditions([{"meal": "🍗 صدر دجاج 150جم + " + text, "cal": 400, "p": 40}], [COND])
    return [m["meal"].split(" + ")[1] for m in out if "swapped_from" in m]


def test_bread_that_does_not_say_white_is_banned():
    for t in ("🍞 خبز", "🍞 خبز 2", "🍞 خبز 60جم", "🍞 خبز (230 kcal)", "🍞 خبز بلدي 2", "🍞 خبز عربي 60جم",
              "🍞 خبز مرقوق", "🍞 خبز كامل الحبوب", "🍞 خبز رَي", "🍞 خبز أسمر 60جم", "🍞 عيش بلدي 45جم",
              "🍞 توست 2", "🍞 توست أسمر 60جم", "🍞 توست كامل 2", "🍞 توست متعدد الحبوب 2",
              "🍗 رفيسة دجاج 200جم + خبز قديم 60جم"):
        assert M._contains_unsafe(t, KEY), t


def test_white_bread_stays_allowed():
    for t in ("🍞 خبز أبيض 60جم", "🍞 خبز ابيض", "🍞 توست أبيض 3", "🍞 خبز عربي أبيض 60جم",
              "🫓 رقاق أرز 2", "🥗 سلطة 150جم بدون خبز", "🍚 أرز أبيض مطبوخ 150جم"):
        assert not M._contains_unsafe(t, KEY), t


def test_other_conditions_are_untouched():
    for t in ("🍞 خبز 60جم", "🍞 توست أسمر 60جم"):
        for k in ("ضغط", "سكري", "قولون"):
            assert not M._contains_unsafe(t, k), (t, k)


def test_a_bread_side_becomes_white_bread_instead_of_losing_the_meal():
    for before, after in (
            ("🍞 خبز 60جم", "🍞 خبز أبيض 60جم"),
            ("🍞 خبز أسمر 60جم", "🍞 خبز أبيض 60جم"),
            ("🍞 خبز", "🍞 خبز أبيض"),
            ("🍞 خبز (230 kcal)", "🍞 خبز أبيض (230 kcal)"),
            ("🍞 خبز بلدي صغير 60جم", "🍞 خبز أبيض 60جم"),
            ("🍞 توست أسمر 60جم", "🍞 توست أبيض 60جم"),
            ("🍞 توست 2", "🍞 توست أبيض 2"),
            ("🍞 خبز الرقاق 60جم", "🍞 خبز أبيض 60جم"),
            ("🍞 توست كامل شريحتين", "🍞 توست أبيض شريحتين"),
            ("🥚 Avocado Toast (🍞 توست 2", "🥚 Avocado Toast (🍞 توست أبيض 2"),
            # ‏القطعة ٣٠ جم (meal_canon.BREAD_PIECE_G)؛ "خبز أبيض ٢" في الجدول ١٠٠ جم
            ("🍞 خبز عربي 3", "🍞 خبز أبيض 90جم")):
        assert _side(before) == [after], (before, _side(before))


def test_bread_inside_a_dish_is_dropped_not_swapped():
    assert _side("خبز قديم 60جم") == []


def test_the_swap_never_breaks_a_second_condition():
    """‏مع السيلياك الخبز الأبيض ممنوع برضه: مايوصلش قمح بأي اسم."""
    meals = [{"meal": "🍗 صدر دجاج 150جم + 🍞 خبز 60جم", "cal": 400, "p": 40}]
    for m in M.filter_by_conditions(meals, [COND, "الداء الزلاقي"]):
        assert not M._contains_unsafe(m["meal"], "جلوتين"), m
        assert not M._contains_unsafe(m["meal"], KEY), m


def test_a_colitis_week_has_only_white_bread():
    """‏بيقرا الخبز من نص الوجبة نفسه، مش من الفلتر اللي بيتختبر."""
    import re
    import routes_plans as RP
    from plan_engine import generate_weekly_plan
    with A.app.test_request_context("/"):
        for s, culture in enumerate(M.WEIGHT_LOSS):
            data = RP._demo_data("p0x1")
            data["symptoms"], data["culture"] = [COND], culture
            data["zigzag"] = RP.zigzag_from_data(data)
            with contextlib.redirect_stdout(io.StringIO()):
                plan = generate_weekly_plan(data, seed="bread-%d" % s)
            assert len(plan) == 7
            for d in plan:
                for k in ("breakfast", "lunch", "dinner", "snack"):
                    for seg in (d.get(k) or "").split(" + "):
                        if re.search("خبز|توست|عيش", seg):
                            assert re.search("[أا]بيض", seg), (culture, d["day"], k, seg)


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
