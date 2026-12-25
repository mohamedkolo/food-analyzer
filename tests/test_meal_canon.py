# -*- coding: utf-8 -*-
"""‏أرقام الجداول = أكل الجداول.

‏مراجعة ٣٠ نوفمبر: ١٦٨ يوم اتولّدوا لـ٦ عملاء، والرقم المكتوب في ٧٣ يوم
كان أكبر من الأكل اللي في اليوم بأكتر من ٢٠٪ (يوم مكتوب ١٥٤٥ وأكله
~١٠٠٠). السبب: من ١٦٤٢ وجبة في المكتبة، ٢٦٠ بس كانت بتتحسب من أكلها؛
الباقي بيتجمع من رقم مكتوب بالإيد، وفيه أرقام ضعف الأكل ("جبن قريش ١٥٠جم
+ خيار + طماطم + زيتون" مكتوب ٦٢٠ سعرة / ٤٣ جم بروتين، وأكلها ٢٥٢ / ١٩).

‏الحل (meal_canon.py): الاسم العام في الوجبة ("خبز ٢"، "سلطة"، "جبن")
بيتكتب باسم صنفه في جدول الأكل، فالوجبة تتحسب من أكلها، ورقمها بيتحسب
منه -- مش مكتوب بالإيد.

Run with:  python3 tests/test_meal_canon.py
"""

import io
import contextlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("SECRET_KEY", "test-key")
os.environ.setdefault("ADMIN_PASSWORD", "pw123456")
os.environ["NUTRAX_DB"] = "/tmp/nutrax_meal_canon_test.db"

with contextlib.redirect_stdout(io.StringIO()):
    import app as A  # noqa: E402,F401
import meal_canon as C       # noqa: E402
import meal_macros as MM     # noqa: E402


def test_generic_names_are_written_as_table_rows():
    cases = {
        "🍞 خبز 2": "🍞 خبز أسمر 60جم",              # ‏قطعة = ٣٠ جم (بديل نشويات = ٨٠ سعرة)
        "🍞 خبز عربي 3": "🍞 خبز أسمر 90جم",
        "🥗 سلطة 150جم": "🥗 سلطة خضراء 150جم",
        "🧀 جبن 60جم": "🧀 جبن قريش 60جم",            # ‏ألبان قليلة الدسم
        "🍚 ارز 100جم": "🍚 أرز أبيض مطبوخ 100جم",
        "🥑 افوكادو نص ثمرة": "🥑 أفوكادو 75جم",
        "🐟 سمك مشوي 200جم": "🐟 سمك بلطى مشوى او بالفرن 200جم",
        "🥚 بيضة": "🥚 بيضة كاملة 1",
    }
    for raw, want in cases.items():
        # ‏keys=(): عميل من غير حالات
        assert C.canon_segment(raw, ()) == want, (raw, C.canon_segment(raw, ()))


def test_a_name_that_would_change_a_conditions_verdict_stays():
    """‏"لبن" ممنوع على الصدفية و"حليب اللوز" لأ. التحويل مايفتحش ولا يقفل أكل
    لحالة."""
    assert C.canon_segment("🥛 لبن لوز 200مل", ()) == "🥛 حليب اللوز غير محلى 200مل"
    assert C.canon_segment("🥛 لبن لوز 200مل", ("صدفية",)) == "🥛 لبن لوز 200مل"
    # ‏والمكتبة المشتركة بتتكتب بس باللي مابيغيّرش حكم أي حالة
    assert C.canon_segment("🥛 لبن لوز 200مل") == "🥛 لبن لوز 200مل"
    # ‏الخبز كان المثال هنا: "خبز" كان مسموح على القولون التقرحي و"خبز أسمر"
    # ممنوع. من ٢٥ ديسمبر أي خبز مش مكتوب عليه أبيض ممنوع عليه، فالحكم واحد،
    # والتحويل بقى آمن في المكتبة. والمريض نفسه بياخد خبز أبيض (INGREDIENT_SWAPS).
    assert C.canon_segment("🍞 خبز 2", ("تقرحي",)) == "🍞 خبز أسمر 60جم"
    assert C.canon_segment("🍞 خبز 2", ("ضغط",)) == "🍞 خبز أسمر 60جم"
    assert C.canon_segment("🍞 خبز 2") == "🍞 خبز أسمر 60جم"
    # ‏الرز كان المثال هنا: "ارز" كان مسموح على التكيس و"أرز أبيض" ممنوع. من ٥
    # ديسمبر "ارز" من غير نوع ممنوع على السكري والتكيس والإمساك -- كل الحالات
    # اللي بتمنع "ارز ابيض" -- فالحكم واحد في كل حالة، والتحويل بقى آمن في المكتبة.
    assert C.canon_segment("🍚 ارز 100جم", ("تكيس",)) == "🍚 أرز أبيض مطبوخ 100جم"
    assert C.canon_segment("🍚 ارز 100جم") == "🍚 أرز أبيض مطبوخ 100جم"


