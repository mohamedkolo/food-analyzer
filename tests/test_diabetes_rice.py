# -*- coding: utf-8 -*-
"""‏السكري: الرز الأبيض ممنوع، حتى لو الوجبة كاتبة "ارز" من غير نوع.

‏مراجعة ١ ديسمبر (meal_canon): UNSAFE_FOODS["سكري"] كانت فيها "ارز ابيض"
بس، والمطابقة نصّية -- فوجبات المكتبة المكتوب فيها "ارز ١٠٠جم" (وهي رز أبيض:
الجسر بيحسبها "أرز أبيض مطبوخ") كانت بتوصل لمريض السكر. صاحب المشروع قرر
يتقفل الرز من غير نوع على السكري (١ ديسمبر). الرز البني بيفضل مسموح.

Run with:  python3 tests/test_diabetes_rice.py
"""

import contextlib
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("SECRET_KEY", "test-key")
os.environ.setdefault("ADMIN_PASSWORD", "pw123456")
os.environ["NUTRAX_DB"] = "/tmp/nutrax_diabetes_rice_test.db"

with contextlib.redirect_stdout(io.StringIO()):
    import app as A  # noqa: E402
import meal_database as M  # noqa: E402


def test_rice_without_a_type_is_banned_for_diabetes():
    for text in ("🍚 ارز 100جم", "🍚 أرز 150جم", "🍚 رز 120جم", "🍚 ارز قليل 100جم",
                 "🍚 أرز أبيض مطبوخ 150جم", "🍚 أرز بسمتي مطبوخ 150جم", "🍗 دجاج 150جم + 🍚 ارز 100جم"):
        assert M._contains_unsafe(text, "سكري"), text


def test_brown_rice_stays_allowed_for_diabetes():
    for text in ("🍚 ارز بني 100جم", "🍚 أرز بني مطبوخ 150جم", "🍚 أرز بنى مطهى 150جم",
                 "🥗 سلطة 150جم بدون ارز"):
        assert not M._contains_unsafe(text, "سكري"), text


def test_rice_is_not_banned_for_other_conditions_because_of_this():
    assert not M._contains_unsafe("🍚 ارز 100جم", "ضغط")


def test_a_plain_rice_side_becomes_brown_rice_instead_of_losing_the_meal():
    """‏قفل الرز لوحده شال وجبات غدا كتير من طابور السكري (غدا مصري للمحافظة
    بقى ٧ وجبات)، والأسبوع بقى دجاج ٦ مرات. طبق جانبي "ارز ١٠٠جم" بيتبدّل
    بالرز البني بنفس الوزن، والوجبة بتفضل."""
    meals = [{"meal": "🍗 صدر دجاج 150جم + 🍚 ارز 100جم + 🥗 سلطة 150جم", "cal": 450, "p": 45},
             {"meal": "🍲 ملوخية بالأرز 200جم", "cal": 300, "p": 10}]
    out = M.filter_by_conditions(meals, ["سكري النوع الثاني"])
    texts = [m["meal"] for m in out]
    assert "🍗 صدر دجاج 150جم + 🍚 أرز بني مطبوخ 100جم + 🥗 سلطة 150جم" in texts, texts
    assert not any("ملوخية" in t for t in texts), texts      # ‏طبق بالرز مش جنب: بيتشال زي الأول
    # ‏والمريض اللي مش سكري ماحدّش بيغيّر رزه
    assert M.filter_by_conditions(meals, ["ضغط الدم المرتفع"])[0]["meal"] == meals[0]["meal"]


def test_a_diabetic_week_has_no_white_rice():
    import zlib
    import routes_plans as RP
    from plan_engine import generate_weekly_plan
    with A.app.test_request_context("/"):
        pi = 0                                    # ‏عيّنة سكري النوع الثاني
        assert "سكري النوع الثاني" in RP._DEMO_PROFILES[pi][7]
        for s in range(3):
            tok = next("p%dx%d" % (pi, k) for k in range(1000)
                       if zlib.crc32(("p%dx%d" % (pi, k)).encode()) % len(RP._DEMO_PROFILES) == pi)
            data = RP._demo_data(tok)
            data["zigzag"] = RP.zigzag_from_data(data)
            with contextlib.redirect_stdout(io.StringIO()):
                plan = generate_weekly_plan(data, seed="rice-%d" % s)
            for d in plan:
                for k in ("breakfast", "lunch", "dinner", "snack"):
                    assert not M._contains_unsafe(d.get(k) or "", "سكري"), (d["day"], k, d.get(k))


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
