# -*- coding: utf-8 -*-
"""‏الفاكهة والخضار مابيتكبّروش لكميات مش منطقية.

‏اللي حصل: بعد ما بروتين الكبار اتظبط (٨ ديسمبر، PR 84) فضلت الفاكهة
والخضار بتتكبّر بنفس معامل السعرات: "تفاح ٤٥٠جم" سناك، "بطيخ ٤٦٠جم"،
"كوسة ٤٠٠جم". صاحب المشروع قرّر (١٢ ديسمبر): "خلي الكميات منطقية للتخسيس
على الهرم الغذائي. الفاكهة حصة واحدة في الوجبة (حوالي ١٥٠ جم، والبطيخ لحد
٢٥٠ جم)، والخضار لحد ٢٥٠ جم في الوجبة."

‏السقف بيمنع التكبير بس: الوجبة اللي مكتوبة في القاعدة بأكتر من السقف
بتفضل زي ما اتكتبت، والسعرات اللي ماراحتش للفاكهة بتروح لباقي الأصناف.

Run with:  python3 tests/test_fruit_veg_portions.py
"""

import contextlib
import io
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("SECRET_KEY", "test-key")
os.environ.setdefault("ADMIN_PASSWORD", "pw123456")
os.environ["NUTRAX_DB"] = "/tmp/nutrax_fruit_veg_test.db"

with contextlib.redirect_stdout(io.StringIO()):
    import app as A  # noqa: E402
from portion_scale import scale_meal  # noqa: E402


def _grams(text, word):
    m = re.search(re.escape(word) + r"[^+]*?(\d+)جم", text)
    return int(m.group(1)) if m else None


def test_a_fruit_snack_stays_one_portion():
    out, _ = scale_meal("🍎 تفاح 150جم - 78 kcal", 3.0)
    assert _grams(out, "تفاح") == 150, out


def test_watermelon_goes_up_to_250():
    out, _ = scale_meal("🍉 بطيخ 200جم + 🧀 جبن قريش 100جم", 3.0)
    assert _grams(out, "بطيخ") == 250, out
    assert _grams(out, "جبن قريش") == 300, out


def test_vegetables_stop_at_250_and_the_rest_still_grows():
    out, _ = scale_meal("🐟 سمك بلطي مشوي 150جم + 🍠 بطاطا حلوة 150جم + 🥬 كوسة 150جم", 3.0)
    assert _grams(out, "كوسة") == 250, out
    assert _grams(out, "سمك") == 450 and _grams(out, "بطاطا") == 450, out


def test_the_vegetable_limit_is_for_the_whole_meal():
    """‏"في الوجبة" مش "للصنف": سلطة ١٠٠ جم (مابتتكبّرش) + كوسة."""
    out, _ = scale_meal("🥒 كوسة مسلوقة 150جم + 🥗 سلطة خضراء 100جم", 3.0)
    assert _grams(out, "كوسة") + _grams(out, "سلطة") <= 250, out


def test_a_meal_written_above_the_limit_is_left_as_written():
    out, _ = scale_meal("🥒 كوسة مسلوقة 300جم + 🍚 أرز أبيض مطبوخ 100جم", 1.5)
    assert _grams(out, "كوسة") == 300 and _grams(out, "أرز") == 150, out


def test_protein_is_not_read_as_figs():
    """‏"بروتين" جواها "تين" -- المطابقة لازم تبقى بالكلمة."""
    out, _ = scale_meal("🥛 زبادي بروتين 150جم", 2.0)
    assert _grams(out, "زبادي") == 300, out


def test_shrinking_is_untouched():
    out, _ = scale_meal("🍎 تفاح 300جم + 🥬 كوسة 400جم", 0.5)
    assert _grams(out, "تفاح") == 150 and _grams(out, "كوسة") == 200, out


_FRUIT = ("تفاح", "برتقال", "كمثرى", "فراولة", "كيوي", "مانجو", "عنب", "توت", "خوخ",
          "جوافة", "رمان", "أناناس", "يوسفي", "مشمش", "شمام", "كانتلوب")


def test_a_weight_loss_week_has_no_oversized_fruit_and_stays_on_target():
    """‏على ١٢ أسبوع × هدفين (١٦٨ يوم): الأيام اللي بعدت أكتر من ٥٪ عن هدفها
    كانت ١٠ وبقت ١٣، ومفيش يوم عدّى ١٠٪. فيه يوم واحد معروف برّه العيّنة دي
    (seed f3، الخميس): كل أصنافه وصلت حدها (بيض ٤، شوربة ٧٥٠مل، رز ٣٠٠)، فكان
    ناقص ١١٪ قبل السقف وبقى ناقص ٢٠٪ لما الكيوي وقف عند ١٥٠ بدل ٤٥٠."""
    import routes_plans as RP
    import portion_scale as ps
    from plan_engine import generate_weekly_plan
    for seed in ("s0", "s1", "s2", "s3"):
        with A.app.test_request_context("/"):
            d = RP._demo_data("x")
            d.update(age="34", gender="ذكر", height="170", weight="92", bmi="31.8",
                     tdee="2817", goal_cal="2217", goal_type="weight_loss",
                     protein_per_kg="1.6", activity="1.55", symptoms=[], zigzag_mode="off")
            d["zigzag"] = RP.zigzag_from_data(d)
            with contextlib.redirect_stdout(io.StringIO()):
                plan = generate_weekly_plan(d, seed=seed)
        for day in plan:
            for k in ("breakfast", "lunch", "dinner", "snack"):
                for it in ps.meal_items(day.get(k) or ""):
                    if it["unit"] != "جم":
                        continue
                    if any(re.search(r"(^|\s)" + w + r"(\s|$)", it["name"]) for w in _FRUIT):
                        assert it["qty"] <= 200, (seed, day["day"], k, it["text"])
                    if "بطيخ" in it["name"]:
                        assert it["qty"] <= 250, (seed, day["day"], k, it["text"])
            want = day.get("target_cal") or day.get("goal_cal_day")
            assert abs(day["total_cal"] - want) <= 0.10 * want, (seed, day["day"], day["total_cal"], want)


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print("PASS", name)
        except Exception as e:  # noqa: BLE001
            failed += 1
            print("FAIL", name, "--", repr(e)[:400])
    print("\n%d passed, %d failed" % (len(tests) - failed, failed))
    sys.exit(1 if failed else 0)