def test_a_dish_name_that_only_contains_the_word_is_left_alone():
    for raw in ("🥗 سلطة تونة 150جم", "🍢 كبة مشوية 6", "🍞 خبز الشعير 60جم", "🧀 جبن شيدر 30جم"):
        assert C.canon_segment(raw, ()) == raw, (raw, C.canon_segment(raw, ()))


def test_every_target_is_a_table_row_that_computes_exactly():
    for name in C.targets():
        r = MM.macros("%s 100جم" % name)
        assert r["exact"], (name, r["items"][0].get("unresolved"))


def test_a_computable_library_meal_carries_its_computed_numbers():
    meals = C.library_meals()
    exact = [m for m in meals if MM.macros(m["meal"])["exact"]]
    assert len(exact) >= 600, "وجبات بتتحسب من أكلها: %d" % len(exact)
    for m in exact:
        r = MM.macros(m["meal"])
        assert abs(m["cal"] - r["cal"]) <= 1 and abs(m["p"] - r["p"]) <= 1, (m["meal"], m["cal"], r["cal"])


def test_the_owner_example_now_says_what_is_on_the_plate():
    m = next(m for m in C.library_meals() if m["meal"].startswith("🧀 جبن قريش 150جم + 🥒 خيار 100جم + 🍅 طماطم 100جم"))
    assert m["cal"] < 300 and m["p"] < 25, (m["cal"], m["p"])



def test_generated_days_are_the_sum_of_their_food():
    """‏أيام عملاء العيّنة الكبار: اليوم بيتحسب من أكله، ورقمه = مجموع أكله،
    وقريب من الهدف. (قبل: ٠ يوم من ٢١٠ بيتحسب، ورقم ٧٣ يوم أبعد من أكله ٢٠٪.)"""
    import zlib
    import routes_plans as RP
    from plan_engine import generate_weekly_plan
    days = items = 0
    with A.app.test_request_context("/"):
        for pi, prof in enumerate(RP._DEMO_PROFILES):
            if prof[0] < 18:
                continue                      # ‏الأطفال ليهم حسابهم (child_meals.MACROS)
            tok = next("p%dx%d" % (pi, k) for k in range(1000)
                       if zlib.crc32(("p%dx%d" % (pi, k)).encode()) % len(RP._DEMO_PROFILES) == pi)
            data = RP._demo_data(tok)
            data["zigzag"] = RP.zigzag_from_data(data)
            with contextlib.redirect_stdout(io.StringIO()):
                plan = generate_weekly_plan(data, seed="canon-%d" % pi)
            for d in plan:
                days += 1
                c = d["calc"]
                if c["basis"] == "items":
                    items += 1
                    assert d["total_cal"] == c["computed_cal"], (pi, d["day"])
                    assert abs(c["target_gap_pct"]) <= 10, (pi, d["day"], c["target_gap_pct"])
    assert items >= days * 0.9, "%d من %d يوم بيتحسب من أكله" % (items, days)


def test_named_fish_and_mixed_grill_are_priced_from_the_table():
    """‏تقييم ١٥ ديسمبر: ٦ أيام من ٧٠ رقمها تقديري، وكلهم غدا السبت: "سمك
    هامور" و"سمك زبيدي مشوي" و"سمك سلمون" و"مشاوي مختلطة". الأسماء دي
    مش مطابقة لصف في الجدول، فالوجبة كلها بترجع للرقم المكتوب بالإيد."""
    for seg in ("🐟 سمك هامور 260جم", "🐟 سمك زبيدي مشوي 180جم", "🐟 سمك زبيدي 180جم",
                "🐟 سمك سلمون 300جم", "🥩 مشاوي مختلطة 300جم", "🥩 مشاوي مشكلة 300جم"):
        out = C.canon_meal(seg)
        assert C._meal_ok(out), (seg, out, MM.macros(out)["unresolved"])


def test_the_review_weeks_have_no_estimated_day():
    import routes_plans as RP
    from plan_engine import generate_weekly_plan
    for seed in ("w1", "w2"):
        with A.app.test_request_context("/"):
            d = RP._demo_data("x")
            d.update(age="34", gender="ذكر", height="170", weight="92", bmi="31.8",
                     tdee="2817", goal_cal="2217", goal_type="weight_loss",
                     protein_per_kg="1.6", activity="1.55", symptoms=[], zigzag_mode="off")
            d["zigzag"] = RP.zigzag_from_data(d)
            with contextlib.redirect_stdout(io.StringIO()):
                plan = generate_weekly_plan(d, seed=seed)
        est = [(day["day"], day.get("lunch")) for day in plan
               if (day.get("calc") or {}).get("basis") != "items"]
        assert not est, (seed, est)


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
