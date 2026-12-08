# -*- coding: utf-8 -*-
"""‏مراحل الكلى: ٣ اختيارات بدل "الفشل الكلوي المزمن".

‏صاحب المشروع (٧ ديسمبر) وافق على الجدول ده:

    مرحلة ١-٢           الملح والمصنّع بس (قايمة الضغط)   بروتين ٠٫٨ جم/كجم
    مرحلة ٣-٥ قبل الغسيل  قايمة الكلى زي ما هي             بروتين ٠٫٨ جم/كجم
    غسيل كلوي            قايمة الكلى زي ما هي             بروتين ١٫٠-١٫٢ جم/كجم

‏ليه: KDIGO 2024 (CKD guideline، الفصل ٣) بروتين ٠٫٨ جم/كجم لمرحلة ٣-٥ من
غير غسيل، ومن غير ما يعدّي ١٫٣. KDOQI 2020 (Nutrition in CKD) ١٫٠-١٫٢ على
الغسيل، والبوتاسيوم والفوسفور بيتظبطوا على التحاليل مش بمنع ثابت -- فمرحلة
١-٢ مابتمنعش الموز والمكسرات.

‏قبل كده: عميل كلى ٨٠ كجم خد هدف ١٢٨ جم بروتين (١٫٦ جم/كجم من الفورم)،
والأيام نفسها طلعت ١٣٨-٢٢٣ جم. الحالة ماكانتش بتلمس البروتين خالص.

Run with:  python3 tests/test_kidney_stages.py
"""

import contextlib
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("SECRET_KEY", "test-key")
os.environ.setdefault("ADMIN_PASSWORD", "pw123456")
os.environ["NUTRAX_DB"] = "/tmp/nutrax_kidney_stages_test.db"

with contextlib.redirect_stdout(io.StringIO()):
    import app as A  # noqa: E402
import meal_database as M  # noqa: E402
import protein_need as P  # noqa: E402

EARLY = "مرض الكلى المزمن - مرحلة 1-2"
LATE = "مرض الكلى المزمن - مرحلة 3-5 (قبل الغسيل)"
DIALYSIS = "غسيل كلوي"
LEGACY = "الفشل الكلوي المزمن"
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_each_stage_filters_on_its_own_list():
    assert M.unsafe_keys_for([EARLY]) == ["ضغط"]
    for name in (LATE, DIALYSIS, LEGACY):
        assert M.unsafe_keys_for([name]) == ["كلوي"], name


def test_early_stage_opens_potassium_and_phosphorus_foods_but_not_salt():
    meals = [{"meal": t, "cal": 100, "p": 2} for t in
             ("🍌 موز 1", "🍊 برتقال 1", "🌰 لوز 15جم", "🥜 طحينة 15جم", "🥬 سبانخ 100جم", "🥒 مخلل 30جم")]
    early = [m["meal"] for m in M.filter_by_conditions(meals, [EARLY])]
    late = [m["meal"] for m in M.filter_by_conditions(meals, [LATE])]
    assert early == [m["meal"] for m in meals[:5]], early
    assert late == ["🥒 مخلل 30جم"], late


def test_protein_rate_follows_the_stage():
    rate = lambda ppk, cond, age=50: P.rate_with_meds(ppk, [cond], age)[0]
    for cond in (EARLY, LATE, LEGACY):
        assert rate(1.6, cond) == 0.8, cond
        assert rate(0.6, cond) == 0.6, cond          # ‏نظام قليل البروتين تحت إشراف (KDOQI 0.55-0.6)
    assert rate(1.6, DIALYSIS) == 1.2
    assert rate(0.8, DIALYSIS) == 1.0
    assert rate(1.1, DIALYSIS) == 1.1
    # ‏الغسيل أولى لو الاتنين متعلّمين
    assert P.rate_with_meds(1.6, [LATE, DIALYSIS], 50)[0] == 1.2
    # ‏ومن غير كلى الرقم زي ما هو
    assert rate(1.6, "ضغط الدم المرتفع") == 1.6


def test_kidney_wins_over_the_weight_loss_injection_floor():
    assert P.rate_with_meds(1.0, [LATE, "ويجوفي / أوزمبيك (سيماجلوتايد)"], 50) == (0.8, False)


def test_a_child_keeps_the_growth_rate():
    """‏طفل كلى مابيتنزلش تحت احتياج النمو (KDOQI 2020 للأطفال)؛ ده قرار أخصائي أطفال."""
    assert P.rate_with_meds(1.0, [LATE], 9)[0] == 1.0


def _week(cond, weight=80):
    import routes_plans as RP
    from plan_engine import generate_weekly_plan
    with A.app.test_request_context("/"):
        d = RP._demo_data("x")
        d.update(age="58", gender="ذكر", height="172", weight=str(weight), symptoms=[cond],
                 goal_type="maintain", goal_cal="2000", tdee="2000", protein_per_kg="1.6")
        d["zigzag"] = RP.zigzag_from_data(d)
        with contextlib.redirect_stdout(io.StringIO()):
            return d, generate_weekly_plan(d, seed="kidney")


def test_a_pre_dialysis_week_is_built_on_0_8_and_never_passes_1_3():
    _d, plan = _week(LATE)
    for day in plan:
        assert day["target_p"] == 64, (day["day"], day["target_p"])
        c = day["calc"]
        got = c["computed_p"] if c["basis"] == "items" else day["total_p"]
        assert got <= 1.3 * 80, (day["day"], got)
        # ‏والسعرات بتفضل: البروتين اللي بيتشال بيرجع رز أو زيت (KDOQI 2020: ٢٥-٣٥
        # سعرة/كجم). قبل الزيت الأيام نزلت ٣٠٪ تحت هدفها.
        assert abs(day["total_cal"] - day["target_cal"]) <= 0.10 * day["target_cal"], (
            day["day"], day["total_cal"], day["target_cal"])


