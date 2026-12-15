# -*- coding: utf-8 -*-
"""‏حصص البروتين عند الكبار: الخطة مابتعدّيش هدف البروتين بمراحل.

‏اللي حصل (٨ ديسمبر): صاحب المشروع طلب تقييم للموقع، وجرّبنا عميل ٣٤ سنة،
١٧٠ سم، ٩٢ كجم، تخسيس على ٢٢١٧ سعرة. هدف البروتين ١٢٤ جم، والأسبوع طلع
١٧٠-٢٦٩ جم. الغدا كان "صدر دجاج ٣٩٠جم + أرز ٢٦٠جم"، والسبب إن معامل
التكبير بيشد السعرات والبروتين مع بعض -- فيوم ٢٢٠٠ سعرة بيضاعف الفراخ
زي ما بيضاعف الرز. الشاشة كانت بتكتب تحذير أحمر، بس الورقة جاية غلط.

‏الكلى والأطفال كان عندهم الحل ده من قبل (protein_fix.trim_for_kidney):
البروتين الزيادة بيتشال من الفراخ والسمك والبيض، وسعراته بترجع رز أو عيش
أو زيت. الملف ده بيتأكد إن نفس الحل شغّال لأي عميل.

Run with:  python3 tests/test_adult_protein_portions.py
"""

import contextlib
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("SECRET_KEY", "test-key")
os.environ.setdefault("ADMIN_PASSWORD", "pw123456")
os.environ["NUTRAX_DB"] = "/tmp/nutrax_adult_protein_test.db"

with contextlib.redirect_stdout(io.StringIO()):
    import app as A  # noqa: E402

SEEDS = ("a1", "a2", "a3", "a4")


def _week(seed, **over):
    """‏نفس اللي الفورم بيبعته للعميل ده (اتمسك من المتصفح)."""
    import routes_plans as RP
    from plan_engine import generate_weekly_plan
    with A.app.test_request_context("/"):
        d = RP._demo_data("x")
        d.update(age="34", gender="ذكر", height="170", weight="92", bmi="31.8",
                 tdee="2817", goal_cal="2217", goal_type="weight_loss",
                 protein_per_kg="1.6", activity="1.55", symptoms=[],
                 zigzag_mode="off")
        d.update(over)
        d["zigzag"] = RP.zigzag_from_data(d)
        with contextlib.redirect_stdout(io.StringIO()):
            plan = generate_weekly_plan(d, seed=seed)
    return d, plan


def _computed(plan):
    """‏الأيام اللي كل أكلها متسعّر من جدول الأكل. الباقي رقمه تقدير مكتوب
    بالإيد ("سمك هامور" مش في الجدول)، والقص مايقدرش يحسب عليه -- وده
    ظاهر للدكتور في المعاينة كيوم تقديري."""
    days = [d for d in plan if (d.get("calc") or {}).get("basis") == "items"]
    assert len(days) >= 4, [(d["day"], (d.get("calc") or {}).get("basis")) for d in plan]
    return days


def test_a_weight_loss_week_stays_near_its_protein_target():
    """‏مش بالظبط على الهدف: الوجبة اللي رزها وصل سقفه وفيها زيت مالهاش مكان
    ترجّع فيه سعرات الفراخ، فبتفضل. قِسْناها على ١٢ أسبوع: قبل الإصلاح
    الوسيط ٢٠٠ جم والأعلى ٢٥٨، وبعده الوسيط ١٤٤ والأعلى ١٨٩ (الهدف ١٢٤)."""
    for seed in SEEDS:
        d, plan = _week(seed)
        target = d["protein_basis"]["grams"]
        assert 110 <= target <= 135, target
        days = _computed(plan)
        for day in days:
            got = day["calc"]["computed_p"]
            assert got <= target * 1.6, (seed, day["day"], got, target, day.get("lunch"))
        avg = sum(day["calc"]["computed_p"] for day in days) / float(len(days))
        assert avg <= target * 1.25, (seed, avg, target)


# ‏فراخ وسمك ولحمة وتونة بالجرام: دي اللي بتتقص لما البروتين يزيد
_MAIN = ("دجاج", "فراخ", "سمك", "بلطي", "بلطى", "لحم", "تونة", "كفتة")


def test_the_trim_is_shared_between_the_meals_not_taken_from_one():
    """‏أول نسخة من القص كانت بتاخد الزيادة كلها من أول وجبة: الغدا بقى
    "صدر دجاج ٦٠جم + أرز ٣٠٠جم" والعشا فضل "سمك ٢٩٠جم". المجموع صح والطبق
    غلط. القص لازم يتقسم على الوجبات بنسبة بروتين كل واحدة، ومايعدّيش
    ١٠٠ جم تحت. وقبل الإصلاح كانت كل حصص الفراخ والسمك فوق ٢٠٠ (لحد ٤٥٠)؛
    دلوقتي ٢٠٠ إلا لو الوجبة مالهاش مكان للسعرات، فبيفضل تحت ٣٠٠."""
    import portion_scale as ps
    for seed in SEEDS:
        _d, plan = _week(seed)
        for day in _computed(plan):
            for k in ("breakfast", "lunch", "dinner"):
                for it in ps.meal_items(day.get(k) or ""):
                    if it["unit"] == "جم" and any(w in it["name"] for w in _MAIN):
                        assert 100 <= it["qty"] <= 300, (seed, day["day"], k, it["text"])


def test_the_calories_stay_on_target_after_the_trim():
    for seed in SEEDS:
        _d, plan = _week(seed)
        for day in plan:
            want = day.get("target_cal") or day.get("goal_cal_day")
            assert abs(day["total_cal"] - want) <= 0.10 * want, (
                seed, day["day"], day["total_cal"], want)


# ‏تقييم ١٥ ديسمبر: ٥ عملا × أسبوعين، البروتين طلع ٢٢٪ فوق الهدف في
# المتوسط. دول ٤ منهم: تخسيس راجل وست، وزن تقيل على ١٫٢ جم/كجم، وتضخيم.
_CLIENTS = (
    {},
    dict(age="28", gender="أنثى", height="160", weight="75", bmi="29.3",
         tdee="2000", goal_cal="1500", protein_per_kg="1.2"),
    dict(age="45", height="178", weight="110", bmi="34.7",
         tdee="3000", goal_cal="2300", protein_per_kg="1.2"),
    dict(age="22", height="180", weight="70", bmi="21.6", tdee="2600",
         goal_cal="2900", goal_type="weight_gain", protein_per_kg="1.8"),
)


def test_protein_lands_near_target_across_clients_without_losing_calories():
    """‏قبل الإصلاح: الوسيط ١٫٢٥ من الهدف والمتوسط ١٫٢٤. بعده ١٫١٤ و١٫١٧
    (الهدف نفسه مسموح +١٠٪)، والسعرات ٥٠ يوم من ٥٠ جوه ±٥٪ (كانت ٤٨)."""
    ratios, near = [], []
    for over in _CLIENTS:
        for seed in ("a1", "a2"):
            d, plan = _week(seed, **over)
            target = d["protein_basis"]["grams"]
            for day in _computed(plan):
                ratios.append(day["calc"]["computed_p"] / float(target))
                want = day.get("target_cal") or day.get("goal_cal_day")
                near.append(abs(day["calc"]["computed_cal"] - want) <= 0.05 * want)
    ratios.sort()
    median = ratios[len(ratios) // 2]
    mean = sum(ratios) / len(ratios)
    assert median <= 1.18 and mean <= 1.20, (round(median, 3), round(mean, 3))
    assert sum(near) >= 0.95 * len(near), (sum(near), len(near))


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