def test_a_dialysis_week_is_built_on_1_2():
    _d, plan = _week(DIALYSIS)
    assert all(day["target_p"] == 96 for day in plan), [day["target_p"] for day in plan]


def test_the_doctor_is_told_why_the_protein_is_what_it_is():
    """‏ملاحظات الأخصائي (data["sheet_notes"]) بتتعرض في المعاينة قبل التسليم، زي سطر الإبرة."""
    from plan_engine import sheet_html
    d, plan = _week(LATE)
    with A.app.test_request_context("/"):
        sheet_html(d, plan)
    notes = " ".join(n["full"] for n in d.get("sheet_notes") or [])
    assert "0.8 جم/كجم" in notes and "KDIGO" in notes, notes


def test_early_stage_sheet_does_not_warn_about_potassium():
    from plan_engine import sheet_html
    d, plan = _week(EARLY)
    with A.app.test_request_context("/"):
        html = sheet_html(d, plan)
    assert "البوتاسيوم العالي" not in html


def test_kidney_meals_compute_from_their_food_and_are_low_in_protein():
    """‏وجبات الكلى (٧ ديسمبر): أقل وجبات المطابخ كثافة كانت ~٠٫٠٥ جم/سعرة والهدف
    ٠٫٠٣٢، فالأسبوع فضل ٧٢-٩٨ جم وهدفه ٦٤."""
    import kidney_meals as K
    import meal_macros as MM
    for slot in ("breakfast", "lunch", "dinner"):
        meals = K.KIDNEY_MEALS[slot]
        assert len(meals) >= 8, (slot, len(meals))
        for m in meals:
            r = MM.macros(m["meal"])
            assert r["exact"], (m["meal"], r["unresolved"])
            assert (m["cal"], m["p"]) == (r["cal"], r["p"]), m
            assert m["p"] / float(m["cal"]) <= 0.04, (m["meal"], m["p"], m["cal"])
            assert not M._contains_unsafe(m["meal"], "كلوي"), m["meal"]


def test_a_pre_dialysis_week_comes_close_to_0_8():
    _d, plan = _week(LATE)
    days = [day["total_p"] for day in plan]
    assert sum(days) / 7.0 <= 64 * 1.15, days                 # ‏متوسط الأسبوع
    assert max(days) <= 1.1 * 80, days
    for day in plan:
        assert abs(day["total_cal"] - day["target_cal"]) <= 0.10 * day["target_cal"], (
            day["day"], day["total_cal"], day["target_cal"])


def test_only_kidney_clients_get_kidney_meals():
    import kidney_meals as K
    ours = {m["meal"] for s in K.KIDNEY_MEALS.values() for m in s}
    _d, plan = _week("ضغط الدم المرتفع")
    used = {day.get(k) for day in plan for k in ("breakfast", "lunch", "dinner")}
    assert not (ours & used), ours & used


def test_the_forms_offer_the_three_stages():
    for name in ("generate", "new_patient", "register", "request_plan", "admin_user_profile"):
        src = open(os.path.join(HERE, "templates", name + ".html"), encoding="utf-8").read()
        for cond in (EARLY, LATE, DIALYSIS):
            assert "'%s'" % cond in src, (name, cond)
        assert "'%s'" % LEGACY not in src, name
    import core
    for cond in (EARLY, LATE, DIALYSIS, LEGACY):
        assert cond in core.ENGLISH_CONDITIONS, cond


def test_white_rice_is_not_counted_as_egg():
    """‏"أبيض" جواها "بيض": عشا الكلى طلع ٦ بيض من ٨ وهو فيه بيضتين بس."""
    import plan_engine
    assert plan_engine._main_base("🍚 أرز أبيض مطبوخ 150جم + 🍗 صدر دجاج مشوي 30جم") == "دجاج"
    assert plan_engine._main_base("🍝 مكرونة 200جم + 🍞 خبز أبيض 60جم") != "بيض"
    assert plan_engine._bf_base("🍞 توست أبيض 60جم + 🧀 جبن قريش 30جم") != "بيض"
    assert plan_engine._main_base("🍞 توست أبيض 60جم + 🥚 بيضة كاملة 1") == "بيض"


def test_kidney_snacks_are_low_protein_and_only_for_kidney_clients():
    """‏أسناك الكلى (٨ ديسمبر): قبلها كانت من القايمة العامة (زبادي وبيض ولوز)
    والقص بس هو اللي كان بيخفّض بروتينها."""
    import kidney_meals as K
    import meal_macros as MM
    import plan_engine
    snacks = K.KIDNEY_SNACKS
    assert len(snacks) >= 10, len(snacks)
    for s in snacks:
        r = MM.macros(s)
        assert r["exact"], (s, r["unresolved"])
        assert r["p"] / float(r["cal"]) <= 0.04, (s, r["p"], r["cal"])
        assert not M._contains_unsafe(s, "كلوي"), s
    base = {"age": "40", "goal_type": "weight_loss", "culture": "مصري"}
    for cond in (EARLY, LATE, DIALYSIS):
        q = plan_engine.snack_queue(dict(base, symptoms=[cond]))
        assert q and all(x in snacks for x in q), (cond, q[:3])
    q = plan_engine.snack_queue(dict(base, symptoms=["ضغط الدم المرتفع"]))
    assert not set(q) & set(snacks), set(q) & set(snacks)
    q = plan_engine.snack_queue(dict(base, age="10", symptoms=[LATE]))
    assert not set(q) & set(snacks), "child keeps the child pool"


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
