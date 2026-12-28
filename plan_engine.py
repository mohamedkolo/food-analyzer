# -*- coding: utf-8 -*-
"""How a plan gets built: exclusions, the weekly plan, guidance, and the PDF.

This is the domain logic -- given a client's data it decides what they eat,
what they are told, and what the PDF says. No routes, no request handling, so
it can be exercised directly from a test without a browser or a session.

The safety filtering itself lives in meal_database.filter_by_conditions; this
module calls it and layers the client's own exclusions and diet pattern on
top.
"""

import os
import io as _io
import random
import re
from datetime import datetime
import datetime as dt

from flask import session

import meal_extra
from food_suggest import name_bare
from meal_database import DAIRY_BUTTER, hits_exclusion
from core import (
    ENGLISH_DAYS, WEIGHT_LOSS, _CULTURE_EN, _GENDER_EN, t,
    filter_by_conditions, get_diet_plan_info, get_meal_pool,
    get_nutrient_boost_notes, get_snacks_for_goal,
    translate_boost_note, translate_guidance, translate_meal,
)

def _has(symptoms, keywords):
    for s in symptoms:
        s_low = str(s).lower().strip()
        for k in keywords:
            if k.lower() in s_low: return True
    return False


# ═══════════════════════════════════════════════
# USER EXCLUSIONS PARSING
# ═══════════════════════════════════════════════

ALLERGY_KEYWORDS = {
    "اللاكتوز": ["حليب", "لبن", "زبادي", "جبن", "قشدة", "كريمة", "لبنة", "حلوم", "فيتا", "موزاريلا", "بارميزان", "ايس كريم", "بوظة", "كاكاو بحليب", DAIRY_BUTTER],
    "الجلوتين": ["قمح", "خبز", "مكرونة", "برغل", "كسكس", "سميد", "شعير", "فريكة", "بسكويت", "كرواسون", "توست", "فطير"],
    "المكسرات": ["لوز", "كاجو", "بندق", "فستق", "جوز", "مكسرات", "بقان"],
    "البيض": ["بيض", "اومليت", "عجة", "شكشوكة", "بيضة", "بيضتين"],
    # ‏"سالمون" و"روبيان": كده مكتوبين في ورقة IR Formula، و"سلمون"
    # و"جمبري" ماكانوش بيمسكوهم.
    "الأسماك": ["سمك", "سلمون", "سالمون", "تونة", "بلطي", "هامور", "ماكريل", "سردين"],
    "الفول السوداني": ["فول سوداني", "زبدة فول"],
    "الصويا": ["صويا", "توفو", "تمبيه", "ادامامي"],
    "المحار": ["جمبري", "روبيان", "محار", "كركند", "اسكالوب", "اخطبوط"],
    "السمسم": ["سمسم", "طحينة", "حلاوة طحينية"],
}

def parse_user_exclusions(notes_text, disliked_foods, allergies):
    """يحوّل الملحوظات والحساسية والأكلات اللي مش بيحبها إلى قايمة كلمات تتشال من الوجبات."""
    exclusions = set()

    if disliked_foods:
        for item in disliked_foods.replace("،", ",").replace(";", ",").split(","):
            item = item.strip()
            if len(item) > 1:
                exclusions.add(item)

    if allergies:
        for allergy in allergies:
            for key, kws in ALLERGY_KEYWORDS.items():
                if key in allergy:
                    exclusions.update(kws)
                    exclusions.add("حساسية " + key)     # ‏أساميها التانية (ALLERGY_NAMES)

    if notes_text:
        text = notes_text.strip()
        triggers = ["اشيل", "شيل", "بدون", "تجنب", "مش بحب", "مش باكل",
                    "ما بحب", "لا اكل", "حساسية من", "remove", "no ", "avoid",
                    "without", "allergic to"]
        for trigger in triggers:
            idx = 0
            while True:
                pos = text.find(trigger, idx)
                if pos == -1:
                    break
                rest = text[pos + len(trigger):pos + len(trigger) + 60]
                rest = rest.replace("،", ".").replace(",", ".").replace(" و ", ".").replace("\n", ".")
                first_chunk = rest.split(".")[0].strip()
                if first_chunk:
                    words = first_chunk.split()[:3]
                    for w in words:
                        w = w.strip(":،.,!؟")
                        if len(w) > 2:
                            exclusions.add(w)
                idx = pos + 1

    return list(exclusions)


def _slot_rescue(slot, symptoms, exclusions):
    """‏وجبات الخانة دي من كل المطابخ والأهداف، اللي تنفع الحالات والحساسية مع بعض.

    ‏ولو ولا واحدة، من الخانات التانية: طبق غدا على الفطار أهون من بيض لعميل
    حساسية بيض.
    """
    from meal_database import (
        BULKING, MAINTENANCE, MUSCLE_GAIN, SAFE_BY_SLOT, WEIGHT_LOSS,
        safe_for_all, unsafe_keys_for)
    keys = unsafe_keys_for(symptoms or [])
    for name in [slot] + [s for s in ("dinner", "lunch", "breakfast") if s != slot]:
        found = {}
        for pool in [SAFE_BY_SLOT] + [kitchen for goal in (WEIGHT_LOSS, MAINTENANCE, MUSCLE_GAIN, BULKING)
                                      for kitchen in goal.values()]:
            for meal in pool.get(name, []):
                text = _meal_text(meal)
                if not hits_exclusion(text, exclusions) and safe_for_all(text, keys):
                    found.setdefault(text, meal)
        if found:
            return list(found.values())
    return []


def filter_meals_by_exclusions(meals, exclusions, slot=None, symptoms=None):
    """شيل أي وجبة فيها كلمة من الـ exclusions.

    ‏لو شلنا كل الوجبات والخانة معروفة، البديل من _slot_rescue. كان بيرجّع القايمة
    الأصلية باللي فيها: طفل حساسية بيض وكلى خد بيض مسلوق سبع أيام (٢٨ ديسمبر).
    """
    if not exclusions:
        return meals
    result = []
    for meal in meals:
        meal_text = _meal_text(meal)
        if not hits_exclusion(meal_text, exclusions):
            result.append(meal)
    return result or (_slot_rescue(slot, symptoms, exclusions) if slot else []) or meals


LOW_CARB_WORDS = ["ارز", "أرز", " رز", "خبز", "عيش", "رغيف", "مكرونة", "معكرونة",
                  "كسكس", "برغل", "بطاطا", "بطاطس", "شوفان", "تورتيلا", "توست",
                  "بان كيك", "بانكيك", "جرانولا", "بليلة", "نودلز", "بسكويت",
                  "كورن", "فطير", "معجنات", "نشا", "مسمن", "بغرير", "حرشة", "سفنج", "كيك"]
KETO_EXTRA_WORDS = ["فول", "حمص", "عدس", "فاصوليا", "لوبيا", "بقول",
                    "موز", "تفاح", "تمر", "عسل", "مانجو", "عنب", "برتقال", "مربى", "دبس"]

def _meal_text(m):
    """‏نص الوجبة للفلترة: الصنف المكتوب بالإيموجي بس بيتقري باسمه."""
    return name_bare(m.get("meal", "") if isinstance(m, dict) else str(m))

def filter_carbs(meals, keto=False):
    """بيشيل الوجبات اللي فيها نشويات. لو شال كله بيرجّع الأصل عشان مايفضّاش."""
    words = LOW_CARB_WORDS + (KETO_EXTRA_WORDS if keto else [])
    res = [m for m in meals if not any(w in _meal_text(m) for w in words)]
    return res if len(res) >= 3 else meals

# ‏نشا مش مكتوب باسمه العربي: أسامي إنجليزي، وأطباق الرز أو العيش جواها.
_HIDDEN_STARCH = re.compile(r"pasta|potato|(?<!cauliflower )rice|bread|toast|oat|(?<!zucchini )noodle|لسان عصفور|شعري[ةه]|ساندو|سندو|كينوا|مقلوبة|محشي|رفيسة|كبة|(?<!ك)فتة|كشري", re.I)


def has_starch(text):
    return any(w in text for w in LOW_CARB_WORDS) or bool(_HIDDEN_STARCH.search(text))


def low_carb_meals(slot, meals, symptoms, exclusions, age=None):
    """‏وجبات الخانة لعميل اللو كارب: من غير نشا.

    ‏غدا المطبخ المصري فيه وجبتين بس كده، وfilter_carbs بيرجّع القايمة كلها لو
    أقل من ٣، فالعميل كان بياخد ٣٠٠ جم رز. الناقص بيتكمّل من باقي المطابخ
    والأهداف. الطفل ومريض الكلى لأ: بروتينهم محدود وسعراتهم من النشا.
    """
    import protein_need
    if protein_need.is_child(age) or protein_need.kidney_rate(1.0, symptoms, age) is not None:
        return filter_carbs(meals, False)
    fits = [m for m in meals if not has_starch(_meal_text(m))]
    if len(fits) < 7:
        known = {_meal_text(m) for m in fits}
        fits += [m for m in _slot_rescue(slot, symptoms, exclusions)
                 if not has_starch(_meal_text(m)) and _meal_text(m) not in known]
    if len(fits) < 3 and slot == "breakfast":
        # ‏بيض + لاكتوز: فطار الكيتو اللي من غيرهم من غير نشا كمان
        from meal_database import safe_for_all, unsafe_keys_for
        fits += [m for m in meal_extra.KETO_BREAKFAST_NO_EGG_DAIRY
                 if not hits_exclusion(_meal_text(m), exclusions)
                 and safe_for_all(_meal_text(m), unsafe_keys_for(symptoms or []))]
    return fits if len(fits) >= 3 else meals


def _with_extra(keto, extra, symptoms, exclusions, least):
    """‏قايمة الكيتو، ومعاها extra لو اللي ينفع الحساسية منها أقل من least.

    ‏باقي عملاء الكيتو قايمتهم زي ما هي. واللاكتوز بيتقرا من الحالات كمان: ليه
    مربع هناك، واللي معلّم عليه كان بياخد بطاطس وتفاح بدل الكيتو.
    """
    from meal_database import _contains_unsafe, unsafe_keys_for
    lactose = "لاكتوز" in unsafe_keys_for(symptoms or [])

    def fits(meal):
        text = _meal_text(meal)
        return not (hits_exclusion(text, exclusions)
                    or lactose and _contains_unsafe(text, "لاكتوز"))
    keto = list(keto)
    return keto + extra if sum(map(fits, keto)) < least else keto


def keto_meals(slot, ordinary, symptoms, exclusions):
    """‏وجبات خانة لعميل كيتو: من وجبات الكيتو اللي تنفع حالاته وحساسياته.

    ‏ولو ولا واحدة نفعت (لاكتوز + بيض: كل فطار كيتو فيه بيض) بياخد من ordinary
    -- وجبات الخانة العادية -- اللي ينفعه، والأقل نشويات الأول. كانت بترجع قايمة
    الكيتو كلها من غير فلترة. صاحب المشروع (٢٥ ديسمبر): "اديله وجبات عادية آمنة".
    """
    from meal_database import SAFE_BY_SLOT
    from meal_extra import (
        KETO_BREAKFAST_NO_EGG_DAIRY, KETO_DINNER_NO_FISH_DAIRY,
        KETO_LUNCH_NO_FISH_DAIRY, KETO_MEALS)

    def allowed(meals):
        return [m for m in filter_by_conditions(list(meals), symptoms, slot)
                if not hits_exclusion(_meal_text(m), exclusions)]
    # ‏أقل من ٣ وجبات تنفع الحساسية = نفس الوجبة طول الأسبوع. اللي بيوصل هنا في
    # الفطار عميل البيض أو اللاكتوز، وفي العشا عميل اللاكتوز (أو رافضهم)؛ باقي
    # الحساسيات لوحدها بتسيب ٥ أو أكتر. الغدا حدّه ٥: اللاكتوز لوحدها
    # بتسيب ٢ (الباقي فيه زبدة)، وأي حساسية تانية لوحدها بتسيب ٦ أو أكتر.
    extra, least = {"breakfast": (KETO_BREAKFAST_NO_EGG_DAIRY, 3),
                    "lunch": (KETO_LUNCH_NO_FISH_DAIRY, 5),
                    "dinner": (KETO_DINNER_NO_FISH_DAIRY, 3)}[slot]
    keto = _with_extra(KETO_MEALS[slot], extra, symptoms, exclusions, least)
    return (allowed(keto) or filter_carbs(allowed(ordinary), True)
            or allowed(SAFE_BY_SLOT[slot]) or keto)


def _rank_by_condition(meals, cond_keys):
    """يرتّب الوجبات: المفيد للحالة الأول، المحايد، والمتجنّب آخراً."""
    if not cond_keys:
        return meals
    try:
        from meal_extra import tag_meal
    except Exception:
        return meals
    good, neutral, bad = [], [], []
    for m in meals:
        tags = tag_meal(_meal_text(m))
        statuses = [tags.get(c) for c in cond_keys if c in tags]
        if "bad" in statuses:
            bad.append(m)
        elif "good" in statuses:
            good.append(m)
        else:
            neutral.append(m)
    return good + neutral + bad

# ‏الكميات والإيموجي والسعرات اللي جنب السناك -- كلهم بيتشالوا عشان
# المقارنة تبقى على **الطبق** نفسه.
_QTY_RX = re.compile(
    r"\d+[\d\./]*\s*(?:جم|جرام|مل|كوب|كوباية|ملعقة|ملاعق|قطع|قطعة|حبة|"
    r"حبات|ثمرة|ثمرات|شريحة|شرائح|نمرة|كيس|علبة|kcal|سعرة|g|ml)?")


def _dish_key(text):
    """‏اسم الطبق من غير أي كمية.

    ‏ليه ده لازم: الخطة المحفوظة فيها الجرامات **بعد التكبير** ("صدر
    دجاج مشوي ٢٧٠جم")، والطابور فيه الأصل ("صدر دجاج مشوي ١٥٠جم").
    فالمقارنة على النص الكامل ماكانتش بتلاقي حاجة أبداً -- قِسْتها:
    **صفر** من ٢٨ وجبة من الأسبوع الفات اتطابقت مع الطابور. يعني
    خاصية "ماتكررش" كانت شغالة على ورق بس، والتكرار اللي العميل
    بيشوفه (٣٣٪ من الأطباق) كان صدفة من الخلط.
    """
    if not text:
        return ""
    out = _EMOJI_RX.sub(" ", str(text))
    out = _QTY_RX.sub(" ", out)
    out = re.sub(r"[()\-–—.,،+]", " ", out)
    try:
        from meal_database import normalize_ar
        out = normalize_ar(out)
    except Exception:
        pass
    return re.sub(r"\s+", " ", out).strip()


def _defer_repeats(meals, avoid):
    """يحط الوجبات اللي العميل أكلها المرة اللي فاتت في آخر اللستة.

    الترتيب هو اللي بيحدد إيه اللي هيتاخد (الاختيار بـ i % len)، فتأخيرها
    معناه إنها مش هتتشاف غير لو الجديد خلص.

    ‏والمقارنة على الطبق مش على النص: التفاصيل في _dish_key.
    """
    if not avoid:
        return meals
    seen = {_dish_key(a) for a in avoid}
    seen.discard("")
    if not seen:
        return meals
    fresh, repeats = [], []
    for m in meals:
        (repeats if _dish_key(_meal_text(m)) in seen else fresh).append(m)
    return fresh + repeats


# ‏العجز اللي عنده ورقة الطفل تبطّل تقول "تثبيت" وتبدأ تقول "عجز".
#
# ‏١٥٠ سعرة مش رقم تجميلي: تحت كده الفرق بين الهدف والحرق جوّه خطأ تقدير
# الـTDEE نفسه (معادلة Mifflin دقّتها ±١٠٪ تقريباً)، فتسميته "عجز" على
# ورقة بتروح لأهل طفل بيبقى ادّعاء بدقة مش موجودة. وفوقه الفرق مقصود.
CHILD_DEFICIT_FLAG = 150

# ‏نصيب العشا في نظام "تلات وجبات (عشاء خفيف)" من العشا العادي.
#
# ‏النظام ده اتعمل لحالة بتتكرر في العيادة: اللي بياكل **وجبة واحدة في
# اليوم**. النقلة لتلات وجبات كاملة مش بتحصل، فالعشا بيتكتب ومايتاكلش،
# والورقة بتبقى مالهاش علاقة باليوم الحقيقي. فنصّه مكتوب من الأول --
# سُلّم مش هدف نهائي، والباقي بيروح للفطار والغدا.
DINNER_HALF = 0.55


def _apply_clinical_safety_caps(data):
    """يظبط هدف السعرات تلقائياً لحالات حساسة (حصوات المرارة، اضطرابات الأكل)، ويضيف ملاحظات تغذوية
    للحالات اللي محتاجة تأكيد على عناصر معيّنة (هشاشة العظام، نقص الحديد...)، قبل توليد الخطة."""
    symptoms = data.get("symptoms", []) or []
    flags = get_nutrient_boost_notes(symptoms)

    # سن النمو مش حالة مرضية تتعلّم، فبتتطلق من العمر نفسه. الحد الأدنى 4 لأن
    # دي بداية الفئة في التوصيات؛ أقل من كده تغذية أطفال وليها قواعد تانية.
    try:
        _age = int(float(data.get("age") or 0))
    except (TypeError, ValueError):
        _age = 0
    if 4 <= _age <= 18:
        flags += get_nutrient_boost_notes(["عمر 4-18"])

    # ‏أنظمة مش للأطفال. طلعت من قياس خطة نورة (١٠ سنين): نظام ١٨/٦
    # بيديها ١٨٣ جم بروتين -- ٣٣٪ من الطاقة، فوق النطاق المنشور --
    # وده مش عيب في الحصص، ده عيب في إن النظام نفسه وجبتين بس،
    # والاتنين من أطباق الغدا. وقبل ما نظبط حصص، الأصل إن الصيام
    # المتقطع والكيتو مش أدوات تخسيس لطفل في سن النمو: الصيام
    # بيضغط على وجبات يوم بيحتاج فيه نمو، والكيتو علاج طبي (صرع)
    # بإشراف، مش نظام رجيم.
    _child_plan = {
        "intermittent_16_8": "صيام متقطع",
        "intermittent_18_6": "صيام متقطع",
        "keto": "كيتو",
        "chemical": "الدايت الكيميائي",
    }.get(data.get("diet_plan_type") or "")
    if 0 < _age < 18 and _child_plan:
        flags.append("⚠️ سن %d سنة: %s مش نظام موصى بيه في سن النمو. "
                     "الأنسب نظام متوازن بوجبات موزّعة، والقرار قرارك."
                     % (_age, _child_plan))

    # ‏إبرة تخسيس لطفل. إرشادات منظمة الصحة العالمية (٢٠٢٦): تحت ١٠
    # سنين لا أدوية ولا جراحة -- نمط حياة منظّم بس. وللمراهقين تتفكّر
    # لو نمط الحياة فشل والمراهق مستعد نفسياً وبدنياً.
    #
    # ‏وأرضية البروتين (١.٥ جم/كجم) مابتتطبقش تحت ١٤ سنة: الدليل كله
    # على البالغين، والتفاصيل في protein_need.
    try:
        import protein_need as _pn_age
        _on_inj = _pn_age.on_glp1(symptoms)
    except Exception:
        _on_inj = False
    if _on_inj and 0 < _age < 18:
        if _age < 10:
            flags.append("⚠️ سن %d سنة: منظمة الصحة العالمية مابتوصيش "
                         "بإبر التخسيس تحت ١٠ سنين -- نمط حياة منظّم بس. "
                         "راجع الوصفة قبل التسليم." % _age)
        else:
            flags.append("⚠️ سن %d سنة: إبر التخسيس للمراهقين تتفكّر فيها "
                         "بعد فشل نمط الحياة وبقرار مشترك مع الأهل — مش "
                         "خط أول. (منظمة الصحة العالمية ٢٠٢٦)" % _age)

    try:
        tdee_val = float(data.get("tdee", 0) or 0)
        goal_cal_val = float(data.get("goal_cal", 0) or 0)
    except (TypeError, ValueError):
        tdee_val = goal_cal_val = 0

    if tdee_val and goal_cal_val:
        if "حصوات المرارة" in symptoms:
            max_safe_deficit = 750  # أقصى عجز سعرات آمن يومياً (فقدان 0.5-1 كجم أسبوعياً)
            min_safe_cal = tdee_val - max_safe_deficit
            if goal_cal_val < min_safe_cal:
                data["goal_cal"] = str(int(min_safe_cal))
                goal_cal_val = min_safe_cal
                flags.append(f"⚠️ حصوات المرارة: السعرات المستهدفة اتظبطت تلقائياً لـ {int(min_safe_cal)} kcal "
                            f"(أقصى عجز {max_safe_deficit} kcal/يوم) لأن فقدان الوزن السريع بيزود خطر تكوّن الحصوات.")

        if "اضطراب في الأكل" in symptoms:
            if goal_cal_val < tdee_val:
                data["goal_cal"] = str(int(tdee_val))
            flags.append("⚠️ اضطراب أكل مسجل: الخطة اتظبطت على سعرات المحافظة (من غير عجز) بدل التخسيس — "
                         "الحالة دي لازم متابعة طبيب نفسي/طبيب مصاحبة للتغذية.")

        # ‏عجز على طفل. الكود بيحدّ العجز لحصوات المرارة (٧٥٠) وبيلغيه
        # لاضطراب الأكل، وطفل في سن النمو ماكانش له أي سطر -- بيعدّي
        # بملاحظة معلومات بس ("السعرات لازم تكفي النمو")، وهي جملة عامة
        # مافيهاش رقم. فعجز ٦٠٠ سعرة على ابن ١٠ سنين كان بيعدّي ساكت.
        #
        # ‏والرقم مابيتغيّرش من ورانا: الدكتور عارف إنه بيكتب عجز، وممكن
        # يكون مقصود لحالة سمنة شديدة بمتابعة. اللي بيتعمل إننا نحط
        # الرقم قدامه بدل ما يبقى مضمر في خانة.
        if 4 <= _age < 18 and (tdee_val - goal_cal_val) >= CHILD_DEFICIT_FLAG:
            flags.append(
                "⚠️ سن %d سنة: الهدف %d سعرة والحرق %d — عجز %d سعرة/يوم. "
                "المتّبع مع سمنة الأطفال تثبيت الوزن والطول يزيد، "
                "والعجز الفعلي بإشراف ومعاه قياس طول كل أسبوعين. "
                "الرقم زي ما هو، بس خلي باله." % (
                    _age, int(goal_cal_val), int(tdee_val),
                    int(tdee_val - goal_cal_val)))

    if flags:
        # ‏generate_weekly_plan بتنادي الدالة دي مع كل إعادة بنا للأسبوع
        # (لحد ١٨ مرة)، على نفس data. من غير الفلترة دي الملاحظات كانت
        # بتتلزق كل مرة، والمعاينة طلعت نفس التلات ملاحظات عشرات المرات.
        existing = [p.strip() for p in (data.get("notes", "") or "").split("|") if p.strip()]
        parts = []
        for p in [f.strip() for f in flags] + existing:
            if p and p not in parts:
                parts.append(p)
        data["notes"] = " | ".join(parts)


# ‏المكوّن الأساسي في وجبة الفطار. الترتيب مهم: "عجة بالسبانخ" بيض، مش سبانخ.
_BF_BASE = (
    ("بيض", ("بيض", "عجة", "أومليت", "اومليت", "شكشوكة", "Frittata", "فريتاتا")),
    ("زبادي", ("زبادي",)),
    ("جبن", ("جبن", "قريش", "لبنة", "حلوم", "فيتا")),
    ("شوفان", ("شوفان", "كورن فليكس", "جرانولا", "كينوا")),
    ("فول", ("فول مدمس", "طعمية", "فلافل", "حمص")),
    ("خبز", ("توست", "خبز", "رقاق", "مناقيش", "بان كيك", "بانكيك")),
    ("بطاطا", ("بطاطا", "بطاطس")),
    ("فاكهة", ("تفاح", "موز", "كمثرى", "فراولة", "بطيخ", "تمر", "بلح")),
)


# ‏"أبيض" جواها "بيض": عشا الكلى (رز أبيض وتوست أبيض) اتحسب ٦ بيض من ٨
# وهو فيه بيضتين بس، فالتوزيع كرّر "البيض" ٥ أيام.
_NOT_EGG = re.compile(r"[أا]بيض")


def _bf_base(text):
    """‏المكوّن الأساسي: بيتقرا من أول عنصر في الوجبة، مش من أي كلمة فيها.

    الوجبات مكتوبة والنجم بدري: "فول مدمس + بيضة مسلوقة + خبز" فولها هو
    الأساس، و"بيض مسلوق + خبز اسمر + جرجير" بيضها. لو بصينا على أي كلمة،
    الاتنين يطلعوا "بيض" -- والتوزيع يفضل يحسبهم نفس الحاجة ويكرّر الفطار.
    """
    text = _NOT_EGG.sub("", str(text))
    head = text.split(" + ")[0]
    for name, tokens in _BF_BASE:
        if any(t in head for t in tokens):
            return name
    for name, tokens in _BF_BASE:
        if any(t in text for t in tokens):
            return name
    return "غير ذلك"


# ‏الأساس في الغدا والعشا = مصدر البروتين. سبع أيام دجاج مش خطة.
_MAIN_BASE = (
    ("دجاج", ("دجاج", "فراخ", "شيش طاووق", "شاورما دجاج")),
    ("ديك رومي", ("ديك رومي", "تركي")),
    ("سمك", ("سمك", "سلمون", "تونة", "سردين", "هامور", "بلطي", "فيليه")),
    ("جمبري", ("جمبري", "روبيان", "مأكولات بحرية")),
    ("لحم", ("لحم", "كفتة لحم", "بفتيك", "ستيك")),
    ("بيض", ("بيض", "عجة", "أومليت", "شكشوكة")),
    ("بقوليات", ("عدس", "فول", "حمص", "فاصوليا", "لوبيا", "كشري")),
    ("جبن", ("جبن", "قريش", "لبنة", "حلوم")),
)


def _main_base(text):
    text = _NOT_EGG.sub("", str(text))
    head = text.split(" + ")[0]
    for name, tokens in _MAIN_BASE:
        if any(t in head for t in tokens):
            return name
    for name, tokens in _MAIN_BASE:
        if any(t in text for t in tokens):
            return name
    return "غير ذلك"


def _spread_by_base(meals, take=7, cap=3, base=None):
    """‏يوزّع أول `take` وجبة بحيث مايتكرّرش نفس المكوّن أكتر من `cap`.

    قايمة الفطار فيها بيض كتير، وده مقصود: الفطار اللي يعدّي الجلوتين
    واللاكتوز والبقوليات مع بعض، البيض تقريباً مصدر البروتين الوحيد اللي
    فاضل. بس العميل اللي مالوش قيود مايستحقّش خمس أيام بيض من سبعة -- ده
    اللي كان بيحصل، لأن الاختيار بياخد أول ٧ من قايمة مرتّبة بالبروتين.

    ترتيب مش حذف: لو القيود سابت بيض بس، الوجبات بترجع زي ما هي بدل
    ما الأسبوع يطلع ناقص.
    """
    if len(meals) <= take:
        return meals
    base_of = base or _bf_base
    picked, rest, counts = [], [], {}
    for meal in meals:
        name = base_of(_meal_text(meal))
        if len(picked) < take and counts.get(name, 0) < cap:
            picked.append(meal)
            counts[name] = counts.get(name, 0) + 1
        else:
            rest.append(meal)
    # ‏لو القيود مسمحتش نكمّل السبعة، نكمّل من الباقي بترتيبه
    while len(picked) < take and rest:
        picked.append(rest.pop(0))
    return picked + rest


def snack_queue(data, pool=None):
    """‏طابور الأسناك لعميل: نفس اللي المولّد بيوزّع منه، ونفس اللي زراير
    التبديل في صفحة المعاينة بتختار منه.

    ‏الفطار والغدا والعشا كانوا بيعدّوا على filter_by_conditions والأسناك
    لأ -- على المرفوضات بس. فعميل عنده فشل كلوي خد كيوي وبرتقال، وعميل
    عنده حساسية لاكتوز خد جبن قريش، في كل خطة اتجرّبت. الصفحة كانت بتعلّم
    عليهم بالأحمر بعد ما يتولّدوا. والفلترة هنا بقت في مكان واحد عشان
    زرار التبديل مايبقاش باب تاني من غيرها.

    ‏pool بيتبعت من المولّد (قاعدة الأطفال لو العميل طفل)؛ من غيره بيتجاب
    بنفس الطريقة.
    """
    symptoms = data.get("symptoms") or []
    if isinstance(symptoms, str):
        symptoms = [symptoms]
    goal = data.get("goal_type", "weight_loss")
    if goal == "cutting":
        goal = "weight_loss"
    diet_type = data.get("diet_plan_type", "standard")
    allergies = data.get("allergies")
    user_exclusions = parse_user_exclusions(
        data.get("notes", ""), data.get("disliked_foods", ""),
        allergies if isinstance(allergies, list) else [])
    if pool is None:
        try:
            import child_meals
            pool = child_meals.pool_for(data.get("age"), data.get("culture", "مصري"))
        except Exception:
            pool = None
        pool = pool or get_meal_pool(goal, data.get("culture", "مصري"))

    snacks = get_snacks_for_goal(goal)
    pool_snacks = pool.get("snack", [])
    # ‏كان [:10]. القص ده كان بيلغي أي زيادة في المحتوى: جداول الأطفال
    # فيها ٢٤ سناك و١٠ بس كانوا بيوصلوا للأسبوع، والأسبوع فيه ١٤ خانة
    # سناك (سناكين × سبع أيام) -- فالتكرار كان حتمي مهما زوّدنا أصناف.
    if pool_snacks: snacks = list(pool_snacks)
    while len(snacks) < 7: snacks.append("فاكهة + مكسرات (120 kcal)")

    snacks = [s for s in snacks if not hits_exclusion(_meal_text(s), user_exclusions)] or snacks

    ordinary = snacks
    if diet_type == "keto":
        try:
            from meal_extra import KETO_SNACKS, KETO_SNACKS_NO_NUTS_DAIRY
            # ‏السناك بيملا لحد ١٤ خانة، فالحد هنا ٤: المكسرات لوحدها أو اللاكتوز
            # لوحدها بتسيب ٣.
            snacks = _with_extra(KETO_SNACKS, KETO_SNACKS_NO_NUTS_DAIRY,
                                 symptoms, user_exclusions, least=4)
        except Exception:
            pass
    elif diet_type == "low_carb":
        _fs = [s for s in snacks if not has_starch(_meal_text(s))]
        # ‏سناكات زيادة العضل كلها تقريبًا فيها خبز وشوفان
        if len(_fs) < 4:
            from meal_extra import KETO_SNACKS, KETO_SNACKS_NO_NUTS_DAIRY
            _fs = _fs + KETO_SNACKS + KETO_SNACKS_NO_NUTS_DAIRY
        snacks = _fs

    # ‏آخر خطوة عشان تمسك كمان أسناك الكيتو اللي بتستبدل الطابور كله.
    # ومن غير "or snacks": طابور فضي بعد الفلترة بيتملى من بدايل خانة
    # السناك الآمنة جوه filter_by_conditions، مش من الأسناك اللي اتشالت.
    snacks = filter_by_conditions(snacks, symptoms, "snack")
    # ‏والحساسية تاني هنا: أسناك الكيتو وبدايل الحالات بييجوا بعد الفلتر اللي
    # فوق، فعميل حساسية المكسرات كان بياخد "جبن + مكسرات". ولو ولا سناك كيتو
    # ينفعه، بياخد من العادي الآمن ليه: الحساسية أهم من الكيتو.
    def _allowed(queue):
        return [s for s in queue if not hits_exclusion(_meal_text(s), user_exclusions)]
    snacks = (_allowed(snacks)
              or _allowed(filter_by_conditions(filter_carbs(ordinary, True), symptoms, "snack"))
              or snacks)
    # ‏الكلى: أسناكنا لو الحالات التانية سابت منها ٧ (زي وجبات الكلى).
    import protein_need
    if diet_type != "keto" and protein_need.kidney_rate(
            1.0, symptoms, data.get("age")) is not None:
        import kidney_meals
        ours = [s for s in kidney_meals.KIDNEY_SNACKS
                if not hits_exclusion(s, user_exclusions)]
        mine = [s for s in filter_by_conditions(ours, symptoms, "snack") if s in ours]
        if len(mine) >= 7:
            snacks = mine
    # ‏بدايل الحالات (SAFE_BY_SLOT) قواميس، والخانة بتشيل نص: طفل كيتو + كرون
    # خطته كانت بتقع بـTypeError.
    return [s["meal"] if isinstance(s, dict) else s for s in snacks]


def _generate_week(data, seed=None, _shifts=None):
    """‏خطة سبع أيام. seed اختياري: لو اتبعت، نفس البذرة = نفس الخطة.

    الافتراضي عشوائي من الساعة، عشان الدكتور لما يضغط "ولّد تاني" ياخد
    خطة جديدة فعلاً. اللي محتاج العكس -- رابط عيّنة لازم يفتح على نفس
    الورقة كل مرة -- بيبعت بذرة ثابتة.
    """
    _apply_clinical_safety_caps(data)

    # تدوير السعرات — لازم يتحسب بعد الـ safety caps لأنها ممكن تكون غيّرت goal_cal
    try:
        from zigzag import zigzag_from_data
        data["zigzag"] = zigzag_from_data(data)
    except Exception as _e:
        print(f"zigzag error: {_e}")
        data["zigzag"] = None
    zz_days = (data.get("zigzag") or {}).get("days") or []

    symptoms = data.get("symptoms", [])
    goal = data.get("goal_type", "weight_loss")
    is_cutting = (goal == "cutting")
    if is_cutting: goal = "weight_loss"  # وجبات العجز + هنفضّل البروتين تحت
    culture = data.get("culture", "مصري")
    diet_type = data.get("diet_plan_type", "standard")

    try:
        user_id = data.get("user_id") or session.get("uid", 0) or 0
    except: user_id = 0
    if seed is None:
        seed_val = ((user_id or 1) * 1000007
                    + int(datetime.now().timestamp() * 1000)) % (2**32)
    else:
        # ‏zlib.crc32 مش hash(): hash للنصوص بيتملّح لكل عملية بايثون
        # (PYTHONHASHSEED)، وgunicorn بيشغّل أكتر من worker -- فنفس
        # الرابط كان هيدّي ورقة مختلفة حسب الـworker اللي ردّ عليه.
        import zlib
        seed_val = zlib.crc32(str(seed).encode("utf-8"))
    random.seed(seed_val)

    notes = data.get("notes", "")
    disliked = data.get("disliked_foods", "")
    allergies = data.get("allergies", []) if isinstance(data.get("allergies"), list) else []
    user_exclusions = parse_user_exclusions(notes, disliked, allergies)

    # ‏برامج التغذية الـ11 (diet_programs): كل برنامج جدول سبعة أيام
    # بأكله هو، على شكل ورقة العيادة اللي الدكتور بعتها. الأكل نفسه هو
    # البرنامج، مش خانات بتتملّي من مجموعة وجبات الهدف -- فبيرجع في
    # وحدته زي الكيميائي والتكميم.
    #
    # ‏الفرق عنهم إنه **بياخد هدف السعرات**: الجدول بيحدّد الأكل
    # والترتيب، وdiet_programs بيظبّط الحصص على (الهدف ÷ مجموع اليوم).
    # فورقة واحدة بتخدم اللي هدفه 1400 واللي هدفه 2600.
    try:
        from diet_programs import PROGRAMS as _PROGRAMS
    except Exception:
        _PROGRAMS = {}

    # ── طفل + برنامج = البرنامج بيتشال ──────────────────────────────
    #
    # ‏الـ11 برنامج كلهم **جداول بالغين بتتكبّر بالسعرات**: البرنامج
    # بيحدّد الأكل، وdiet_programs بيضرب الحصص في (الهدف ÷ مجموع
    # اليوم). مافيش في السلسلة دي أي حاجة بتعرف إن اللي قدامها طفل.
    #
    # ‏والنتيجة اتقاست على ورقتين حقيقيتين لطفل ١٠ سنين (توصيته ٥٢ جم
    # بروتين، وسقف سنه ١٣٥):
    #
    #   كارب منخفض   ١٣٥-١٦٩ جم/يوم   فوق السقف كل يوم
    #   أطفال (نمو)  ١٢٠-١٣٤ جم/يوم   قاعد على السقف كل يوم
    #   العادي       ٥٣-١٠٠ جم/يوم    في النطاق
    #
    # ‏وبرنامج "الأطفال" نفسه مش استثناء: هو برنامج **نمو** أرضيته
    # ١٥٠٠ سعرة، فلما الهدف تخسيس بيتناقض مع نفسه.
    #
    # ‏والسبب إن الـreturn تحت بيرجع **قبل** منطق الأطفال كله -- جداول
    # الأطفال وحصصهم ونطاق البروتين، ولا واحد فيهم بيتنفّذ. فبدل ما
    # نكرّر المنطق جوّه كل برنامج، الطفل بيتحوّل للعادي، وده اللي
    # بيعدّي على جداول الأطفال فعلاً.
    _kid_prog = None
    if diet_type in _PROGRAMS:
        try:
            import protein_need as _pn_prog
            if _pn_prog.is_child(data.get("age")):
                # ‏الاسم من _NAMES مش من PROGRAMS: PROGRAMS هي الجداول
                # نفسها (أيام ووجبات)، و_NAMES فيها (عربي، إنجليزي،
                # وصف، وصف إنجليزي). الاتنين لازمين -- السطر بيتكتب
                # بلغة الورقة، واسم عربي جوّه جملة إنجليزية بيكسرها.
                from diet_programs import _NAMES as _PROG_NAMES
                _info = _PROG_NAMES.get(diet_type) or ()
                _kid_prog = (_info[0] if len(_info) > 0 else diet_type,
                             _info[1] if len(_info) > 1 else diet_type)
        except Exception:
            _kid_prog = None
    if _kid_prog:
        data["diet_plan_type"] = diet_type = "standard"
        data["kid_program_swap"] = _kid_prog[0]
        data["kid_program_swap_en"] = _kid_prog[1]
        _PROGRAMS = {}

    if diet_type in _PROGRAMS:
        from diet_programs import build_program_plan
        try:
            _target = float(data.get("goal_cal") or 0)
        except (TypeError, ValueError):
            _target = 0.0
        prog_days, prog_warnings = build_program_plan(
            diet_type, target_cal=_target, symptoms=symptoms,
            exclusions=user_exclusions, gender=data.get("gender"),
            goal_type=data.get("goal_type"),
            # ‏الوزن لازم لـOpti-tect: رصيد النقاط كله بيتحسب منه
            weight=data.get("weight"))
        if prog_warnings:
            existing = data.get("notes", "") or ""
            # ‏نفس معالجة الكيميائي والتكميم: أزواج (عربي، إنجليزي) عشان
            # الـPDF الإنجليزي مايطلعش عربي -- الأسطر فيها أرقام وأسماء
            # أيام متغيرة، والترجمة من خريطة ثابتة مش بتعرف تمسكها.
            pairs = list(dict.fromkeys(
                ("⚠️ " + w["reason"], "⚠️ " + w["reason_en"])
                for w in prog_warnings))
            data["chemical_note_pairs"] = pairs
            data["notes"] = (" | ".join(ar for ar, _ in pairs)
                             + (" | " + existing if existing else ""))
        data["program_warnings"] = prog_warnings
        return prog_days

    # النظام الكيميائي دورة ثابتة 6 أيام: اليوم نفسه هو المحتوى (خضار، فاكهة،
    # سمك...) مش خانات بتتملي من مجموعة وجبات، والترتيب جزء من البروتوكول.
    # فبيتبني في وحدته وبيرجع من غير ما يعدي على منطق الأسبوع -- ولا على
    # تدوير السعرات، لأن سعراته هي الأكل نفسه مش رقم مستهدف.
    if diet_type == "chemical":
        from chemical_diet import build_chemical_plan
        chem_days, chem_warnings = build_chemical_plan(
            symptoms, user_exclusions, data.get("gender"))
        # نفس مسار عرض الملاحظات الطبية اللي فوق -- الأخصائي لازم يشوف
        # اليوم اللي مقدرناش نأمّنه قبل ما يبعت الخطة.
        if chem_warnings:
            existing = data.get("notes", "") or ""
            floor_hits = [w for w in chem_warnings if w["kind"] == "below_floor"]
            # نفس التنبيه بيتكرر على أكتر من يوم (تنبيه السكري على يومي
            # الفاكهة مثلاً)، وتكراره حرفياً في الملاحظات مش بيضيف حاجة.
            # بيتشال هنا بس، وبيفضل على كل يوم في المعاينة.
            # الأسطر بتتبنى أزواج (عربي، إنجليزي). الـ PDF بيترجم الملاحظات
            # من خريطة ثابتة، وهي مش بتعرف تترجم النصوص دي لأن فيها أرقام
            # وأسماء أيام متغيرة -- فمن غير الإنجليزي جنبها كانت بتطلع عربي
            # على PDF إنجليزي.
            pairs = list(dict.fromkeys(
                ("⚠️ " + w["reason"], "⚠️ " + w["reason_en"])
                for w in chem_warnings if w["kind"] != "below_floor"))
            # أيام الدورة كلها تحت الحد، فستة أسطر شبه بعضها كانت هتغرق
            # الملاحظات وتخفي اللي بيحتاج قراية فعلاً. سطر واحد بالعدد وأقل
            # يوم هنا، والتفصيل على كل يوم في المعاينة.
            if floor_hits:
                lowest = min(floor_hits, key=lambda w: w["kcal"])
                pairs.append((
                    f"⚠️ {len(floor_hits)} من {len(chem_days)} أيام تحت الحد الآمن "
                    f"({lowest['floor']} kcal) — أقلها {lowest['kcal']} kcal في "
                    f"{lowest['day']}. الدورة قصيرة بطبيعتها، والالتزام بيها محتاج "
                    f"إشراف ومدة محدودة.",
                    f"⚠️ {len(floor_hits)} of {len(chem_days)} days fall under the "
                    f"{lowest['floor']} kcal floor — the lowest is "
                    f"{lowest['kcal']} kcal on {lowest['day_en']}. The cycle is "
                    f"short by design, but following it needs supervision and a "
                    f"limited duration.",
                ))
            # الأزواج بتتخزّن عشان build_pdf يلاقي الإنجليزي لكل سطر
            data["chemical_note_pairs"] = pairs
            data["notes"] = (" | ".join(ar for ar, _ in pairs)
                             + (" | " + existing if existing else ""))
        data["chemical_warnings"] = chem_warnings
        return chem_days

    # ‏بروتوكول ما بعد التكميم: المرحلة هي المحتوى، واللي بيحددها عدد الأسابيع
    # بعد العملية. زي الكيميائي بيرجع في وحدته من غير ما يعدي على تدوير
    # السعرات -- سعراته هي طبيعة المرحلة مش رقم مستهدف، وأول مرحلتين أصلاً
    # تحت أي حد وده صح.
    if diet_type == "sleeve":
        from sleeve_diet import build_sleeve_plan
        weeks = data.get("sleeve_weeks")
        sl_days, sl_warnings = build_sleeve_plan(
            weeks, symptoms, user_exclusions, data.get("gender"))
        if sl_warnings:
            existing = data.get("notes", "") or ""
            # ‏نفس معالجة الكيميائي: أزواج (عربي، إنجليزي) عشان الـPDF
            # الإنجليزي مايطلعش عربي -- الأسطر فيها أرقام وأسماء مراحل
            # متغيرة، والترجمة من خريطة ثابتة مش بتعرف تمسكها.
            pairs = list(dict.fromkeys(
                ("⚠️ " + w["reason"], "⚠️ " + w["reason_en"]) for w in sl_warnings))
            data["chemical_note_pairs"] = pairs
            data["notes"] = (" | ".join(ar for ar, _ in pairs)
                             + (" | " + existing if existing else ""))
        data["sleeve_warnings"] = sl_warnings
        return sl_days

    # ‏جداول الأطفال. القاعدة العادية أطباق بالغين، وأقل كثافة بروتين
    # في قايمة الغدا فيها ٠.٠٤٤ جم/سعر -- واحتياج نورة ٠.٠٢٦. فترتيب
    # الكثافة لوحده (تحت) نزّلها من ١٤٨ جم لـ١١٦، وهي محتاجة ٥٠.
    # ‏الباقي محتاج أطباق مكتوبة لطفل من الأصل، وماكروزها محسوبة من
    # مكوّناتها -- في child_meals.
    try:
        import child_meals
        _child_pool = child_meals.pool_for(data.get("age"), culture)
    except Exception:
        child_meals, _child_pool = None, None
    pool = _child_pool or get_meal_pool(goal, culture)
    breakfasts = list(pool.get("breakfast", []))
    lunches = list(pool.get("lunch", []))
    dinners = list(pool.get("dinner", []))
    # ‏طابور أقل من ٧ بيتستبدل بقايمة البالغين المصرية. وده مع جداول
    # الأطفال كان بيلغي الجداول من غير صوت: الخليجي كان ٦ وجبات لكل
    # خانة، فطفل ٨ سنين خليجي كان بياخد ٦٤-١١٠ جم بروتين بدل ٣٣.
    # ‏فالبديل بقى من **نفس القاعدة** اللي الطابور جاي منها.
    _fb = _child_pool or WEIGHT_LOSS["مصري"]
    if len(breakfasts) < 7: breakfasts = list(_fb["breakfast"])
    if len(lunches) < 7: lunches = list(_fb["lunch"])
    if len(dinners) < 7: dinners = list(_fb["dinner"])
    # ‏مريض الكلى البالغ: وجبات قليلة البروتين (kidney_meals) جنب وجبات مطبخه، قبل
    # الفلترة عشان تعدّي على حالاته التانية زي أي وجبة. ترتيب الكثافة تحت بيطلّعها
    # الأول: أقل وجبات المطابخ كانت ~٠٫٠٥ جم/سعرة وهدف الكلى ~٠٫٠٣٢ (٧ ديسمبر).
    import protein_need as _pn_kidney
    _kidney_pool = (not _child_pool
                    and _pn_kidney.kidney_rate(1.0, symptoms, data.get("age")) is not None)
    if _kidney_pool:
        import kidney_meals
        breakfasts = list(kidney_meals.KIDNEY_MEALS["breakfast"]) + breakfasts
        lunches = list(kidney_meals.KIDNEY_MEALS["lunch"]) + lunches
        dinners = list(kidney_meals.KIDNEY_MEALS["dinner"]) + dinners
    # ‏اسم الخانة بيتبعت مع الفلترة عشان لما الطابور يفضى تماماً (عميل
    # مختار كذا حالة مع بعض) البديل يتجاب من بدايل **الفطار** مش من قايمة
    # عامة فيها أطباق غدا -- اللي كانت بتطلّع "دجاج وأرز" في خانة الفطار.
    breakfasts = filter_by_conditions(breakfasts, symptoms, "breakfast")
    lunches = filter_by_conditions(lunches, symptoms, "lunch")
    dinners = filter_by_conditions(dinners, symptoms, "dinner")

    breakfasts = filter_meals_by_exclusions(breakfasts, user_exclusions, "breakfast", symptoms)
    lunches = filter_meals_by_exclusions(lunches, user_exclusions, "lunch", symptoms)
    dinners = filter_meals_by_exclusions(dinners, user_exclusions, "dinner", symptoms)

    # ‏ولو فضل منها ٧ أو أكتر بعد الفلترة، الخانة بتاخد منها بس -- زي جداول الأطفال.
    # من غير ده التنويع والترتيب الطبي كانوا بيرجّعوا أطباق المطبخ (حمص وعيش أسمر
    # مرتين في يوم بـ٩٤ جم). أقل من ٧ (كلى + سيلياك بيشيل العيش) بيفضل مخلوط.
    if _kidney_pool:
        def _ours(lst):
            mine = [m for m in lst if isinstance(m, dict) and m.get("kidney")]
            return mine if len(mine) >= 7 else lst
        breakfasts, lunches, dinners = _ours(breakfasts), _ours(lunches), _ours(dinners)

    # متابعة: الوجبات اللي كانت في خطة الزيارة اللي فاتت تتأخّر لآخر الطابور،
    # عشان العميل الراجع بعد شهر ياخد أسبوع جديد مش نفس الأكل تاني. تأخير مش
    # حذف -- لو الفلترة الطبية سابت وجبات قليلة، الأفضل يتكرر أكل على إن
    # الخطة تطلع ناقصة.
    avoid = set(data.get("avoid_meals") or [])

    # كيتو: وجبات كيتو حقيقية | لو-كارب: تقليل النشويات
    if diet_type == "keto":
        try:
            breakfasts, lunches, dinners = (
                keto_meals("breakfast", breakfasts, symptoms, user_exclusions),
                keto_meals("lunch", lunches, symptoms, user_exclusions),
                keto_meals("dinner", dinners, symptoms, user_exclusions))
        except Exception as _e:
            print(f"keto meals error: {_e}")
            breakfasts = filter_carbs(breakfasts, True)
            lunches = filter_carbs(lunches, True)
            dinners = filter_carbs(dinners, True)
    elif diet_type == "low_carb":
        breakfasts = low_carb_meals("breakfast", breakfasts, symptoms, user_exclusions, data.get("age"))
        lunches = low_carb_meals("lunch", lunches, symptoms, user_exclusions, data.get("age"))
        dinners = low_carb_meals("dinner", dinners, symptoms, user_exclusions, data.get("age"))

    snacks = snack_queue(data, pool)
    if avoid:
        snacks = _defer_repeats(snacks, avoid)

    days = ["الاحد","الاثنين","الثلاثاء","الاربعاء","الخميس","الجمعة","السبت"]
    plan_info = get_diet_plan_info(diet_type)
    random.shuffle(breakfasts)
    random.shuffle(lunches)
    random.shuffle(dinners)

    # ‏تأخير أكل الزيارة اللي فاتت **بعد** الخلط. كان قبله، والخلط
    # بيمسح الترتيب كله -- فالخاصية كانت ملغية من ناحيتين في نفس
    # الوقت: مش بتلاقي الوجبة أصلاً، ولو لاقتها الخلط بيضيّعها.
    #
    # ‏وقبل الترتيب الإكلينيكي بالقصد: ترتيب الحالة والبروتين
    # sorted ثابت (stable)، فاللي ليهم نفس الأولوية الطبية بيفضلوا
    # بترتيبهم هنا -- يعني الجديد قبل المكرر. الطب الأول، والتنويع
    # بيفصل بين المتساويين.
    if avoid:
        breakfasts = _defer_repeats(breakfasts, avoid)
        lunches = _defer_repeats(lunches, avoid)
        dinners = _defer_repeats(dinners, avoid)

    # ‏هدف السعرات اليومي: اللي الدكتور كتبه. لو مكتوبش، الحصص تفضل زي ما هي
    # بدل ما نخمّن رقم ونكبّر عليه.
    try:
        _base_target = float(data.get("goal_cal") or 0)
    except (TypeError, ValueError):
        _base_target = 0.0

    # ‏تقدير بروتين السناك الواحد. ٨ جم سناك بالغ، وسناك الطفل ٢-٤،
    # ومن غير الفرق ده حساب بروتين اليوم بيزيد ٥ جم من العدم.
    SNK_P = (child_meals.SNACK_P if _child_pool else 8)

    # ── البروتين المستهدف، ودوال الزيادة ──
    #
    # ‏نفس حساب الورقة: وزن العميل × جرام/كجم. الورقة بتطبعه كوصفة،
    # والأكل لازم يوصله -- وإلا الورقة بتكدّب نفسها.
    import protein_fix
    PROTEIN_FACTORS = {"sedentary": 1.0, "light": 1.3, "regular": 1.6,
                       "athlete": 2.0}
    try:
        _pf_w = float(data.get("weight") or 0)
    except (TypeError, ValueError):
        _pf_w = 0.0
    try:
        _pf_ppk = float(data.get("protein_per_kg")
                        or PROTEIN_FACTORS.get(data.get("activity_level")
                                               or "regular", 1.6))
    except (TypeError, ValueError):
        _pf_ppk = 1.6
    # ‏إبر التخسيس بترفع أرضية البروتين. الدالة واحدة بتتنادى هنا وفي
    # الورقة -- لو بقوا اتنين، الورقة بتطبع رقم والجدول يتبني على غيره،
    # وده بالظبط اللي كان بيحصل: الملاحظة بتقول "١.٢-١.٥ جم/كجم"
    # والهدف المطبوع ٩٥ جم (١.٠) لعميلة ٩٥ كجم خاملة على أوزمبيك.
    import protein_need as _pn_meds
    _pf_ppk, _pf_on_inj = _pn_meds.rate_with_meds(_pf_ppk, symptoms,
                                                  data.get("age"))
    # ‏الهدف مش دايماً وزن العميل × جرام/كجم. ورقة نورة (١٠ سنين،
    # ١٠٨.٨ كجم، طول ١٥٢) كانت بتطبع ١٤١ جم بروتين -- تلات أضعاف
    # توصية سنها -- وزيادة البروتين كانت بتشتغل عشان توصّلها. التفاصيل
    # والحساب في protein_need.
    import protein_need
    _target_p, _pf_basis, _pf_why, _pf_used_rate = protein_need.target_grams(
        _pf_w, data.get("height"), data.get("age"), _pf_ppk,
        data.get("fat_pct"), protect_lean=bool(_pf_on_inj))
    data["protein_basis"] = {"grams": _target_p, "weight": _pf_basis,
                             "why": _pf_why, "per_kg": _pf_used_rate}

    # تفضيل البروتين العالي للأهداف اللي محتاجة بروتين أكتر
    _prefer_protein = (goal in ("muscle_gain", "bulking")) or is_cutting or (data.get("activity_level") == "athlete")
    # ‏والطفل بالعكس تماماً. ورقة نورة (١٠ سنين، ١٠٨.٨ كجم) هدفها ٥٠ جم
    # بروتين والأكل كان بيديها بين ٧٦ و**١٨٣**. السبب اتنين مع بعض:
    # الترتيب فوق بيطلّع أعلى الأطباق بروتين (لأن التخسيس is_cutting)،
    # والمعامل اللي بيوصّل اليوم لسعراته بيضرب البروتين مع السعرات --
    # فطبق جمبري ٤٥ جم بروتين بقى ٢٩٠جم جمبري و٩٠ جم بروتين.
    #
    # ‏فالاختيار نفسه بيبقى على **كثافة البروتين** (جم لكل سعر) القريبة
    # من كثافة احتياجه، مش على أعلى بروتين. والقاعدة فيها الأطباق دي
    # فعلاً: يوم الجمعة في نفس الأسبوع طلع ٧٦ جم من غير أي تدخّل.
    _child = protein_need.is_child(data.get("age"))
    # ‏ومريض الكلى زيه (٧ ديسمبر): هدفه ٠٫٨ جم/كجم، وأسبوع عميل ٨٠ كجم طلع
    # أيام بـ٢٠٧ جم بروتين وهدفه ٦٤ -- نفس سبب الطفل بالظبط.
    _kidney = protein_need.kidney_rate(1.0, symptoms, data.get("age")) is not None
    _want_density = 0.0
    if (_child or _kidney) and _target_p > 0 and _base_target > 0:
        _want_density = _target_p / _base_target
    if _want_density > 0:
        def _density_gap(meal):
            _c = float(meal.get("cal") or 0)
            if _c <= 0:
                return 9.9
            return abs(float(meal.get("p") or 0) / _c - _want_density)
        breakfasts = sorted(breakfasts, key=_density_gap)
        lunches = sorted(lunches, key=_density_gap)
        dinners = sorted(dinners, key=_density_gap)
    elif _prefer_protein:
        breakfasts = sorted(breakfasts, key=lambda m: m.get("p", 0), reverse=True)
        lunches = sorted(lunches, key=lambda m: m.get("p", 0), reverse=True)
        dinners = sorted(dinners, key=lambda m: m.get("p", 0), reverse=True)

    # ترتيب حسب الحالة المرضية: المفيد للحالة الأول، المتجنّب آخراً
    _cond_keys = []
    try:
        from meal_extra import conditions_to_keys
        _cond_keys = conditions_to_keys(symptoms)
    except Exception:
        _cond_keys = []
    if _cond_keys:
        breakfasts = _rank_by_condition(breakfasts, _cond_keys)
        lunches = _rank_by_condition(lunches, _cond_keys)
        dinners = _rank_by_condition(dinners, _cond_keys)

    # ‏آخر خطوة قبل الاختيار: مايتكرّرش نفس المكوّن أكتر من ٣ أيام في الفطار.
    # لازم تبقى بعد الترتيب بالبروتين والحالة، عشان متغيّرش أولوياتهم -- هي
    # بتوزّع اللي هما رتّبوه.
    # ‏الوجبات اللي بتتحسب من أكلها الأول (meal_canon.computable_first):
    # بعد الأمان والترتيب الطبي -- اللي بيتشال هنا كان آمن، بس رقمه مكتوب
    # بالإيد وكان بيرجّع اليوم كله لرقم مش رقم أكله.
    # ‏التحويل بحالات العميل ده بالذات: "ارز" -> "أرز أبيض مطبوخ" بيغيّر حكم
    # السكري، فلمريض السكر الاسم بيفضل زي ما هو، ولغيره بيتحسب.
    from meal_database import unsafe_keys_for as _uk
    _canon_keys = tuple(sorted(_uk(symptoms)))
    if not _child_pool:
        import meal_canon
        breakfasts = meal_canon.computable_first(breakfasts, _canon_keys)
        lunches = meal_canon.computable_first(lunches, _canon_keys)
        dinners = meal_canon.computable_first(dinners, _canon_keys)
        snacks = meal_canon.computable_first(snacks, _canon_keys)
    breakfasts = _spread_by_base(breakfasts, take=7, cap=3)
    # ‏والغدا والعشا بمصدر البروتين: سبع أيام دجاج مش خطة، وده كان بيحصل
    # لأن الترتيب بالبروتين بيطلّع الدجاج فوق.
    lunches = _spread_by_base(lunches, take=7, cap=3, base=_main_base)
    dinners = _spread_by_base(dinners, take=7, cap=3, base=_main_base)

    from portion_scale import scale_meal

    def _pf_safe(text):
        """‏الزيادة لازم تعدّي حالات العميل وممنوعاته زي أي أكل تاني."""
        from meal_database import safe_for_all, unsafe_keys_for
        if hits_exclusion(name_bare(text), user_exclusions):
            return False
        return safe_for_all(text, unsafe_keys_for(symptoms))

    def _trim_safe(text):
        """‏وعميل الكيتو (واللو كارب) مايتزوّدلوش عيش مكان البروتين اللي اتقص: غداه الجديد كان
        بيطلع "لحم + باذنجان + خبز أسمر ١٠٠جم" (٢٦ ديسمبر). بيبص على آخر صنف بس:
        ده اللي لسه متزوّد، والوجبة العادية البديلة ممكن يكون فيها عيش أصلًا."""
        if diet_type in ("keto", "low_carb") and "خبز" in text.rsplit(" + ", 1)[-1]:
            return False
        return _pf_safe(text)

    def _pf_slot_for(info):
        """‏الزيادة بتتحط في أكبر وجبة -- هي اللي بتستحمل صنف زيادة."""
        for _k in ("lunch", "dinner", "meal2", "iftar", "breakfast", "meal1"):
            if _k in info["meal_labels"]:
                return _k
        labels = list(info["meal_labels"])
        return labels[0] if labels else "lunch"

    # ‏كل مصدر بروتين موجود في كام يوم من **أكل الأسبوع نفسه**، قبل
    # أي زيادة. من غير ده الزيادة كانت بتدفع صنف من تلات أيام لأربعة
    # (وده حد توزيع الوجبات)، فاختبار التكرار كان بيفشل مرة من تلاتة.
    _pf_used = {}
    try:
        # ‏العدّ على **الخانة اللي الزيادة هتقع فيها بس**، وبنفس دالة
        # التوزيع اللي الأسبوع بيتقاس بيها.
        #
        # ‏نسختين غلط قبل كده:
        #   ١) توكن من عندي ("تونة") -- والدالة بتحوّلها "سمك"، فالعدّ
        #      ماشافش أطباق السمك في الطابور.
        #   ٢) العدّ على اليوم كله -- فالبيض في الفطار ٥ أيام كان
        #      بياكل حصة بياض البيض في الغدا، والتلات مصادر بيطلعوا
        #      "مستهلكين" فالحد بيتجاهل والزيادة تدفع صنف لـ٥.
        #
        # ‏والصح إن الاختبار بيقيس التكرار جوه الخانة الواحدة، فالعدّ
        # لازم يبقى على نفس الخانة.
        _pf_slot = _pf_slot_for(plan_info)
        _pf_pool = {"breakfast": breakfasts, "lunch": lunches,
                    "dinner": dinners}.get(_pf_slot)
        _pf_base = _bf_base if _pf_slot == "breakfast" else _main_base
        if _pf_pool:
            _pf_bases = {_s["ar"]: _pf_base(_s["ar"])
                         for _s in protein_fix.SOURCES}
            for _j in range(7):
                _b = _pf_base(_pf_pool[_j % len(_pf_pool)].get("meal", ""))
                for _name, _want in _pf_bases.items():
                    if _b == _want:
                        _pf_used[_name] = _pf_used.get(_name, 0) + 1
    except Exception:
        _pf_used = {}
    plan = []
    for i in range(7):
        _sh = (_shifts or {}).get(i, 0)
        day_plan = {"day": days[i], "diet_type": diet_type,
                    "meal_labels": plan_info["meal_labels"], "meal_emojis": plan_info["meal_emojis"]}
        # ‏سعرات وبروتين كل خانة لوحدها: المجموع بيتحسب منها، وكل خانة
        # بتتكبّر بنفس المعامل تحت، فلازم نعرف نصيبها.
        _slot_cals, _slot_ps = {}, {}
        if diet_type in ("standard", "keto", "low_carb"):
            b = breakfasts[(i + _sh) % len(breakfasts)]
            l = lunches[(i + _sh) % len(lunches)]
            d = dinners[(i + _sh) % len(dinners)]
            day_plan["breakfast"] = b["meal"]
            day_plan["lunch"] = l["meal"]
            day_plan["dinner"] = d["meal"]
            day_plan["snack"] = snacks[(i + _sh) % len(snacks)]
            _slot_cals = {"breakfast": b.get("cal",300), "lunch": l.get("cal",400),
                          "dinner": d.get("cal",300), "snack": 150}
            _slot_ps = {"breakfast": b.get("p",20), "lunch": l.get("p",30),
                        "dinner": d.get("p",20), "snack": SNK_P}
        elif diet_type == "three_meals":
            # ‏فطار + غدا + عشا **خفيف**. العشا بياخد نصيب أقل بالقصد:
            # النظام ده للي بياكل وجبة واحدة في اليوم وبيتدرّج، والعشا
            # الكامل في أول أسبوع مش هيتاكل -- فالحصة بتتوزّع على اللي
            # هياكله فعلاً بدل ما تتكتب على ورق وتتسبب في ورقة مالهاش
            # علاقة باللي بيحصل.
            b = breakfasts[(i + _sh) % len(breakfasts)]
            l = lunches[(i + _sh) % len(lunches)]
            d = dinners[(i + _sh) % len(dinners)]
            day_plan["breakfast"] = b["meal"]
            day_plan["lunch"] = l["meal"]
            # ‏العشا بياخد **نص** حصة العشا العادي قبل ما يدخل المعادلة.
            # الحصص في القاعدة متساوية تقريباً بين الوجبات، فلو سبناه زي
            # ما هو كان هيطلع عشا كامل ويتكبّر مع الباقي -- و"شوربة عدس
            # ٤٢٠مل + خبز ١٠٠جم" مش عشا خفيف.
            #
            # ‏والتصغير بيتعمل هنا مش في الجدول: نفس أكل العشا بيتقدّم
            # في الأنظمة التانية بحصته الكاملة.
            _dn_text, _dn_eff = scale_meal(d["meal"], DINNER_HALF)
            day_plan["dinner"] = _dn_text
            _slot_cals = {"breakfast": b.get("cal", 400),
                          "lunch": l.get("cal", 500),
                          "dinner": d.get("cal", 300) * _dn_eff}
            _slot_ps = {"breakfast": b.get("p", 22), "lunch": l.get("p", 32),
                        "dinner": d.get("p", 18) * _dn_eff}
        elif diet_type == "two_meals":
            # وجبتين بس: الفطار والغداء، والسعرات كلها بينهم. مفيش عشاء،
            # فالحصة الواحدة أكبر من نظام التلات وجبات.
            b = breakfasts[(i + _sh) % len(breakfasts)]
            l = lunches[(i + _sh) % len(lunches)]
            day_plan["breakfast"] = b["meal"]
            day_plan["lunch"] = l["meal"]
            _slot_cals = {"breakfast": b.get("cal",450), "lunch": l.get("cal",550)}
            _slot_ps = {"breakfast": b.get("p",25), "lunch": l.get("p",35)}
        elif diet_type == "five_meals":
            b = breakfasts[(i + _sh) % len(breakfasts)]
            l = lunches[(i + _sh) % len(lunches)]
            d = dinners[(i + _sh) % len(dinners)]
            day_plan["breakfast"] = b["meal"]
            day_plan["snack1"] = snacks[(i + _sh) % len(snacks)]
            day_plan["lunch"] = l["meal"]
            day_plan["snack2"] = snacks[(i + 3 + _sh) % len(snacks)]
            day_plan["dinner"] = d["meal"]
            _slot_cals = {"breakfast": b.get("cal",300), "lunch": l.get("cal",400),
                          "dinner": d.get("cal",300), "snack1": 150, "snack2": 150}
            _slot_ps = {"breakfast": b.get("p",20), "lunch": l.get("p",30),
                        "dinner": d.get("p",20), "snack1": SNK_P, "snack2": SNK_P}
        elif diet_type == "intermittent_16_8":
            b = breakfasts[(i + _sh) % len(breakfasts)]
            d = dinners[(i + _sh) % len(dinners)]
            day_plan["meal1"] = b["meal"]
            day_plan["snack"] = snacks[(i + _sh) % len(snacks)]
            day_plan["meal2"] = d["meal"]
            _slot_cals = {"meal1": b.get("cal",350), "meal2": d.get("cal",450),
                          "snack": 150}
            _slot_ps = {"meal1": b.get("p",25), "meal2": d.get("p",30),
                        "snack": SNK_P}
        elif diet_type == "intermittent_18_6":
            l = lunches[(i + _sh) % len(lunches)]
            d = dinners[(i + _sh) % len(dinners)]
            day_plan["meal1"] = l["meal"]
            day_plan["meal2"] = d["meal"]
            _slot_cals = {"meal1": l.get("cal",400), "meal2": d.get("cal",400)}
            _slot_ps = {"meal1": l.get("p",30), "meal2": d.get("p",30)}
        elif diet_type == "ramadan":
            l = lunches[(i + _sh) % len(lunches)]
            b = breakfasts[(i + _sh) % len(breakfasts)]
            day_plan["iftar"] = l["meal"]
            day_plan["snack"] = snacks[(i + _sh) % len(snacks)]
            day_plan["suhoor"] = b["meal"]
            _slot_cals = {"iftar": l.get("cal",400), "suhoor": b.get("cal",300),
                          "snack": 150}
            _slot_ps = {"iftar": l.get("p",30), "suhoor": b.get("p",20),
                        "snack": SNK_P}
        elif diet_type == "workout":
            b = breakfasts[(i + _sh) % len(breakfasts)]
            l = lunches[(i + _sh) % len(lunches)]
            d = dinners[(i + _sh) % len(dinners)]
            # ‏مكتوبين ثابتين، فاللي مايناسبش العميل منهم بيتشال.
            def _fit(text):
                left = " + ".join(x for x in text.split(" + ") if _pf_safe(x))
                return left if left not in ("", "قهوة") else snacks[(i + _sh) % len(snacks)]
            day_plan["pre_workout"] = _fit("موزة 1 + زبدة فول سوداني 15جم + قهوة")
            day_plan["breakfast"] = b["meal"]
            day_plan["post_workout"] = _fit("بروتين شيك 30جم + موز 1 + لوز 15جم")
            day_plan["lunch"] = l["meal"]
            day_plan["dinner"] = d["meal"]
            _slot_cals = {"pre_workout": 200, "breakfast": b.get("cal",300),
                          "post_workout": 250, "lunch": l.get("cal",400),
                          "dinner": d.get("cal",300)}
            _slot_ps = {"pre_workout": 2, "breakfast": b.get("p",20),
                        "post_workout": 31, "lunch": l.get("p",30),
                        "dinner": d.get("p",20)}
        # ── الكارب والدهون، لما الوجبة تعرفهم ─────────────────────
        #
        # ‏ورقة البالغ بتقول "دهون مُقدّرة" و"كارب مُقدّر"، وده صحيح:
        # أرقام القاعدة القديمة مكتوبة بالإيد وفيها سعرات وبروتين بس،
        # وقِسْت استخراج الباقي من نص الوجبة فطلع ٧ وجبات من ٥٩٧
        # أصنافها كلها بجرامات مكتوبة.
        #
        # ‏وجبات الأطفال مكتوبة كـ(صنف، جرامات) وماكروزها محسوبة، فهي
        # بتعرف كاربها ودهونها. الفهرس بالنص لأن الخانة بتشيل نص --
        # والقراءة بتحصل هنا، قبل ما الحصص تتكبّر.
        _slot_cs, _slot_fs = {}, {}
        _cf_full = bool(_child_pool)
        if _child_pool:
            for _k in plan_info["meal_labels"]:
                _row = child_meals.MACROS.get(day_plan.get(_k) or "")
                if _row:
                    _slot_cs[_k] = _row[2]
                    _slot_fs[_k] = _row[3]
                elif day_plan.get(_k):
                    _cf_full = False

        total_cal = sum(_slot_cals.values())
        total_p = sum(_slot_ps.values())

        # ── الحصص تتظبط على هدف اليوم ──────────────────────────────────
        #
        # وجبات القاعدة حصصها ثابتة لكل هدف، وهدف العميل رقم متغيّر بيتحسب
        # من وزنه وطوله وسنه ونشاطه. فالمجموع كان بيتحط جنب الهدف والرقمين
        # مش نفس الرقم -- بفرق ١٤٪ في أحسن حالة و٥٦٪ في أسوأها. وأسوأها
        # كانت الأنظمة اللي وجباتها أقل: بتشيل وجبة وتسيب حصص الباقي زي ما
        # هي، فمريض نظام الوجبتين كان بياخد نص سعراته.
        #
        # المعامل بيتحسب على هدف **اليوم** مش الأسبوع، فأيام التدوير العالية
        # حصصها أكبر فعلاً. والمعامل الفعلي (بعد تقريب الجرامات) هو اللي
        # السعرات بتتحسب بيه، عشان الرقم المكتوب يكون رقم الطبق.
        # ‏تمريرتين: التقريب لأقرب ٥ أو ١٠ جرام بيسيب باقي، والتمريرة
        # التانية بتاكل أغلبه. أكتر من كده مابيقرّبش حاجة وبيخلي الأرقام
        # غريبة، فبنوقف عند ٣٪.
        # ‏الأسماء العامة بأسماء جدول الأكل (meal_canon) لكل خانة، مهما كان
        # مصدرها (سناك، نظام خاص، وجبة حالة): المكتبة اتكتبت وقت التحميل،
        # بس الأيام كانت لسه بتاخد سناكس وأنظمة مكتوبة بالأسامي العامة، فـ٧
        # أيام بس من ٢١٠ كانت بتتحسب من أكلها. وجبات الأطفال لأ: ماكروزها
        # متخزنة بنص الوجبة نفسه (child_meals.MACROS).
        if not _child_pool:
            import meal_canon
            for _k in plan_info["meal_labels"]:
                if day_plan.get(_k):
                    day_plan[_k] = meal_canon.canon_meal(day_plan[_k], _canon_keys)
        _day_target = zz_days[i]["kcal"] if i < len(zz_days) else _base_target
        _cur_cals = dict(_slot_cals)
        _cur_ps = dict(_slot_ps)
        # A meal whose text states every quantity computes to a real number;
        # scale from that, not from the library's written label. Meals with
        # default portions or unresolved items keep the label (an estimate).
        # Only a day where EVERY meal computes is seeded; mixing real numbers and
        # labels in one total would be neither.
        _real_all = {_k: computed_meal(day_plan.get(_k))
                     for _k in plan_info["meal_labels"] if day_plan.get(_k)}
        if COMPUTED_SCALING and _real_all and all(_real_all.values()):
            for _k, _real in _real_all.items():
                # both numbers come from the sourced per-ingredient table
                _cur_ps[_k] = _real["p"]
                _cur_cals[_k] = _real["cal"]
        _cur_cs = dict(_slot_cs)
        _cur_fs = dict(_slot_fs)
        _cum = {}          # ‏المعامل المتراكم لكل وجبة من حصتها الأساسية
        # ‏فيه وجبات مابتتحركش: "٢ بيض" مش بيبقى "١.٨ بيضة"، و"سلطة خضراء
        # حرة" مالهاش كمية تتضرب. المعامل الموحّد كان بيتطلب منها تتحرك،
        # هي مابتتحركش، والباقي بيضيع -- وفي نظام وجبتين الوجبة الواحدة
        # نص اليوم، فاليوم كان بيبعد ١٢٪ عن هدفه (١٢٠٠ يطلع ١٣٤٠ أو ١٠٧٤).
        #
        # ‏فبنعمل زي ما التدوير بيعمل مع الحد الأدنى: نثبّت اللي مش بيتحرك،
        # ونرد الباقي على اللي بيتحرك. وبنقفل على الوجبة اللي طلبنا منها
        # تتحرك ومااتحركتش، عشان مانلفّش عليها تاني.
        _stuck = set()
        _seeded_real = bool(COMPUTED_SCALING and _real_all and all(_real_all.values()))
        for _pass in range(5):
            if _seeded_real and _pass:
                # ‏السعرات بعد التكبير من الأكل نفسه، مش من نسبة الجرامات:
                # scale_meal بيرجّع معامل الجرامات، والبيض بالعدد والزيت
                # بالملعقة مابيكبروش بنفس النسبة -- فالتقدير كان بيبعد عن
                # الطبق. ماكانش باين والأيام بتتحسب بالأرقام المكتوبة؛ أول ما
                # بقت بتتحسب من أكلها (meal_canon) طلع يوم رياضي ناقص ٧٪.
                for _k in list(_cur_cals):
                    _r = computed_meal(day_plan.get(_k))
                    if _r:
                        _cur_cals[_k], _cur_ps[_k] = _r["cal"], _r["p"]
            _now = sum(_cur_cals.values())
            if not (_day_target and _now > 0):
                break
            if abs(float(_day_target) / float(_now) - 1.0) < 0.03:
                break
            _movable = [_k for _k in plan_info["meal_labels"]
                        if day_plan.get(_k) and _cur_cals.get(_k, 0) > 0
                        and _k not in _stuck]
            if not _movable:
                break
            _held = sum(_c for _k, _c in _cur_cals.items() if _k not in _movable)
            _free = sum(_cur_cals[_k] for _k in _movable)
            _want = float(_day_target) - _held
            if _free <= 0 or _want <= 0:
                break
            _factor = _want / _free
            # ‏وبرضه الطبق لازم يفضل طبق: حصة أكبر من ٣ أضعاف الأساس أو أقل
            # من تلته بتبقى رقم على الورق مش أكل، فبنقف عند الحد ونسيب
            # الفرق ظاهر بدل ما نكتب حصة مش معقولة.
            for _key in _movable:
                _cap_hi = 3.0 / max(_cum.get(_key, 1.0), 0.01)
                _cap_lo = 0.34 / max(_cum.get(_key, 1.0), 0.01)
                _use = min(max(_factor, _cap_lo), _cap_hi)
                if abs(_use - 1.0) < 0.01:
                    _stuck.add(_key)
                    continue
                _new, _eff = scale_meal(day_plan[_key], _use)
                day_plan[_key] = _new
                _cur_cals[_key] = _cur_cals.get(_key, 0) * _eff
                _cur_ps[_key] = _cur_ps.get(_key, 0) * _eff
                if _key in _cur_cs:
                    _cur_cs[_key] *= _eff
                    _cur_fs[_key] *= _eff
                _cum[_key] = _cum.get(_key, 1.0) * _eff
                if abs(_eff - 1.0) < 0.01:
                    # ‏طلبنا منها تتحرك ومااتحركتش -- يبقى مالهاش كمية
                    # تتضرب (عدد أو حصة حرة). مش هتتحرك في تمريرة تانية.
                    _stuck.add(_key)
        # ── بروتين اليوم يوصل للمستهدف ───────────────────────────────
        #
        # ‏المعامل فوق بيشد السعرات والبروتين مع بعض، فيوم التدوير
        # المنخفض بروتينه بينزل معاه. قِسْتها: أنثى ٩٥ كجم هدفها ١٥٢ جم
        # كان أسبوعها بين ٧٨ و١٤٤ -- ناقص ٤٩٪. ويوم الـ٧٨ في عجز هو
        # بالظبط اللي العميل بيفقد فيه عضل، والورقة بتقول ١٥٢.
        #
        # ‏الخانة بتتسد بزيادة بروتين مقابلها نقص سعرات من أقل خانة
        # كثافة بروتين (وهي النشوية). الحسبة في protein_fix، ومعاها
        # ليه الترتيب لوحده مش حل.
        if _target_p > 0 and day_plan.get(_pf_slot_for(plan_info)):
            _slots = {_k: (_cur_cals.get(_k, 0), _cur_ps.get(_k, 0))
                      for _k in plan_info["meal_labels"]
                      if day_plan.get(_k) and _cur_cals.get(_k, 0) > 0}
            _top = None
            # Try each source in rotation; skip one that repeats a protein already in
            # the slot it would be added to (a chicken dish never gets chicken on top),
            # but keep looking instead of giving the day up.
            for _off in range(len(protein_fix.SOURCES)):
                _cand_top = protein_fix.plan_topup(
                    sum(_cur_ps.values()), _target_p, _slots, _pf_safe,
                    turn=i + _off, used=_pf_used)
                if not _cand_top:
                    break
                _slot_txt = day_plan.get(_pf_slot_for(plan_info)) or ""
                _src_ar = _cand_top["source"].get("ar", "")
                _dup = any(_kw in _src_ar and _kw in _slot_txt
                           for _kw in ("دجاج", "تونة", "بياض", "بيض", "سمك", "لحم", "زبادي", "جبن", "بروتين"))
                if not _dup:
                    _top = _cand_top
                    break
            if _top:
                # ── القطع الأول، والزيادة بقدر اللي اتحرّر فعلاً ──
                #
                # ‏الترتيب ده مش تفصيلة. فيه أطباق مابتتحركش ("٢ بيض"
                # مش بيبقى "١.٨ بيضة"، والسلطة الحرة مالهاش كمية)،
                # فالقطع ممكن يطلب سعرات ومايحرّرش ولا واحدة. وأنا
                # كنت بزوّد الأول وأفترض إن القطع هيدفع -- فاليوم كان
                # بيكسب سعرات ببلاش، والطقم مسكها: أيام في نظام الخمس
                # وجبات بعدت ١١-١٥٪ عن هدفها.
                #
                # ‏دلوقتي القطع بيتعمل ويتقاس، والزيادة بتتسقّف على
                # المقاس. ولو مااتحرّرش حاجة، مافيش زيادة خالص.
                _freed = 0.0
                for _tk, _take in _top["trims"]:
                    if _cur_cals.get(_tk, 0) <= 0 or _take <= 0:
                        continue
                    _before = _cur_cals[_tk]
                    _shrink = max(0.2, 1.0 - _take / _before)
                    _new, _eff = scale_meal(day_plan[_tk], _shrink)
                    day_plan[_tk] = _new
                    _cur_cals[_tk] *= _eff
                    _cur_ps[_tk] *= _eff
                    if _tk in _cur_cs:
                        _cur_cs[_tk] *= _eff
                        _cur_fs[_tk] *= _eff
                    _freed += _before - _cur_cals[_tk]

                _src = _top["source"]
                _per_g = _src["cal"] / 100.0
                _grams = int(round(min(_top["grams"],
                                       _freed / _per_g if _per_g else 0)
                                   / 5.0) * 5)
                if _grams > 0:
                    _cf_full = False     # ‏الزيادة مالهاش سطر كارب/دهون
                    _slot = _pf_slot_for(plan_info)
                    _add = dict(_top, grams=_grams)
                    day_plan[_slot] = (day_plan[_slot] + " + "
                                       + protein_fix.line(_add))
                    _cur_cals[_slot] = (_cur_cals.get(_slot, 0)
                                        + _grams * _per_g)
                    _cur_ps[_slot] = (_cur_ps.get(_slot, 0)
                                      + _grams * _src["p"] / 100.0)
                    _pf_used[_src["ar"]] = _pf_used.get(_src["ar"], 0) + 1
                    day_plan["protein_topup"] = {
                        "grams": _grams,
                        "source_ar": _src["ar"],
                        "source_en": _src["en"],
                        "slot": _slot,
                        "trim": _top["trims"][0][0] if _top["trims"] else "",
                        "closed": bool(_top["closed"]
                                       and _grams >= _top["grams"]),
                    }

        if sum(_cur_cals.values()) > 0:
            total_cal = int(round(sum(_cur_cals.values())))
            total_p = int(round(sum(_cur_ps.values())))

        day_plan["total_cal"] = total_cal
        day_plan["total_p"] = total_p
        # ‏بيتكتبوا بس لما كل خانة في اليوم تعرف كاربها ودهونها. يوم
        # ناقص خانة واحدة مايطلعش رقم ناقص وهو ساكت عن النقص.
        if _cf_full and _cur_cs:
            day_plan["total_c"] = int(round(sum(_cur_cs.values())))
            day_plan["total_f"] = int(round(sum(_cur_fs.values())))
        if i < len(zz_days):
            zd = zz_days[i]
            day_plan["target_cal"] = zd["kcal"]
            day_plan["zigzag_pct"] = zd["pct"]
            day_plan["zigzag_level"] = zd["level"]
            day_plan["target_p"] = zd["protein_g"]
            day_plan["target_c"] = zd["carb_g"]
            day_plan["target_f"] = zd["fat_g"]
        if _base_target:
            day_plan["goal_cal_day"] = int(round(float(_base_target)))
        if "كلوي" in _uk(symptoms):     # ‏مرحلة ٣-٥ والغسيل
            protein_fix.limit_potato(day_plan, is_safe=_pf_safe)
        if _kidney:
            protein_fix.trim_for_kidney(day_plan, day_plan.get("target_p") or _target_p,
                                        is_safe=_pf_safe)
        elif _target_p > 0:
            # ‏الكبار كمان (٨ ديسمبر): عميل هدفه ١٢٤ جم خد ١٧٠-٢٦٩ جم و"صدر
            # دجاج ٣٩٠جم" في الغدا. (tests/test_adult_protein_portions.py)
            protein_fix.trim_protein(day_plan, day_plan.get("target_p") or _target_p,
                                     is_safe=_trim_safe)
        refresh_day_totals(day_plan, plan_info, data if _child else None,
                           data.get("weight"))
        # ‏يوم وجباته مابتكبرش كان بيطلع ناقص لحد ٤٥٪ (protein_fix.fill_short_day).
        # الأطفال لأ، والكلى سعرات من غير بروتين (protein_fix._kidney_steps).
        _short = float(day_plan.get("target_cal") or day_plan.get("goal_cal_day") or 0) - day_plan["total_cal"]
        if not _child and _short > 0.05 * (day_plan["total_cal"] + _short):
            _room_p = 0
            if _kidney:       # ‏نفس سقف trim_for_kidney: الهدف +١٠٪
                _room_p = (day_plan.get("target_p") or _target_p) * 1.10 - protein_fix.day_protein(day_plan)
            _given = protein_fix.fill_short_day(day_plan, _short, is_safe=_trim_safe,
                                                starch=diet_type not in ("keto", "low_carb"),
                                                kidney=_kidney,
                                                protein_room=_room_p)
            if _given:
                day_plan["total_cal"] = int(round(day_plan["total_cal"] + _given))
                refresh_day_totals(day_plan, plan_info, None, data.get("weight"))
        plan.append(day_plan)
    return plan


# Off by default: scaling from computed kcal is correct but exposes that library
# meals cannot reach low/high day targets (counted items are capped), so some days
# land 19-23% short of target instead of hiding it behind label numbers. Needs a
# product decision plus the proposed explicit recipes before it is switched on.
COMPUTED_SCALING = os.environ.get("NX_COMPUTED_SCALING") != "0"


def _is_exact(r):
    """Original exact; or, only with NX_PROPOSED_VARIANTS=1 and NX_PROPOSED_LEVEL=A|B (experiment,
    off by default), proposed source-matched variants (A) or also a new salad recipe (B)."""
    if r.get("exact"):
        return True
    if os.environ.get("NX_PROPOSED_VARIANTS") != "1":
        return False
    lvl = os.environ.get("NX_PROPOSED_LEVEL")
    return bool((lvl == "A" and r.get("exact_if_proposed")) or (lvl == "B" and r.get("exact_if_proposed_recipe")))


def computed_meal(text):
    """{"cal", "p"} when every item of the meal has a stated quantity and resolves,
    else None. A default portion is a guess and does not count."""
    if not text or not isinstance(text, str):
        return None
    import meal_macros
    r = meal_macros.macros(text)
    if not r["complete"] or not r["items"]:
        return None
    # stated quantity AND exact food identity (not a generic bridge), per item
    if not _is_exact(r):
        return None
    return {"cal": float(r["cal"]), "p": float(r["p"])}


def _variety_max(plan):
    """Most repeats of one main ingredient in any of breakfast/lunch/dinner."""
    from collections import Counter
    worst = 0
    for slot, base_of in (("breakfast", _bf_base), ("lunch", _main_base),
                          ("dinner", _main_base)):
        c = Counter(base_of(d.get(slot, "")) for d in plan if d.get(slot))
        if c:
            worst = max(worst, c.most_common(1)[0][1])
    return worst


# NOT clinical guidance and not a per-client requirement. 0.95 g/kg is the
# threshold the repo's own test_protein_target.py uses as a "deficit day starves
# protein" tripwire. It is used here only to rank alternate meal choices and to
# print an engineering warning; the doctor's protein target (protein_need) stays
# the source of truth. Provenance: tests/test_protein_target.py DAY_FLOOR_PER_KG.
PROTEIN_FLOOR_PER_KG = 0.95


def _protein_short(day, weight):
    try:
        return bool(weight) and (day.get("total_p") or 0) / float(weight) < PROTEIN_FLOOR_PER_KG
    except (TypeError, ValueError):
        return False


def _repeated_days(plan, slots=("breakfast", "lunch", "dinner", "snack")):
    """Days whose whole menu (food names, quantities ignored) repeats an earlier day."""
    seen, n = set(), 0
    for d in plan:
        sig = tuple(re.sub(r"[\d.]+", "", str(d.get(k, "") or "")) for k in slots)
        if sig in seen:
            n += 1
        seen.add(sig)
    return n


def _n_items(plan):
    return sum(1 for d in plan if (d.get("calc") or {}).get("basis") == "items")


def _week_penalty(plan, weight=None):
    """Lower is better: unmet computed days cost their gap, out-of-band protein costs 10."""
    pen = 0.0
    for d in plan:
        c = d.get("calc") or {}
        if c.get("target_met") is False:
            pen += abs(c.get("target_gap_pct") or 0)
        if c.get("protein_in_band") is False:
            pen += 10
        if _protein_short(d, weight):
            pen += 10
    return pen


def generate_weekly_plan(data, seed=None):
    """Seven-day plan. When a fully computed day misses its target (or a child's
    protein band) by more than the stated residual, try other meals from the SAME
    already-filtered pools for that day and keep the week with the smallest penalty.
    A day that still misses is reported as unmet on day["calc"], never hidden."""
    if seed is None:
        import time
        seed = "w%d-%d" % ((data.get("user_id") or 1), time.time_ns())
    plan = _generate_week(data, seed)
    _w = data.get("weight")
    best, shifts, best_pen = plan, {}, _week_penalty(plan, _w)
    for _round in range(3):
        bad = [i for i, d in enumerate(best)
               if (d.get("calc") or {}).get("target_met") is False
               or (d.get("calc") or {}).get("protein_in_band") is False
               or _protein_short(d, _w)]
        if not bad or best_pen == 0:
            break
        improved = False
        for i in bad:
            for sh in range(1, 7):
                trial = dict(shifts)
                trial[i] = shifts.get(i, 0) + sh
                try:
                    cand = _generate_week(data, seed, trial)
                except Exception:
                    continue
                pen = _week_penalty(cand, _w)
                # never trade an unmet day for an unknown one: the candidate must
                # keep at least as many fully computed days as the best week
                if _n_items(cand) < _n_items(best):
                    continue
                # nor may a swap cost the week its variety
                if _variety_max(cand) > max(_variety_max(plan), 3):
                    continue
                if _repeated_days(cand) > _repeated_days(best):
                    continue
                if pen < best_pen - 0.5:
                    best, shifts, best_pen, improved = cand, trial, pen, True
                    break
        if not improved:
            break
    for d in best:
        d.get("calc") and d["calc"].update(alternates_tried=bool(shifts))
    return best


def _generate_week_marker():
    return None


def refresh_day_totals(day, plan_info=None, child_data=None, weight=None):
    """Recompute day["calc"] from the FINAL meal texts and, when every meal has
    stated quantities, make the stored totals equal that sum. Call after any
    change to the meals (generation transforms, doctor edits, templates) so the
    total, protein and calc never describe different food."""
    calc = day_calc(day, plan_info)
    day["calc"] = calc
    if calc["basis"] == "items":
        day["total_cal"] = calc["computed_cal"]
        day["total_p"] = calc["computed_p"]
        if day.get("total_c") is not None or day.get("total_f") is not None:
            day["total_c"] = calc["computed_c"]
            day["total_f"] = calc["computed_f"]
        if child_data is not None:
            try:
                b = protein_need.band(child_data.get("weight"), child_data.get("height"),
                                      child_data.get("age"),
                                      child_data.get("protein_per_kg") or 1.0,
                                      calc["computed_cal"])
            except Exception:
                b = None
            if b:
                calc["protein_band"] = list(b)
                calc["protein_in_band"] = b[0] <= calc["computed_p"] <= b[1]
    if weight:
        calc["protein_short"] = _protein_short(day, weight)
    return calc


def _entry_issues(r):
    """Entries of one meal that stop it being calculated from the written food, each with a
    reason code the doctor can act on by editing the text: identity / basis / qualifier /
    variant / composite / unit (item unresolved), noquantity (no amount written),
    generic (a generic word bridged to a table row), nofood (no table row)."""
    out = []
    for i in r.get("items", []):
        u = i.get("unresolved")
        if u:
            code = str(u).split(":", 1)[0]
            detail = str(u).split(":", 1)[1] if ":" in str(u) else ""
        elif not i.get("food"):
            code, detail = "nofood", ""
        elif not i.get("explicit_quantity"):
            code, detail = "noquantity", ""
        elif not i.get("exact_identity"):
            code, detail = "generic", i.get("food") or ""
        else:
            continue
        ent = {"text": i.get("text", ""), "code": code, "detail": detail}
        # A named source-backed cooked option for this row, offered for review only (never applied here).
        import meal_option_foods
        opt = meal_option_foods.OPTION_FOR.get(i.get("food"))
        if opt and code == "basis" and i.get("grams"):
            ent["option"] = {"name": opt, "text": "%g جم %s" % (i["grams"], opt)}
        out.append(ent)
    return out


def day_calc(day_plan, plan_info=None):
    """What the foods written in this day add up to, next to the stored total.

    total_cal is the library's written labels scaled toward the target. It is
    not the sum of the listed foods. This is that sum, computed by meal_macros
    from the quantities in the text: basis is "items" only when every meal of
    the day computes completely from stated quantities; otherwise "label" and
    computed_cal is a partial sum (a lower bound), never a day total.
    """
    import meal_macros
    keys = list((plan_info or {}).get("meals") or []) or [
        k for k in ("breakfast", "lunch", "dinner", "snack", "snack1", "snack2",
                    "meal1", "meal2", "iftar", "suhoor", "pre_workout", "post_workout")
        if day_plan.get(k)]
    cal = p = c = f = 0
    slots = {}
    complete = True
    for key in keys:
        text = day_plan.get(key)
        if not text:
            continue
        r = meal_macros.macros(text)
        # a default portion (no quantity written) is a guess, not a stated amount
        explicit = all(i.get("explicit_quantity") for i in r["items"])
        ok = _is_exact(r)
        slots[key] = {"complete": ok, "cal": r["cal"], "unresolved": r["unresolved"][:4],
                      "default_portion": bool(r["complete"]) and not explicit,
                      "generic_identity": bool(r["complete"]) and explicit and not ok,
                      "all_sourced": bool(r["all_sourced"]),
                      "entries": _entry_issues(r)}
        cal += r["cal"]
        p += r["p"]
        c += r.get("c") or 0
        f += r.get("f") or 0
        complete = complete and ok
    basis = "items" if complete and slots else "label"
    out_gap = None
    tgt = day_plan.get("target_cal") or day_plan.get("goal_cal_day")
    if basis == "items" and tgt:
        # The scaler stops at 3% of the target and counted items (whole eggs) or
        # 5 g steps leave a residual, so 5% is the line between "met" and "unmet".
        _raw_gap = (cal - float(tgt)) / float(tgt) * 100
        out_gap = round(_raw_gap, 1)
    # ‏الحكم على الفرق قبل التقريب: يوم بعيد ٥.٠٤٥٪ كان بيتقرّب لـ٥.٠ ويتقال
    # "اتحقق" -- اتمسك أول ما الأيام بقت بتتحسب من أكلها (meal_canon).
    return {"target_gap_pct": out_gap,
            "target_met": (abs(_raw_gap) <= 5.0) if out_gap is not None else None,
            "basis": basis,
            "computed_cal": int(round(cal)), "computed_p": int(round(p)),
            "computed_c": int(round(c)), "computed_f": int(round(f)),
            "slots": slots,
            "incomplete_slots": [k for k, v in slots.items() if not v["complete"]]}


def get_allowed_forbidden(symptoms, goal="weight_loss", age=None, deficit=0):
    """‏المسموح والممنوع للحالة.

    age و deficit اختياريين، وبيشتغلوا مع بعض على سطور السمنة.

    القايمة الأصلية مكتوبة لبالغ ("عجز سعري معتدل + بروتين عالي")، وعلى
    ورقة طفل الجملتين دول ضرر مش نصيحة: الأول بيقول للأهل قلّلوا أكل طفل
    بيكبر، والتاني بيخليهم يزوّدوا بروتين فوق حمل عالي أصلاً.

    بس البديل لازم يبقى **صح**. أول نسخة حطّت "تثبيت الوزن مع زيادة
    الطول" على كل ورقة طفل، والدكتور سأل السؤال الصح: "ده أديله الجدول
    ده إزاي وهو بينزل وزن؟" -- وكان محق، لأن البرنامج بيبني على رقم
    السعرات اللي اتكتب زي ما هو. يعني ورقة فيها عجز ٦٠٠ سعرة كانت
    بتتطبع ومكتوب عليها "تثبيت". الكلام بقى بيتبع الأكل: فيه عجز
    فعلي؟ الورقة تقول عجز. مافيش؟ تقول تثبيت.

    deficit = الحرق ناقص الهدف (موجب يعني عجز).
    """
    from meal_database import unsafe_keys_for, _contains_unsafe
    try:
        import protein_need as _pn_kid
        _is_kid = _pn_kid.is_child(age) if age is not None else False
    except Exception:
        _is_kid = False
    try:
        _deficit = int(float(deficit or 0))
    except (TypeError, ValueError):
        _deficit = 0
    has_g6pd = _has(symptoms, ["g6pd","g6bd","فافيزم"])
    has_thal = _has(symptoms, ["ثلاسيميا","thalassemia"])
    has_colon = _has(symptoms, ["قولون عصبي","ibs"])
    has_lactose = _has(symptoms, ["لاكتوز","lactose"])
    needs_d3 = _has(symptoms, ["نقص فيتامين d","نقص d3"])
    needs_fe = _has(symptoms, ["نقص الحديد","فقر دم"])
    if goal in ["muscle_gain","bulking"]:
        allowed = ["مصادر بروتين عالية: دجاج + لحم + سمك + بيض","كاربوهيدرات معقدة: ارز بني + شوفان + بطاطا",
                   "مكسرات + افوكادو + زيت زيتون","حليب كامل + زبادي يوناني","بروتين شيك بعد التمرين"]
        forbidden = ["الأكل المقلي الزائد","السكريات المضافة","المشروبات الغازية","الوجبات السريعة"]
    else:
        allowed = ["دجاج مشوي أو فرن + بيض","شوفان + خبز أسمر + أرز بني",
                   "زبادي يوناني سادة + جبن قريش","ملوخية + كوسة + خضار مطبوخة",
                   "زيت زيتون (ملعقة) + فاكهة طازجة","شاي أخضر + ماء بالليمون"]
        forbidden = ["الخبز الأبيض","الأكل المقلي + السمن","المشروبات الغازية","الحلويات والسكريات"]
    if has_g6pd:
        forbidden = ["الفول بكل أنواعه","الحمص والبقوليات الحمراء"] + forbidden
        allowed = ["عدس أصفر بكميات محدودة"] + allowed
    else:
        if goal in ["weight_loss","maintenance"]:
            allowed = ["فول مدمس + عدس + شوربات + سمك مشوي"] + allowed
    if has_thal:
        forbidden = ["الكبدة والأعضاء الداخلية","اللحوم الحمراء بإفراط"] + forbidden
        allowed = ["شاي مع الوجبات"] + allowed
    if has_colon:
        forbidden.append("التوابل الحارة")
        forbidden.append("الكافيين الزائد")
    if has_lactose:
        forbidden = ["الحليب والألبان كاملة الدسم","الجبن الطازج","الايس كريم"] + forbidden
        allowed = ["حليب اللوز / الصويا / جوز الهند","جبن معتق بكميات قليلة"] + allowed
    if needs_d3:
        allowed = ["أسماك دهنية: سلمون","صفار البيض + الفطر","تعرض للشمس 15 دقيقة"] + allowed
    if needs_fe and not has_thal:
        allowed = ["لحوم حمراء + كبدة","سبانخ + عدس"] + allowed

    # ── حالات إضافية ──
    from meal_database import substring_symptoms
    has_diabetes = _has(symptoms, ["سكري","سكر","diabet"])
    has_hyper = _has(substring_symptoms(symptoms), ["ضغط","hypertension"])
    has_kidney = _has(substring_symptoms(symptoms), ["كلى","كلي","كلوي","kidney"])
    has_heart = _has(symptoms, ["قلب","heart","شريان"])
    has_preg = _has(symptoms, ["حمل","رضاع","حامل","pregnan"])
    has_obesity = _has(symptoms, ["سمنة","obes"])
    has_constip = _has(symptoms, ["امساك","إمساك","constip"])
    if has_diabetes:
        forbidden = ["السكر المضاف + العصائر + المشروبات الغازية","الأرز الأبيض والخبز الأبيض","الحلويات والمعجنات"] + forbidden
        allowed = ["كارب معقّد بكميات محسوبة: شوفان + أرز بني","خضار غير نشوية + بروتين في كل وجبة","قياس السكر قبل الأكل وبعده بساعتين"] + allowed
    if has_hyper:
        forbidden = ["الملح الزائد + المخللات + المعلبات","الصوصات الجاهزة + اللحوم المصنّعة"] + forbidden
        allowed = ["أكل قليل الملح + خضار ورقية","تقليل الكافيين + مياه كافية"] + allowed
    if has_kidney:
        forbidden = ["البوتاسيوم العالي: موز/طماطم/بطاطا بكثرة","البروتين والفوسفور الزائد","الملح والمعلبات"] + forbidden
        allowed = ["بروتين معتدل حسب تعليمات الطبيب","كمية المياه حسب إرشاد الطبيب"] + allowed
    if has_heart:
        forbidden = ["الدهون المشبعة + المقليات","اللحوم المصنّعة + السمن"] + forbidden
        allowed = ["أوميجا 3: سمك مرتين أسبوعياً","زيت زيتون + أفوكادو + مكسرات"] + allowed
    if has_preg:
        forbidden = ["الكبدة + الأسماك عالية الزئبق","الأطعمة النيئة وغير المبسترة","الكافيين الزائد"] + forbidden
        allowed = ["حمض فوليك: خضار ورقية + بقوليات","كالسيوم: ألبان مبسترة","حديد وبروتين كافي"] + allowed
    if has_obesity:
        forbidden = ["الوجبات السريعة + السعرات الفارغة","المشروبات السكرية"] + forbidden
        if _is_kid and _deficit >= CHILD_DEFICIT_FLAG:
            # ‏الورقة فيها عجز فعلي. الأهل لازم يعرفوا إن ده عجز مقصود
            # ومحسوب -- مش "تثبيت" زي ما كانت بتقول، ومش "عجز معتدل"
            # المفتوحة بتاعت البالغين. والقياس كل أسبوعين لأن الطفل
            # بيكبر والرقم لوحده مابيكفيش.
            allowed = ["عجز محسوب بإشراف — مش تقليل أكل من نفسكم",
                       "الوزن والطول يتقاسوا كل أسبوعين",
                       "خضار كتير + لعب أو رياضة يومي"] + allowed
        elif _is_kid:
            # ‏سمنة الأطفال من غير عجز: المتّبع تثبيت الوزن والطول
            # يزيد، فالـBMI ينزل من غير ما الطفل ينزل. ومفيش "بروتين
            # عالي" على ورقة طفل، لأن الجداول بتوصل حمل عالي أصلاً وأب
            # بياخد الجملة بحرفيتها بيزوّد فوقه.
            allowed = ["سعرات تكفي النمو + تثبيت الوزن مع زيادة الطول",
                       "خضار كتير + لعب أو رياضة يومي"] + allowed
        else:
            allowed = ["عجز سعري معتدل + بروتين عالي","خضار كتير + مشي يومي"] + allowed
    if has_constip:
        allowed = ["ألياف: خضار + فاكهة بقشرها + شوفان","مياه كافية (8 أكواب)","زبادي / بروبيوتيك"] + allowed

    # ── أمراض إضافية ──
    has_hypothyroid = _has(symptoms, ["خمول الغدة","hypothyroid","قصور الغدة"])
    has_hyperthyroid = _has(symptoms, ["نشاط الغدة","hyperthyroid","فرط الغدة","فرط نشاط"])
    has_gout = _has(symptoms, ["نقرس","gout","حمض اليوريك","يوريك"])
    has_fatty_liver = _has(symptoms, ["كبد دهني","الكبد الدهني","fatty liver","دهون الكبد"])
    has_chol = _has(symptoms, ["كوليسترول","cholesterol","دهون الدم"])
    has_uc = _has(symptoms, ["القولون التقرحي","تقرحي","ulcerative","كرون","crohn"])
    has_t1d = _has(symptoms, ["النوع الاول","النوع الأول","type 1","نوع اول"])

    if has_hypothyroid:
        forbidden = ["الجلوتين (خصوصاً مع هاشيموتو)","الصويا بكثرة","الكرنب/القرنبيط النيء بكثرة","الأكل المصنّع والسكريات"] + forbidden
        allowed = ["يود: سمك + بيض","سيلينيوم: مكسرات برازيلي","زنك + بروتين كافي","خضار مطبوخة"] + allowed
    if has_hyperthyroid:
        forbidden = ["اليود الزائد (ملح اليود + أعشاب بحرية)","الكافيين والمنبّهات"] + forbidden
        allowed = ["سعرات وبروتين أعلى (الحرق عالي)","كالسيوم + فيتامين D لحماية العظم","وجبات متكررة"] + allowed
    if has_gout:
        forbidden = ["اللحوم الحمراء + الأعضاء (كبدة/كلاوي)","مأكولات بحرية عالية البيورين","الفركتوز والمشروبات السكرية","الكحول"] + forbidden
        allowed = ["مياه كثيرة (2-3 لتر)","ألبان قليلة الدسم","كرز + فيتامين C","بروتين نباتي معتدل"] + allowed
    if has_fatty_liver:
        forbidden = ["السكر والفركتوز والعصائر","المقليات والدهون المشبعة","الأكل المصنّع","الكحول"] + forbidden
        allowed = ["نزول 10% من الوزن","ألياف 25جم يومياً على الأقل","دهون أقل من 25% من السعرات",
                   "خضار ورقية + بروكلي + كرنب","حبوب كاملة: أرز بني وشوفان وكينوا","بروتين قليل الدهن + أوميجا 3",
                   "رياضة 30 دقيقة يومياً"] + allowed
    if has_chol:
        forbidden = ["الدهون المشبعة والمتحولة","المقليات + السمن + المعجنات","صفار البيض بكثرة"] + forbidden
        allowed = ["ألياف ذائبة: شوفان + بقوليات","أوميجا 3: سمك دهني","زيت زيتون + مكسرات + أفوكادو"] + allowed
    if has_uc:
        forbidden = ["الألياف الخشنة وقت النوبة","البهارات الحارة + الدهون العالية","الألبان لو فيه حساسية","الكحول والكافيين"] + forbidden
        allowed = ["أكل سهل الهضم وقت النوبة","بروتين قليل الدهن + أوميجا 3","سوائل كافية","بروبيوتيك حسب التحمّل"] + allowed
    if has_t1d:
        forbidden = ["السكريات السريعة المنفردة","العصائر والمشروبات الغازية"] + forbidden
        allowed = ["حساب الكارب لكل وجبة (carb counting)","توزيع الكارب مع جرعة الأنسولين","كارب معقّد + ألياف","سناك لتجنب هبوط السكر"] + allowed

    # ‏آخر خطوة: القايمة تتعرض على نفس قوايم المنع اللي الوجبات بتتفلتر بيها.
    #
    # القوايم فوق مكتوبة بإيد وبفرع لكل حالة (_has)، فأي حالة مالهاش فرع
    # بتاخد القايمة العامة. النتيجة إن ورقة مريض سيلياك كانت بتقول له إن
    # **"شوفان + خبز أسمر + أرز بني" مسموح** -- والفلترة في نفس الوقت شايلة
    # كل وجبة فيها خبز من جدوله. يعني الجدول صح والنصيحة اللي جنبه غلط.
    # نفس الحاجة في G6PD: "عدس أصفر بكميات محدودة" مكتوبة مسموح، والعدس في
    # قايمة منعه.
    #
    # الفلترة بتحصل على مستوى الصنف مش السطر: "شوفان + خبز أسمر + أرز بني"
    # بيفضل "شوفان + أرز بني" -- لو شلنا السطر كله كنا هنمنع الشوفان والأرز
    # البني بلا سبب. واللي بيتشال بيتحوّل للممنوع، عشان المريض يشوف السبب.
    keys = unsafe_keys_for(symptoms)
    if keys:
        def _banned(item):
            return any(_contains_unsafe(item, k) for k in keys)

        kept, dropped = [], []
        for line in allowed:
            parts = [x.strip() for x in str(line).split(" + ") if x.strip()]
            safe = [x for x in parts if not _banned(x)]
            dropped += [x for x in parts if _banned(x)]
            if safe:
                kept.append(" + ".join(safe))
        allowed = kept
        for item in dropped:
            if item not in forbidden:
                forbidden.append(item)

    return allowed[:8], forbidden[:8]

# ‏نطاقات الإيموجي: نفس اللي بيتشال من الشاشة (food_suggest.no_emoji).
from food_suggest import EMOJI_RX as _EMOJI_RX  # noqa: E402


def _protein_target(data, weight, per_kg):
    """‏هدف البروتين زي ما المحرّك حسبه بالظبط.

    ‏الورقة والمحرّك لازم يكونوا على نفس الرقم. كانوا اتنين: المحرّك
    على protein_need والورقة على weight × per_kg، فورقة نورة (١٠
    سنين) طبعت ١٤١ جم والجدول اللي تحتها متبني على ٥٠.
    """
    try:
        import protein_need
        grams, _basis, _why, _used = protein_need.target_grams(
            weight, data.get("height"), data.get("age"), per_kg,
            data.get("fat_pct"),
            protect_lean=protein_need.on_glp1(data.get("symptoms") or []))
        return grams
    except Exception:
        return round(float(weight or 0) * float(per_kg or 0))


def plan_html(data, plan=None, clean=False):
    """‏صفحة الجدول كـHTML. build_pdf تحتها بتحوّلها لـPDF.

    مفصولة عن التحويل لسببين: الاختبار يقرا HTML مباشرة بدل ما يستخرج نص من
    PDF (استخراج العربي بيلغبط الحروف فالاختبار عليه مش دليل)، والصفحة دي
    تنفع تتعرض أو تتطبع زي ما هي بعدين.

    الورقة بقت الجدول والمسموح والممنوع وبس، بطلب الدكتور: "مفهوش أي
    إضافات غير الممنوع والمسموح بالنسبة للحالة". فمحصّلش إن هوية
    العيادة تتشال في وضع وتفضل في وضع -- مابقتش موجودة في الاتنين،
    وclean مابقاش له أثر على المطبوع. سايبينه عشان النداءات اللي
    بتبعته (النسخة النضيفة، لينك الخطة) تفضل شغالة من غير تعديل.

    الأرقام والملحوظات الإكلينيكية مراحتش: بتتجمع في
    data["sheet_notes"] وبتتعرض للأخصائي في المعاينة قبل التسليم.
    """
    import datetime as dt
    if plan is None: plan = generate_weekly_plan(data)

    # The PDF is the artefact the client keeps, so it follows the language the
    # plan was produced in. Meal text is stored in Arabic (the condition filters
    # match on it) and translated on the way into the document.
    _pdf_ar = session.get("lang", "ar") == "ar"

    def _L(ar, en):
        return ar if _pdf_ar else en

    def _meal(txt):
        # ‏العربي بياخد مكيال جنب كل صنف ("ارز 150جم (≈ كوب)") -- نفس
        # meal_sheet في core، عشان الـPDF والينك يقولوا نفس الكلام.
        if _pdf_ar:
            from measures import annotate
            from food_suggest import hide_ref
            return hide_ref(name_bare(annotate(txt)))
        from food_suggest import hide_ref
        return hide_ref(translate_meal(name_bare(txt)))

    symptoms = data.get("symptoms", [])
    goal = data.get("goal_type", "weight_loss")
    diet_type = data.get("diet_plan_type", "standard")
    plan_info = get_diet_plan_info(diet_type)
    try:
        _gap = float(data.get("tdee") or 0) - float(data.get("goal_cal") or 0)
    except (TypeError, ValueError):
        _gap = 0
    allowed, forbidden = get_allowed_forbidden(symptoms, goal, data.get("age"),
                                               deficit=_gap)

    # ‏المياه: رقم العميل نفسه لو متسجّل، في أول المسموح.
    #
    # ‏الورقة اتشال منها صندوق الماء بطلب الدكتور ("مفهوش أي إضافات غير
    # الممنوع والمسموح"). ولما طلب المياه ترجع لعميلة معيّنة، رجعت **جوه
    # المسموح** مش كصندوق جديد -- فالورقة شكلها زي ما هو، والرقم وصل.
    #
    # ‏والرقم من ورقة تحليل العميل (data["water_l"]) مش قاعدة عامة: ١.٨
    # لتر بتاعة بنت ٥٢ كجم مش نفس رقم راجل ٩٥ كجم.
    try:
        _water = float(data.get("water_l") or 0)
    except (TypeError, ValueError):
        _water = 0
    if _water > 0:
        _w_txt = ("%g" % _water).rstrip("0").rstrip(".") or "0"
        allowed = [_L("مياه %s لتر يومياً" % _w_txt,
                      "Water: %s litres a day" % _w_txt)] + allowed
    try:
        tdee = float(data.get("tdee", 0) or 0)
        target = float(data.get("goal_cal", 0) or 0)
        deficit = int(tdee - target) if tdee and target else 0
    except: deficit = 0
    notes_parts = []
    if symptoms: notes_parts.append(" - ".join(symptoms))
    allergies_data = data.get("allergies", [])
    if allergies_data: notes_parts.append(_L("حساسية: ", "Allergies: ") + " - ".join(allergies_data))
    if data.get("disliked_foods"): notes_parts.append(_L("لا يأكل: ", "Does not eat: ") + data.get("disliked_foods"))
    if data.get("notes"):
        # guidance notes are stored in Arabic; render them in the reader's language
        _n = data.get("notes")
        if not _pdf_ar:
            # translate_boost_note works off a fixed map, so it cannot touch a
            # line carrying live numbers or a day name. The chemical-diet lines
            # ship their own English, keyed by the exact Arabic that went into
            # the notes.
            _own_en = {ar: en for ar, en in (data.get("chemical_note_pairs") or [])}
            _n = " | ".join(
                _own_en.get(part.strip()) or translate_boost_note(part.strip())
                for part in _n.split("|"))
        notes_parts.append(_n)
        notes_rendered = _n
    else:
        notes_rendered = ""
    clinical_notes = " | ".join(notes_parts) if notes_parts else _L("لا توجد ملاحظات", "No notes")
    uid = session.get("uid", 0)
    file_num = f"NX-{dt.datetime.now().year}-{uid:03d}"
    goal_labels = ({"weight_loss":"خطة تخسيس","muscle_gain":"خطة زيادة عضل","bulking":"خطة تضخيم","cutting":"خطة تنشيف","maintenance":"خطة مكتنز"}
                   if _pdf_ar else
                   {"weight_loss":"Weight Loss Plan","muscle_gain":"Muscle Gain Plan","bulking":"Bulking Plan","cutting":"Cutting Plan","maintenance":"Maintenance Plan"})
    plan_title = goal_labels.get(goal, _L("خطة غذائية", "Meal Plan"))
    pdf_days = []
    for d in plan:
        meals_html = []
        for meal_key in plan_info["meals"]:
            _labels = plan_info["meal_labels"] if _pdf_ar else (plan_info.get("meal_labels_en") or plan_info["meal_labels"])
            label = _labels.get(meal_key, meal_key)
            emoji = plan_info["meal_emojis"].get(meal_key, "-")
            meal_text = d.get(meal_key, "")
            if meal_text:
                meals_html.append({"label": label, "emoji": emoji, "text": _meal(meal_text),
                                   "key": meal_key})
        pdf_days.append({"name": d["day"] if _pdf_ar else ENGLISH_DAYS.get(d["day"], d["day"]),
                         "total_kcal": d["total_cal"], "total_p": d.get("total_p", 0),
                         "target_kcal": d.get("target_cal"), "zigzag_pct": d.get("zigzag_pct"),
                         "calc": d.get("calc"),
                         "meals": meals_html,
                         "breakfast": _meal(d.get("breakfast","")), "lunch": _meal(d.get("lunch","")),
                         "dinner": _meal(d.get("dinner","")), "snack": _meal(d.get("snack",""))})
    template_data = {
        'file_number': file_num, 'date': dt.date.today().strftime('%d/%m/%Y'),
        'plan_title': plan_title,
        'diet_plan_name': plan_info["name"] if _pdf_ar else (plan_info.get("name_en") or plan_info["name"]),
        'culture': _CULTURE_EN.get(data.get("culture"), data.get("culture", "-")) if not _pdf_ar else data.get("culture","مصري"),
        'client': {'name': (data.get('name') or '').strip(), 'age': data.get('age','-'),
            'gender': data.get('gender','-'), 'height': data.get('height','-'),
            'weight': data.get('weight','-'), 'bmi': data.get('bmi','-'),
            'body_fat': data.get('fat_pct','-'), 'tdee': data.get('tdee','-'),
            'target_kcal': data.get('goal_cal','-'), 'deficit': deficit},
        'conditions': symptoms if symptoms else [_L("لا توجد حالات مسجلة", "No conditions recorded")],
        'clinical_notes': clinical_notes,
        'allowed': allowed, 'forbidden': forbidden, 'days': pdf_days,
        'tips': {
            'water': ['كوب ماء دافئ + نصف ليمونة فور الاستيقاظ','8 أكواب ماء يومياً',
                      'كوب ماء قبل كل وجبة بـ 30 دقيقة','تجنب الماء البارد جداً']
                     if _pdf_ar else
                     ['A glass of warm water with half a lemon on waking',
                      '8 glasses of water a day',
                      'A glass of water 30 minutes before each meal',
                      'Avoid very cold water'],
            'habits': ['مضغ بطيء - الشبع بعد 20 دقيقة','لا تأكل أمام الشاشة',
                       'نوم 7-8 ساعات','تعرض للشمس يومياً']
                      if _pdf_ar else
                      ['Chew slowly -- fullness registers after 20 minutes',
                       'Do not eat in front of a screen',
                       'Sleep 7-8 hours', 'Get daily sun exposure'],
            'metabolism': ((['بروتين في كل وجبة','توابل آمنة: كركم + قرفة + زنجبيل',
                             'مشي 30 دقيقة بعد الغداء','قم وتحرك 5 دقائق كل ساعة']
                            if goal in ["weight_loss","maintenance"] else
                            ['بروتين في كل وجبة (1.6-2.2 جم/كجم)','كارب حول التمرين',
                             'تدريب مقاومة 4-5 مرات أسبوعياً','نوم 7-9 ساعات'])
                           if _pdf_ar else
                           (['Protein at every meal',
                             'Safe spices: turmeric, cinnamon, ginger',
                             'A 30-minute walk after lunch',
                             'Stand and move for 5 minutes every hour']
                            if goal in ["weight_loss","maintenance"] else
                            ['Protein at every meal (1.6-2.2 g/kg)',
                             'Carbs around training',
                             'Resistance training 4-5 times a week',
                             'Sleep 7-9 hours'])),
            'warnings': ['لا تخفض السعرات أكثر من المحدد','لو جعت: ماء أولاً ثم فاكهة',
                         'راجع مع أخصائي التغذية كل 4 أسابيع','أي أعراض غير عادية - راجع طبيبك']
                        if _pdf_ar else
                        ['Do not cut calories below the target',
                         'If hungry: water first, then fruit',
                         'Review with your dietitian every 4 weeks',
                         'Any unusual symptoms -- see your doctor'],
        },
        'clinic_name': 'NutraX Clinical Nutrition',
        'author': _L('إعداد د. محمد - أخصائي التغذية الإكلينيكية',
                     'Prepared by Dr. Mohamed - Clinical Dietitian'),
        'review_weeks': 4,
    }
    # ═══════ توليد PDF: صفحة واحدة، الأيام صفوف والوجبات أعمدة ═══════
    def _esc(s):
        return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))

    def _plain(s):
        """‏نص الوجبة من غير إيموجي.

        الوجبة متخزّنة بإيموجي عشان الشاشة، والشاشة مكان مناسب لها. الورقة
        اللي بتتسلّم للعميل لأ: ٤ إيموجي في الخانة × ٢٨ خانة = ١١٢ رسمة
        ملوّنة على ورقة واحدة، وهي أول حاجة العين بتشوفها قبل الأكل نفسه.
        الداتا مابتتغيّرش -- ده رسم الورقة بس.
        """
        out = _EMOJI_RX.sub("", str(s)).replace("  ", " ").strip()
        if _pdf_ar:
            # ‏"kcal" كلمة لاتينية جوّه سطر عربي، والترتيب الثنائي بيقلبها
            # مع الرقم اللي قبلها: "تفاح 300جم - 80 kcal" كانت بتتطبع
            # "نفاحة (300جمkcal 80 - )" على الورقة. صوّرت الـPDF وشفتها.
            # الكلمة العربية بتتخلص من المشكلة من أصلها.
            out = re.sub(r"(?<![a-zA-Z])kcal(?![a-zA-Z])", "سعرة", out)
        return out

    # ‏سعرات السناك مكتوبة في آخر النص ("تفاحة 260جم - 139 سعرة").
    # ‏الورقة بقت من غير أرقام، فالذيل ده بيتشال من المطبوع -- والرقم
    # ‏نفسه موجود في الداتا زي ما هو للأخصائي.
    _KCAL_TAIL = re.compile(
        r"\s*(?:[-\u2013\u2014]\s*\d+[\d\.]*\s*(?:kcal|سعرة|سعر)"
        r"|\(\s*\d+[\d\.]*\s*(?:kcal|سعرة|سعر)\s*\))\s*$")

    # ‏التحذيرات الإكلينيكية مابقتش تتطبع على ورقة العميل -- الورقة
    # بقت جدول وممنوع/مسموح وبس. وهي شغل الأخصائي أصلاً: "الدكتور
    # لازم يشوف الفرق ده **قبل** ما يسلّم الورقة". فبتتجمّع هنا
    # وبتتعرض في المعاينة.
    _notes_out = []

    def _note(kind, text):
        """‏ملاحظة للأخصائي. مختصرة: أول جملة، والباقي عند الطلب."""
        text = re.sub(r"<[^>]+>", " ", str(text or ""))
        text = re.sub(r"[*ℹ️⚠️💉🧒]", " ", text)
        text = re.sub(r"\s+", " ", text).strip()
        if not text:
            return
        short = re.split(r"(?<=[.。])\s+", text)[0].strip(" .")
        if len(short) > 150:
            short = short[:147].rstrip() + "…"
        _notes_out.append({"kind": kind, "short": short, "full": text})

    def _fmt_cell(text):
        if not text:
            return "-"
        # ‏٣٥ وجبة في القاعدة آخرها إيموجي لوحده ("... + 🍋"). الإيموجي
        # بيتشال من المطبوع، فكان بيفضل فاصل معلّق في آخر الخانة
        # ("سلطة كبيرة 200جم +"). الجزء اللي مافيهوش حرف ولا رقم
        # مابيتطبعش.
        # ‏٣٥ وجبة في القاعدة آخرها إيموجي لوحده ("... + 🍋"). لما
        # الإيموجي بيتشال من المطبوع بيفضل فاصل معلّق، و_plain بتسيبه
        # من غير مسافة بعده ("200جم +") فالقَطع على " + " مابيشوفوش.
        # فالقَطع بقى على أي "+" مهما كانت المسافات حواليه، والجزء
        # اللي مافيهوش حرف ولا رقم مابيتطبعش.
        parts = [p.strip() for p in
                 re.split(r"\s*\+\s*", _KCAL_TAIL.sub("", _plain(text)))
                 if re.search(r"[\w\u0600-\u06FF]", p or "")]
        out = []
        for p in parts:
            # ‏"افوكادو 1/2" اتطبعت "افوكادو 21/": الكسر وسط سطر عربي
            # بيتقلب في الـPDF. حرف الكسر الواحد (½) مابيتقلبش.
            for _frac, _glyph in (("1/2", "½"), ("1/4", "¼"), ("3/4", "¾"),
                                  ("1/3", "⅓"), ("2/3", "⅔")):
                p = re.sub(r"(?<![\d/])" + _frac + r"(?![\d/])", _glyph, p)
            p = _esc(p)
            # units appear in Arabic or English depending on the PDF language
            # ‏الأطول الأول، والوحدة لازم تخلص عند آخر حرف: "مل" كانت قبل
            # "ملعقة" فالخط العريض كان بيقف عند أول حرفين، وكل ملعقة على
            # الورقة المطبوعة طلعت "<b>1 مل</b>عقة".
            p = re.sub(r'(\d+[\.\d]*\s*(?:(?:ملعقة|ملاعق|شريحتين|قطعة|قطع|حبات|ثمرة|كوب|جم|مل'
                       r'|tbsp|slices?|piece|pcs?|cup|ml|g)(?![\u0600-\u06FFa-zA-Z]))?)',
                       r'<b>\1</b>', p, count=1)
            out.append(f'<span class="it">{p}</span>')
        return "".join(out)

    # ── سطر واحد على الورقة نفسها ──────────────────────────────────
    #
    # ‏الورقة بقت جدول وممنوع/مسموح وبس بطلب الدكتور، واللي اتشال راح
    # للمعاينة. بس حاجتين مالهمش مكان في المعاينة لوحدها، لأنهم بيقولوا
    # إن **الورقة اللي في إيدك مش اللي طلبتها**:
    #
    #   * برنامج اتشال عشان اللي قدامك طفل -- الدكتور اختار برنامج
    #     وخد غيره. لو ده في المعاينة بس، ممكن يسلّم ورقة وهو فاكر
    #     إنها البرنامج.
    #   * برنامج بيناقض الهدف المختار (نمو + تخسيس). كان في المعاينة،
    #     والورقة اللي بتوصل البيت كانت بتقول "عجز سعري" على برنامج
    #     أرضيته ١٥٠٠ سعرة -- فالأهل يقروا حاجة والجدول يقول غيرها.
    #
    # ‏سطر واحد، وبيظهر لما يكون فيه سبب بس. الورقة العادية زي ما هي.
    _alerts = []
    if data.get("kid_program_swap"):
        # ‏الصياغة بتقول **السبب**، مش حكم عام. أول نسخة كانت "مش مناسب
        # لسن النمو" -- وده بيتقرا غلط على برنامج اسمه "أطفال (نمو)".
        # السبب الحقيقي واحد في الـ11: الحصص بتتظبط على رقم السعرات،
        # مافيش حاجة فيهم بتبص على سن الطفل.
        _alerts.append(_L(
            "«%s» حصصه بتتظبط بالسعرات مش بسن الطفل — الجدول ده "
            "جداول الأطفال." % _esc(data["kid_program_swap"]),
            "\u201c%s\u201d scales its portions by calories, not by the "
            "child\u2019s age \u2014 this table is the child plan."
            % _esc(data.get("kid_program_swap_en")
                   or data["kid_program_swap"])))
    for _w in (data.get("program_warnings") or []):
        _txt = _w.get("reason") if _pdf_ar else (_w.get("reason_en")
                                                or _w.get("reason"))
        if _txt:
            _alerts.append(_esc(re.sub(r"\s+", " ", str(_txt)).strip()))
    # Calorie basis on the sheet itself (the PDF is what the client keeps): which
    # days are label estimates and which computed days miss the day's target.
    _est, _unmet, _pshort = [], [], []
    for _d in plan:
        _c = _d.get("calc") or {}
        _nm = _d["day"] if _pdf_ar else ENGLISH_DAYS.get(_d["day"], _d["day"])
        if _c.get("basis") != "items":
            _est.append(_nm)
        elif _c.get("target_met") is False:
            _g = _c.get("target_gap_pct")
            _unmet.append("%s %+.0f%%" % (_nm, _g) if _g is not None else _nm)
        if _c.get("protein_in_band") is False or _c.get("protein_short"):
            _pshort.append(_nm)
    _basis_lines = []
    if _est:
        _basis_lines.append(_esc(_L("السعرات تقديرية (من الوصف وليست محسوبة بالجرامات) في: ",
                               "Calories are estimates (from the description, not summed from grams) on: ")
                            + "، ".join(_est) if _pdf_ar else
                            "Calories are estimates (from the description, not summed from grams) on: "
                            + ", ".join(_est)))
    if _unmet:
        _basis_lines.append(_esc(_L("أيام خارج هدف السعرات بأكثر من 5%: ",
                               "Days more than 5% off the calorie target: ") + ", ".join(_unmet)))
    if _pshort:
        _basis_lines.append(_esc(_L("البروتين أقل من هدف اليوم في: ",
                               "Protein below the day's target on: ") + ", ".join(_pshort)))
    # Calorie-basis notes always go to the specialist preview (sheet_notes). They are
    # printed on the client sheet only when NX_PDF_BASIS_FOOTNOTE=1: the sheet rule
    # recorded in the repo (commits d7a472c, 7f91284) says printed sheet = table +
    # allowed/forbidden only. Unresolved: see docs/defect-ledger.md section 4.
    for _bl in _basis_lines:
        _notes_out.append({"kind": "basis", "short": re.sub(r"<[^>]+>", "", _bl)[:150],
                           "full": re.sub(r"<[^>]+>", "", _bl)})
    if os.environ.get("NX_PDF_BASIS_FOOTNOTE") == "1":
        _alerts.extend(_basis_lines)
    _alert_html = ""
    if _alerts:
        _alert_html = ('<div class="alert">%s</div>'
                       % "<br>".join(_alerts[:5]))

    td = template_data
    cl = td['client']
    pdays = td['days']
    # ‏هوية العيادة (اسمها، رقم الملف، التوقيع) مابقتش على الورقة
    # خالص -- تحت عند بناء الـbody فيه الحكاية كلها.
    # أعمدة الوجبات (من أول يوم - تنفع لأي نظام)
    columns = [m['label'] for m in pdays[0]['meals']] if pdays else []
    _col_keys = [m.get('key', '') for m in pdays[0]['meals']] if pdays else []
    # ‏عَرضية دايماً. كانت بتتقرر من عدد الأعمدة (عرضية لو ٥ أو أكتر،
    # وإلا طولية)، بس ورقة الشركة عَرضية -- والشكل بقى عليها، فالاتجاه
    # بقى واحد. ولا أقل عدد أعمدة (يوم + وجبتين + سعرات + بروتين = ٥)
    # بيضيق في العَرضية.
    orientation = "landscape"

    # رأس الجدول
    _zz = data.get("zigzag") or None
    # ‏الورقة اللي بتتسلّم = اليوم والأكل وبس. الأرقام (هدف اليوم،
    # السعرات، البروتين) شغل الأخصائي مش شغل العميل، وبتظهرله في
    # المعاينة قبل التسليم.
    head_cells = f'<th class="dcol">{_L("اليوم", "Day")}</th>'
    # ‏عمود السناك أضيق: صنف أو اتنين في سطر، والغدا والعشا جنبه كانوا
    # بيلفّوا على أربع سطور في نفس العرض.
    for c, _k in zip(columns, _col_keys):
        _cls = ' class="scol"' if _k in ("snack", "snack1", "snack2") else ''
        head_cells += f'<th{_cls}>{_esc(c)}</th>'

    # ‏النسخة اللي من غير اسم العيادة = ورقة IR Formula 1 (الدكتور، ١٢
    # ديسمبر): خانة ركن "الوجبة / اليوم" بخط مايل، الأيام بالترتيب
    # ("اليوم الاول")، وكل صنف نقطة. العربي بس -- الورقة عربي.
    _ir = bool(clean) and _pdf_ar
    _IR_DAYS = ("اليوم الاول", "اليوم الثانى", "اليوم الثالث", "اليوم الرابع",
                "اليوم الخامس", "اليوم السادس", "اليوم السابع")
    if _ir:
        # ‏الدكتور (١٣ ديسمبر): "السناك بعد الفطار" زي الورقة -- الافطار،
        # وجبة خفيفة، الغداء، العشاء. النظام الوحيد اللي السناك فيه آخر
        # عمود هو (فطار، غدا، عشا، سناك)، فبيتنقل بعد الفطار. والأسامي
        # أسامي الورقة. الأنظمة التانية ترتيبها مكتوب بالقصد (رمضان،
        # التمرين) فمابتتلمسش.
        if ("breakfast" in _col_keys and _col_keys[-1:] == ["snack"]):
            _bi = _col_keys.index("breakfast") + 1
            columns = columns[:_bi] + columns[-1:] + columns[_bi:-1]
            _col_keys = _col_keys[:_bi] + ["snack"] + _col_keys[_bi:-1]
        _IR_NAMES = {"breakfast": "الافطار", "snack": "وجبة خفيفة",
                     "lunch": "الغداء", "dinner": "العشاء"}
        head_cells = ('<th class="dcol corner"><span class="c-meal">الوجبة</span>'
                      '<span class="c-day">اليوم</span></th>')
        for c, _k in zip(columns, _col_keys):
            head_cells += f'<th>{_esc(_IR_NAMES.get(_k, c))}</th>'

    # صفوف الأيام
    body_rows = ""
    _sum_cal = 0
    _sum_p = 0
    for _i, d in enumerate(pdays):
        _dname = (_IR_DAYS[_i] if _ir and len(pdays) == 7 else d["name"])
        cells = f'<td class="dcell">{_esc(_dname)}</td>'
        by_label = {m['label']: m['text'] for m in d['meals']}
        for c in columns:
            _cell = _fmt_cell(by_label.get(c, "-"))
            if _ir and '<span class="it">' in _cell:
                _cell = '<ul class="bl">%s</ul>' % re.sub(
                    r'<span class="it">(.*?)</span>', r'<li>\1</li>', _cell)
            cells += f'<td>{_cell}</td>'
        body_rows += f'<tr>{cells}</tr>'
        _sum_cal += d.get("total_kcal", 0) or 0
        _sum_p += d.get("total_p", 0) or 0

    _n = max(len(pdays), 1)
    _avg_cal = round(_sum_cal / _n)
    _avg_p = round(_sum_p / _n)

    # ── المتابعة ── كانت سطر على ورقة العميل. الورقة بقت جدول
    # وممنوع/مسموح وبس، والمقارنة دي شغل الأخصائي فبقت ملاحظة عنده.
    _fu = data.get("followup") or None
    if _fu:
        _dir = _L("نزل", "down") if _fu["delta"] < 0 else (
            _L("زاد", "up") if _fu["delta"] > 0 else _L("ثابت", "unchanged"))
        _amount = f" {abs(_fu['delta'])} {_L('كجم', 'kg')}" if _fu["delta"] else ""
        _rate = (f" ({_fu['rate']} {_L('كجم/أسبوع', 'kg/wk')})") if _fu["rate"] else ""
        _note("info", "%s %s: %s %s %s %s%s %s %s %s%s." % (
            _L("متابعة رقم", "Follow-up"), data.get("visit_no", 2),
            _L("الوزن", "weight"), _fu["old_weight"], "←", _fu["new_weight"],
            _L(" كجم", " kg"), _dir, _amount, _fu["days"], _L(" يوم", " days")))

    # سطر التدوير جنب السعرات المستهدفة، ومعاه المدى عشان القارئ يفهم إن اليوم بيتغيّر
    if _zz:
        # ‏اسم النمط نفسه بيبدأ بكلمة "تدوير" ("تدوير كلاسيكي (±٢٠٪)")،
        # فالبادئة كانت بتطبع "تدوير تدوير كلاسيكي" على الورقة.
        _zz_meta = (f" — {_esc(_zz['mode_ar'] if _pdf_ar else _zz['mode_en'])} "
                    f"({_zz['low']}–{_zz['high']} {_L('سعرة', 'kcal')})")
    else:
        _zz_meta = ""

    def _g(x):
        return x if _pdf_ar else translate_guidance(x)

    # clinical_notes كانت بتتحسب وتتبعت للقالب وماحدش بيعرضها، فالتحذيرات
    # (الأيام تحت الحد الآمن، تنبيهات الحالات، حساسية العميل) كانت توصل
    # للأخصائي في المعاينة وبس، والعميل ياخد الجدول من غيرها. صف كامل مش
    # عمود جوه .foot لأن النصوص دي جُمل مش عناصر قصيرة.
    _notes_items = [n.strip() for n in notes_rendered.split("|") if n.strip()]
    for _n in _notes_items:
        _note("warn" if _n.lstrip().startswith("⚠") else "info", _n)

    allowed_html = "".join(f"<li>{_esc(_plain(_g(x)))}</li>" for x in td['allowed'][:5])
    forbidden_html = "".join(f"<li>{_esc(_plain(_g(x)))}</li>" for x in td['forbidden'][:5])

    # حساب الماكروز: بروتين بالوزن، دهون % من السعرات، الكارب الباقي
    PROTEIN_FACTORS = {"sedentary": 1.0, "light": 1.3, "regular": 1.6, "athlete": 2.0}
    ACTIVITY_LABELS = ({"sedentary": "قليل الحركة", "light": "نشاط خفيف",
                        "regular": "تمارين منتظمة / تخسيس", "athlete": "رياضي / بناء عضل"}
                       if _pdf_ar else
                       {"sedentary": "Sedentary", "light": "Lightly active",
                        "regular": "Trains regularly / weight loss",
                        "athlete": "Athlete / muscle building"})
    _act = (data.get("activity_level") or "regular")
    try:
        _ppk = float(data.get("protein_per_kg") or PROTEIN_FACTORS.get(_act, 1.6))
    except Exception:
        _ppk = PROTEIN_FACTORS.get(_act, 1.6)
    # ‏نفس دالة المحرك بالظبط -- مش حساب تاني
    try:
        import protein_need as _pn_sheet
        _ppk, _ppk_raised = _pn_sheet.rate_with_meds(_ppk, symptoms,
                                                     data.get("age"))
    except Exception:
        _ppk_raised = False
    try:
        _fatp = float(data.get("fat_pct_cal") or 30)
    except Exception:
        _fatp = 30
    try:
        _w = float(data.get("weight") or 0)
    except Exception:
        _w = 0
    try:
        _kcal = float(data.get("goal_cal") or 0)
    except Exception:
        _kcal = 0
    _act_label = ACTIVITY_LABELS.get(_act, _L("تمارين منتظمة / تخسيس",
                                              "Trains regularly / weight loss"))
    # ‏الورقة اللي بتتسلّم: **الجدول ومسموح/ممنوع وبس**.
    #
    # ‏الدكتور قالها على مرحلتين. الأولى: "مفهوش أي إضافات غير إيه
    # الممنوع والمسموح بالنسبة للحالة فقط" -- فاتشال سطر البيانات
    # وأعمدة الأرقام والملخص والماء والتحذيرات. والتانية: "شيل كل
    # حاجة ما عدا اللي قلته" -- فاتشال كمان الهيدر (اسم العيادة،
    # عنوان الخطة، رقم الملف، التاريخ)، سطر الاسم، وسطر التوقيع.
    #
    # ‏قلتله إن ورقة إكلينيكية من غير تاريخ ولا اسم مُعِد صعب تتتبع،
    # وقال كمّل. وكلهم بيرجعوا بسطر لو غيّر رأيه.
    # ‏الـBMI رقم على ورقة العميل، ومن ٣٠ وفوق الرقم لوحده بيتقرا
    # كتشخيص. ولجنة Lancet (٢٠٢٥، +٧٥ منظمة طبية) بتقول إنه مش
    # تشخيص: السمنة بتتقسم لعامل خطر ومرض قائم بذاته، والفرق مش في
    # الرقم -- في إن الدهون بقت مأثرة على عضو ولا لسه. والتقييم ده
    # في لوحة "اشرح الفحص"، مش على ورقة العميل.
    macro_meta = ""
    if _w > 0 and _kcal > 0:
        # ‏نفس الحساب اللي المحرّك بيبني بيه، مش حساب تاني. كان
        # round(_w * _ppk) هنا و protein_need في المحرّك، فالورقة
        # تطبع ١٤١ لنورة والجدول متبني على ٥٠ -- الورقة بتناقض
        # الأكل اللي جوّاها.
        _pg = _protein_target(data, _w, _ppk)
        # ‏لطفل الورقة بتقول نطاق مش رقم: التوصية أرضية والـAMDR سقف.
        # ‏الدكتور كان شايف "٥٠ جم" وتحتيها جدول بيدي ١١٦، فيفتكرها
        # غلطة. هي مش غلطة -- هي رقمين مختلفين: أقل كمية مطلوبة،
        # وأكتر كمية مقبولة.
        _p_range = ""
        try:
            import protein_need as _pn_meta
            _bnd = _pn_meta.band(_w, data.get("height"), data.get("age"),
                                 _ppk, _kcal)
            if _bnd:
                _p_range = (" &mdash; %s %d-%d"
                            % (_L("النطاق المقبول", "accepted range"),
                               _bnd[0], _bnd[1]))
        except Exception:
            _p_range = ""
        _fg = round(_kcal * _fatp / 100 / 9)
        _cc = _kcal - (_pg * 4) - (_fg * 9)
        _cg = round(max(_cc, 0) / 4)
        # ── كارب ودهون: مُقدّرين، إلا لما الأكل يعرف أرقامه ──────────
        #
        # ‏الرقمين فوق محسوبين من **الهدف**: السعرات × النسبة ÷ ٩
        # للدهون والباقي كارب. وده تقدير، عشان وجبات القاعدة العادية
        # أرقامها مكتوبة بالإيد وفيها سعرات وبروتين بس -- قِسْت
        # استخراج الباقي من نص الوجبة وطلع ٧ وجبات من ٥٩٧ أصنافها
        # كلها بجرامات مكتوبة.
        #
        # ‏جداول الأطفال مكتوبة كـ(صنف، جرامات) وماكروزها محسوبة، فكل
        # يوم بيعرف كاربه ودهونه فعلاً. ولما السبع أيام كلهم يعرفوا،
        # الورقة بتقول الرقم من الأكل وتشيل كلمة "مُقدّر".
        _cf_days = [d for d in (plan or [])
                    if d.get("total_c") is not None
                    and d.get("total_f") is not None]
        if plan and len(_cf_days) == len(plan):
            _n_cf = len(_cf_days)
            _fg_real = int(round(sum(d["total_f"] for d in _cf_days) / _n_cf))
            _cg_real = int(round(sum(d["total_c"] for d in _cf_days) / _n_cf))
            _cal_real = (sum(d.get("total_cal") or 0 for d in _cf_days)
                         / float(_n_cf)) or 1
            _fp_real = int(round(_fg_real * 9 / _cal_real * 100))
            _macro_cf = (
                f'<span><b>{_L("دهون (من الأكل)", "Fat (from the food)")}:</b> '
                f'{_esc(_fg_real)} {_L("جم", "g")} ({_fp_real}%)</span>'
                f'<span><b>{_L("كارب (من الأكل)", "Carbs (from the food)")}:</b> '
                f'{_esc(_cg_real)} {_L("جم", "g")}</span>')
        else:
            _macro_cf = (
                f'<span><b>{_L("دهون (مُقدّرة)", "Fat (estimated)")}:</b> '
                f'{_esc(_fg)} {_L("جم", "g")} ({int(_fatp)}%)</span>'
                f'<span><b>{_L("كارب (مُقدّر)", "Carbs (estimated)")}:</b> '
                f'{_esc(_cg)} {_L("جم", "g")}</span>')
        macro_meta = (
            f'<span><b>{_L("مستوى النشاط", "Activity level")}:</b> {_esc(_act_label)}</span>'
            f'<span><b>{_L("بروتين مستهدف", "Protein target")}:</b> {_esc(_pg)} {_L("جم", "g")} ({_ppk} {_L("جم/كجم", "g/kg")}){_p_range}</span>'
            # ‏"مُقدّر": الرقمين دول محسوبين من **الهدف** مش من الأكل --
            # السعرات × النسبة ÷ ٩ للدهون، والباقي كارب. قِسْت إمكانية
            # حسابهم من مكوّنات الوجبات (meal_macros) والنتيجة إن ٧
            # وجبات بس من ٥٩٧ أصنافها كلها بجرامات مكتوبة. فلحد ما
            # الوجبات نفسها تحمل أرقامها، الورقة بتقول إنهم تقدير بدل
            # ما تقدّمهم كأنهم الأكل.
            f'{_macro_cf}'
        )
        # ── سكري النوع الأول: توزيع الكارب على عدد الوجبات لعدّ الكارب، وحساب ICR/CF لو الجرعة اليومية متوفرة ──
        _is_t1d = any(("النوع الاول" in s or "النوع الأول" in s or "type 1" in s.lower()) for s in (symptoms or []))
        if _is_t1d:
            _meal_count = max(len(plan_info.get("meals", []) or []), 1)
            _carb_per_meal = round(_cg / _meal_count)
            macro_meta += (
                f'<span><b>{_L("كارب/وجبة (نوع 1)", "Carbs per meal (type 1)")}:</b> '
                f'~{_esc(_carb_per_meal)} {_L("جم", "g")} × {_meal_count} {_L("وجبات", "meals")}</span>'
            )
            try:
                _tdd = float(data.get("insulin_tdd") or 0)
            except (TypeError, ValueError):
                _tdd = 0
            if _tdd > 0:
                _icr = round(500 / _tdd, 1)
                _cf = round(1800 / _tdd)
                macro_meta += (
                    f'<span><b>{_L("نسبة الأنسولين للكارب", "Insulin-to-carb ratio")} (500 Rule):</b> '
                    f'1 {_L("وحدة", "unit")} / {_esc(_icr)} {_L("جم كارب", "g carbs")}</span>'
                    f'<span><b>{_L("معامل التصحيح", "Correction factor")} (1800 Rule):</b> '
                    f'1 {_L("وحدة تخفّض", "unit lowers")} ~{_esc(_cf)} {_L("مجم/دل", "mg/dL")}</span>'
                    f'<span style="font-size:11px;color:#991b1b">'
                    f'{_L("دي قواعد بداية تقديرية معيارية — لازم تأكيد وضبط من طبيب الغدد الصماء حسب استجابة المريض الفعلية", "These are standard estimated starting rules -- they must be confirmed and adjusted by an endocrinologist against the patient s actual response")}</span>'
                )
            else:
                macro_meta += (
                    f'<span style="font-size:11px;color:#991b1b">'
                    f'{_L("نسبة الأنسولين للكارب ومعامل التصحيح: محتاجين إجمالي جرعة الأنسولين اليومية من الطبيب — لسه متدخلش", "Insulin-to-carb ratio and correction factor need the total daily insulin dose from the doctor -- not entered yet")}</span>'
                )

    # ‏سطر الماكروز كان فوق الجدول على ورقة العميل. بقى ملاحظة عند
    # الأخصائي -- هو اللي محتاج يعرف الهدف، مش العميل.
    if macro_meta:
        _note("info", macro_meta)

    _tcal = int(_kcal) if _kcal > 0 else None
    _tp = _protein_target(data, _w, _ppk) if _w > 0 else None
    # ── شكل ورقة الشركة. على **كل** نسخة، مش النضيفة بس ──
    #
    # ‏الدكتور بعت ورقة الشركة (IR Formula) وقال الأول: عايزه زيها في
    # الشكل لما أسلّمه للناس اللي متابعة معايا. فحطّيته على النسخة اللي
    # بتتسلّم بره العيادة بس. وبعدها قال: «الورقة اللي بعتها دي هي اللي
    # بديها للعميل -- طبّق عليها شكل كل جدول». فالشكل بقى على الاتنين:
    # اللي عليها اسم العيادة واللي من غيره. الفرق بينهم هوية، مش رسم.
    #
    # ‏والأرقام دي مقيسة من الـdocx نفسها، مش مقرّبة بالعين:
    #
    #   الأعمدة    ٧٤٥ / ٢٦٢٣ / ٤٤٢٥ / ٢٩٧٠ twip  =  ٧٪ / ٢٤٪ / ٤١٪ / ٢٨٪
    #   الإطار     TableGrid: single sz=4  =  نص بوينت أسود على كل خانة
    #   الرأس      خلفية F2F2F2، Calibri غامق ١٦pt، في النص
    #   عمود اليوم خلفية F2F2F2، غامق ١٢pt، في نص الخانة طولاً وعرضاً
    #   الخانات    بيضاء، النص في النص، غامق ١٢pt، كل صنف في سطر
    #   الصفحة     عَرضية
    #
    # ‏حاجة واحدة في ورقة الشركة مش منقولة: عمود اليوم عندها **مكتوب
    # طولاً** (textDirection=tbRl). جرّبت الطريقتين في WeasyPrint:
    # writing-mode بيتجاهله خالص، وtransform:rotate جوّه خانة بيطلّع
    # الحروف مركّبة على بعضها (صوّرت الناتج وشفته). فعمود اليوم أفقي
    # وعريض شوية عشان يتقرا -- باقي الشكل زي الورقة.
    #
    # ‏وجملة التنبيه اللي تحت ورقة الشركة **مش منقولة بالقصد**: هي
    # بتقول "مخصصة للأشخاص الأصحاء فقط"، وورقة الدكتور دي بتتبني على
    # حالات مرضية. نفس الجملة على ورقة فيها كلام إكلينيكي بتكدّب نفسها.
    _company_css = """
@page { margin: 9mm 11mm; }
body { color:#000; font-size:10.5px; }
table { border-collapse:collapse; }
/* ‏الخط كان ٩.٥ والجدول واخد نص الصفحة والنص التاني فاضي -- صاحب
   المشروع: "عايز الجدول واخد الورقة كاملة ويكون الكلام مش مضغوط".
   فالخط بقى ١٣ والجدول بيتمد لآخر الورقة (body > table تحت). */
th, td { border:0.5pt solid #000 !important; padding:6px 5px !important;
         text-align:center !important; vertical-align:middle !important;
         font-weight:700 !important; font-size:13px !important;
         line-height:1.55 !important; }
th { background:#F2F2F2 !important; color:#000 !important;
     font-size:15px !important; letter-spacing:0 !important;
     padding:7px 4px !important; }
td { background:#fff !important; }
tr:nth-child(even) td { background:#fff !important; }
td.dcell { background:#F2F2F2 !important; font-size:14px !important; }
.dcol { width:64px; }
.scol { width:15%; }
td .it { display:block; padding:0; }
td b { font-weight:700; }
/* ‏عمود اليوم: أسماء الأيام بالإنجليزي أطول من العربي، فكانت
   بتتقطّع نص كلمة ("Wednes/day"، "Saturda/y"). نفس علاج الأعمدة
   الرقمية: إلغاء كسر الكلمة، وعرض أوسع في النسخة الإنجليزية. */
td.dcell { white-space:normal !important; word-wrap:normal !important;
           overflow-wrap:normal !important; }
/* ‏المسموح والممنوع كانوا بيزحّفوا لصفحة تانية لوحدهم -- صفحة كاملة
   للستّتين، والعميل بياخد ورقتين. ورقة الشركة ورقة واحدة، فالمساحات
   هنا مضغوطة عشان الكل يدخل في الأولى. */
.foot { margin-top:8px !important; gap:14px !important; font-size:10px !important; }
.foot .fbox { border-top:0.5pt solid #000; padding-top:5px; }
.foot .fbox h4 { font-size:11px !important; color:#000 !important;
                 margin-bottom:3px !important; }
.foot .fbox li { margin-bottom:0 !important; }
"""

    # ── الجدول لازم يدخل في ورقة واحدة ─────────────────────────────
    #
    # ‏ورقة الشركة ورقة واحدة، والخانة بتكتب كل صنف في سطر لوحده.
    # ‏وجبات الأطفال أصنافها أكتر (مصدر الدهن صنف زيادة في كل طبق)،
    # فالجدول طال سبع سطور وزحّف الملاحظات لصفحة تانية فيها فقرة
    # وتوقيع -- وقِسْتها: ٤ من ٧ أوراق أطفال طلعت ورقتين.
    #
    # ‏والضغط مش ثابت: sheet_html بتجرّب درجات الخط (SHEET_TIERS) وبتقف
    # عند أكبر واحدة الورقة فيها صفحة واحدة -- بتتقاس على الناتج
    # المطبوع نفسه، مش بتتخمّن من عدد الأصناف.
    if not _pdf_ar:
        _company_css += """
.dcol { width:92px; }
"""

    # ── الورقة ما تقولش رقم والأكل يدي غيره ──
    #
    # ‏سطر الماكروز فوق **وصفة**: وزن العميل × جرام/كجم. والأكل بيدي
    # حاجة تانية، وقِسْتها قبل الإصلاح: أنثى ٩٥ كجم هدفها ١٥٢ جم كان
    # أسبوعها بين ٧٨ و١٤٤. الزيادة في protein_fix قرّبت المسافة، بس
    # مش دايماً بتسدّها (حصة الزيادة لها حد، والنشوية اللي بنقطع منها
    # لها حد).
    #
    # ‏فالورقة بقت بتقول الاتنين: المستهدف، والفعلي، والفرق لو كبير.
    # الدكتور لازم يشوف الفرق ده قبل ما يسلّم الورقة -- مش يكتشفه من
    # عميل مابينزلش.
    # ‏التحذير بيضرب على حاجتين **إكلينيكيتين**، مش على نسبة مئوية:
    #
    #   ١) المتوسط الأسبوعي بعيد عن المستهدف. البروتين بيتحسب على
    #      الأسبوع مش على اليوم، فده الرقم اللي بيحكم على الخطة.
    #
    #   ٢) فيه يوم تحت أرضية الجرام/كجم. ده اللي بيحمي الكتلة العضلية
    #      في العجز، وقبل الإصلاح أنثى ٩٥ كجم نزلت ٠.٨٢ جم/كجم.
    #
    # ‏أول نسخة كانت بتضرب كمان على "أي يوم بعيد ٢٠٪ في أي اتجاه"،
    # والشرط ده كان بيضرب على ورقة متوسطها مظبوط بسبب يوم **زايد**
    # بروتين -- وزيادة البروتين في يوم مش مشكلة. فكان بيطلّع تحذير
    # على ورقة سليمة، والاختبار بقى متقلقل (فشل ٣ مرات من ١٠).
    # ‏سطر حساب البروتين لو اتغيّر عن "وزن × جرام/كجم" (طفل). لازم
    # يبان: الدكتور شايف "بروتين مستهدف ٥٠ جم" لطفلة ١٠٨ كجم، ولازم
    # يعرف الرقم جه منين.
    if (data.get("protein_basis") or {}).get("why"):
        try:
            import protein_need
            # ‏_ppk هو الرقم اللي المحرك بنى بيه فعلاً (فيه أرضية
            # الإبرة). قبل كده كان بياخد data["protein_per_kg"] الخام
            # لو موجود، فالسطر كان يقول رقم والجدول متبني على غيره.
            _bn = protein_need.note(data.get("age"), data.get("height"),
                                    data.get("weight"), _ppk,
                                    is_ar=_pdf_ar,
                                    fat_pct=data.get("fat_pct"),
                                    protect_lean=bool(_ppk_raised))
        except Exception:
            _bn = None
        if _bn:
            _note("info", _bn.replace("**", ""))

    # ‏سطر الكلى: الجرام/كجم اتحسب على المرحلة مش على الفورم، والدكتور لازم يعرف ليه.
    try:
        import protein_need as _pn_kid
        _kn = _pn_kid.kidney_note(data.get("protein_per_kg") or PROTEIN_FACTORS.get(_act, 1.6),
                                  symptoms, data.get("age"), _w, is_ar=_pdf_ar)
    except Exception:
        _kn = None
    if _kn:
        _note("info", _kn)

    # ‏سطر الإبرة: الجرام/كجم اترفع، والدكتور لازم يعرف ليه.
    if _ppk_raised:
        try:
            import protein_need as _pn_note
            _gn = _pn_note.glp1_note(
                data.get("protein_per_kg")
                or PROTEIN_FACTORS.get(_act, 1.6),
                symptoms, data.get("age"), _w, is_ar=_pdf_ar)
        except Exception:
            _gn = None
        if _gn:
            _note("info", _gn)

    # ‏نحافة + عجز = تناقض. والـBMI بيقوله من غير ما حد يعلّم.
    #
    # ‏الحالة دي بتحصل بالغلط: الدكتور بيفتح خطة قديمة لعميل تاني،
    # أو بيسيب الهدف على "تخسيس" وهو الافتراضي، والعميل أصلاً نحيف.
    # الورقة بتطلع صح شكلاً وغلط في اتجاهها كله.
    try:
        _bmi_v = float(data.get("bmi") or 0)
        if not _bmi_v:
            _h_m = float(data.get("height") or 0) / 100.0
            _w_v = float(data.get("weight") or 0)
            _bmi_v = _w_v / (_h_m * _h_m) if (_h_m > 0 and _w_v > 0) else 0
    except (TypeError, ValueError, ZeroDivisionError):
        _bmi_v = 0
    _thin_flag = "نحافة" in (symptoms or [])
    _thin_bmi = 0 < _bmi_v < 18.5
    if (_thin_flag or _thin_bmi) and _gap > 0:
        _why_thin = (_L("مكتوب عليه نحافة", "underweight is ticked")
                     if _thin_flag else
                     _L("الـBMI %.1f (تحت ١٨.٥)" % _bmi_v,
                        "BMI is %.1f (under 18.5)" % _bmi_v))
        _note("warn", _L(
            "%s والخطة فيها **عجز** %d سعرة. راجع الهدف -- دي خطة بتنزّل "
            "وزن لحد محتاج يزوّد." % (_why_thin, round(_gap)),
            "%s and the plan carries a %d kcal **deficit**. Check the goal - "
            "this plan takes weight off someone who needs to put it on."
            % (_why_thin, round(_gap))))
    elif _thin_bmi and not _thin_flag:
        _note("info", _L(
            "الـBMI %.1f (تحت ١٨.٥). لو دي نحافة فعلاً، علّم عليها عشان "
            "الخطة تقدّم الأكل الكثيف -- وأول خطوة استبعاد سبب طبي."
            % _bmi_v,
            "BMI is %.1f (under 18.5). If this is genuine underweight, tick "
            "it so the plan favours energy-dense food - and rule out a "
            "medical cause first." % _bmi_v))

    # ═══ العجز: قد إيه، ومعناه إيه بالكيلو ══════════════════════════
    #
    # ‏الدكتور بيكتب هدف السعرات بإيده، والرقم لوحده مابيقولش حاجة:
    # ناقص ٥٠٠ على حرق ٣٠٠٠ = ١٧٪ (مظبوط)، ونفس الـ٥٠٠ على حرق ١٨٠٠
    # = ٢٨٪ (قاسي). فالنسبة هي اللي بتتقاس، مش الفرق.
    #
    # ‏والتاني: العجز ده معناه إيه بالكيلو في الأسبوع. ٧٧٠٠ سعرة ≈ كيلو
    # دهون، والمعدل الآمن ٠.٥-١٪ من وزن الجسم في الأسبوع. أسرع من كده
    # معناه إن جزء من النازل عضل -- ودي حاجة مابتبانش في الميزان، وبتتكشف
    # بعد شهرين لما الحرق يكون نزل.
    #
    # ‏الاتنين **ملاحظة مش منع**: الدكتور ممكن يكون عارف وقاصد.
    try:
        _tdee_v = float(data.get("tdee") or 0)
        _w_gap = float(data.get("weight") or 0)
    except (TypeError, ValueError):
        _tdee_v = _w_gap = 0
    if _gap > 0 and _tdee_v > 0:
        _pct = _gap / _tdee_v * 100.0
        _kg_wk = _gap * 7 / 7700.0
        _pct_wk = (_kg_wk / _w_gap * 100.0) if _w_gap > 0 else 0
        _deep = _pct > 25
        _fast = _pct_wk > 1.0
        if _deep or _fast:
            _bits_ar = []
            _bits_en = []
            if _deep:
                _bits_ar.append("العجز %d%% من الحرق (المعتاد ١٥-٢٠%%)" % round(_pct))
                _bits_en.append("the deficit is %d%% of TDEE (usual range 15-20%%)"
                                % round(_pct))
            if _fast:
                _bits_ar.append("والمتوقع %.1f كجم في الأسبوع = %.1f%% من وزنه "
                                "(الآمن ٠.٥-١%%)" % (_kg_wk, _pct_wk))
                _bits_en.append("and the expected loss is %.1f kg a week = %.1f%% "
                                "of body weight (safe range 0.5-1%%)"
                                % (_kg_wk, _pct_wk))
            _note("warn", _L(
                "%s. أسرع من كده معناه إن جزء من النازل عضل، وده مابيبانش "
                "في الميزان." % "، ".join(_bits_ar),
                "%s. Faster than that means part of the loss is muscle, and "
                "the scale does not show it." % ", ".join(_bits_en)))
        else:
            _note("info", _L(
                "العجز %d%% من الحرق، والمتوقع %.1f كجم في الأسبوع."
                % (round(_pct), _kg_wk),
                "The deficit is %d%% of TDEE; expected loss %.1f kg a week."
                % (round(_pct), _kg_wk)))

    # ‏خطة زيادة بنمط تدوير بتاع عجز: أيام بتنزل تحت الحرق.
    #
    # ‏كل الأنماط المعتادة مبنية على خطة تخسيس -- بتنزّل أيام بـ١٥-٣٠٪.
    # على خطة زيادة ده معناه يوم (أو يومين) **تحت الحرق**، يعني يوم مش
    # بيزوّد أصلاً. والمجموع الأسبوعي بيفضل صح على الورق، والنتيجة لأ.
    try:
        _zz_obj = data.get("zigzag") or {}
        _zz_low = float(_zz_obj.get("low") or 0)
    except (TypeError, ValueError):
        _zz_low = 0
    if _gap < 0 and _zz_low and _tdee_v and _zz_low < _tdee_v:
        _note("warn", _L(
            "خطة زيادة، وأقل يوم في التدوير %d سعرة -- تحت حرقه (%d). "
            "اليوم ده مش بيزوّد. استخدم نمط \"تدوير الزيادة\" أو سيبه "
            "على بدون تدوير." % (round(_zz_low), round(_tdee_v)),
            "This is a gain plan and the lowest cycling day is %d kcal - "
            "below maintenance (%d). That day adds nothing. Use the gain "
            "cycling pattern, or turn cycling off."
            % (round(_zz_low), round(_tdee_v))))

    # ‏تدوير الكارب لغير الرياضي: متاح، ومعاه السبب.
    #
    # ‏مبرّر التدوير هو **استهلاك الجليكوجين** في التمرين -- وده موجود
    # عند عدّاء بيتمرن ساعتين، مش عند حد بيرفع حديد تلات مرات في
    # الأسبوع. فالفرق بين أيامه صغير، والتعقيد الزيادة بياكل من
    # الالتزام -- وهو العامل الأول في نجاح الخطة.
    #
    # ‏الاختيار فضل مفتوح بطلب الدكتور: هو اللي يقرّر، والسطر ده عشان
    # يقرّر وهو شايف.
    _zz_mode = (data.get("zigzag_mode") or "off").strip()
    if _zz_mode not in ("off", "") and not (data.get("sport") or "").strip():
        _note("info", _L(
            "تدوير السعرات شغّال والعميل مش مسجّل كرياضي. مبرّر التدوير "
            "استهلاك الجليكوجين في التمرين، ومن غيره الفرق بين الأيام "
            "بيبقى تعقيد زيادة على خطة لسه بادئة. لو الالتزام قلّ، ده أول "
            "حاجة تتشال.",
            "Calorie cycling is on and the client is not recorded as an "
            "athlete. Cycling is justified by training glycogen demand; "
            "without it the day-to-day difference is added complexity on a "
            "plan that is just starting. If adherence slips, drop this first."))

    # ═══ الرياضي: أهداف منشورة ومؤشر توفّر الطاقة ════════════════════
    #
    # ‏الملف sports_nutrition.py كان موجود بـ٢٧ اختبار و**مش متوصّل
    # بحاجة** -- كود ميت في الريبو. مراجعة خارجية للمشروع قرته وكتبته
    # في "نقاط القوة"، وهو مابيشتغلش. ده السبب إنه اتوصّل هنا.
    #
    # ‏اللي بيظهر للأخصائي في المعاينة -- مش على ورقة العميل:
    #   ١) الكارب والبروتين يوم تمرين ويوم راحة، بالجرام وبالجرام/كجم
    #   ٢) متوسط الكارب على الأسبوع بعدد أيام تمرينه هو
    #   ٣) مؤشر توفّر الطاقة (REDs) لو نسبة الدهون متسجّلة
    _sport = (data.get("sport") or "").strip()
    if _sport:
        try:
            import sports_nutrition as _sn
            _sp_w = float(data.get("weight") or 0)
            _load = (data.get("training_load") or "moderate").strip()
            _deficit = _gap > 0
            _train = _sn.targets(_sp_w, _sport, _load, _deficit, True)
            _rest = _sn.targets(_sp_w, _sport, _load, _deficit, False)
            if _train and _rest:
                _sp_name = _sn.SPORTS.get(_sport, ("", ""))[0 if _pdf_ar else 1]
                _note("info", _L(
                    "%s — يوم التمرين: كارب %d-%d جم (%s-%s جم/كجم) وبروتين "
                    "%d-%d جم (%s-%s جم/كجم). يوم الراحة: كارب %d-%d جم، "
                    "والبروتين زي ما هو لأن البناء بيحصل في الراحة."
                    % (_sp_name, _train["carb_g"][0], _train["carb_g"][1],
                       _train["carb_per_kg"][0], _train["carb_per_kg"][1],
                       _train["protein_g"][0], _train["protein_g"][1],
                       _train["protein_per_kg"][0], _train["protein_per_kg"][1],
                       _rest["carb_g"][0], _rest["carb_g"][1]),
                    "%s - training day: carbs %d-%d g (%s-%s g/kg), protein "
                    "%d-%d g (%s-%s g/kg). Rest day: carbs %d-%d g, protein "
                    "unchanged - muscle is built on the rest day."
                    % (_sp_name, _train["carb_g"][0], _train["carb_g"][1],
                       _train["carb_per_kg"][0], _train["carb_per_kg"][1],
                       _train["protein_g"][0], _train["protein_g"][1],
                       _train["protein_per_kg"][0], _train["protein_per_kg"][1],
                       _rest["carb_g"][0], _rest["carb_g"][1])))

                _wk = _sn.week(_sp_w, _sport, _load, _deficit,
                               data.get("training_days") or 4)
                if _wk:
                    _note("info", _L(
                        "متوسط الكارب على الأسبوع بـ%d أيام تمرين: %d-%d جم في اليوم."
                        % (_wk["training_days"], _wk["avg_carb_g"][0],
                           _wk["avg_carb_g"][1]),
                        "Weekly average carbs across %d training days: %d-%d g a day."
                        % (_wk["training_days"], _wk["avg_carb_g"][0],
                           _wk["avg_carb_g"][1])))

            # ‏توفّر الطاقة: بترجّع None لو نسبة الدهون ناقصة -- ومابتخمّنش.
            _ea = _sn.energy_availability(
                data.get("goal_cal"), _sp_w, data.get("fat_pct"), _sport,
                data.get("training_hours") or 1, data.get("gender"))
            _ea_txt = _sn.ea_note(_ea, is_ar=_pdf_ar)
            if _ea_txt:
                _note("warn" if _ea.get("level") == "low" else "info", _ea_txt)
        except Exception as _e:          # ‏الرياضة إضافة، مش شرط للورقة
            pass

    # ‏الطفل: نطاق مش رقم واحد.
    #
    # ‏التوصية (RDA) أرضية -- أقل كمية تمنع النقص -- ومش سقف. وقاعدة
    # الأكل أطباق بالغين: أقل كثافة بروتين في الغدا ٠.٠٤٤ جم/سعر،
    # وكثافة احتياج نورة ٠.٠٢٦. يعني مافيش أسبوع من القاعدة دي
    # بيوقف على ٥٠ جم بالظبط، ولو قارنّا بالرقم لوحده الورقة هتفضل
    # مكتوب عليها تحذير للأبد من غير ما يكون فيه غلط إكلينيكي.
    #
    # ‏فالمقارنة بقت على النطاق المنشور (AMDR): ١٠-٣٠٪ من سعرات
    # اليوم، أرضيته مابتنزلش تحت التوصية. والتحذير بيضرب لما الأكل
    # يخرج منه فعلاً -- وده اللي كان بيحصل قبل ترتيب الكثافة: يوم
    # ١٦٥ جم على ١٦٢١ سعرة = ٤١٪ من الطاقة، برّه النطاق بوضوح.
    _band = None
    try:
        import protein_need as _pn_band
        _band = _pn_band.band(_w, data.get("height"), data.get("age"),
                              _ppk, _kcal or _avg_cal)
    except Exception:
        _band = None

    if _band and _avg_p:
        _blo, _bhi = _band
        # ‏كل يوم على سعرات **نفسه**: النطاق نسبة من الطاقة، ويوم
        # التدوير العالي (٢٢٠٠) نطاقه أوسع من يوم الـ١٥٣٠. لو اتقاسوا
        # كلهم على هدف اليوم المتوسط، يوم عالي سليم بيطلع "برّه".
        _out = []
        _out_dirs = []
        for _d in pdays:
            _dband = None
            try:
                _dband = _pn_band.band(_w, data.get("height"),
                                       data.get("age"), _ppk,
                                       _d.get("total_kcal") or _d.get("total_cal") or 0)
            except Exception:
                _dband = None
            _dlo, _dhi = _dband or (_blo, _bhi)
            if not (_dlo <= (_d.get("total_p") or 0) <= _dhi):
                _out.append(_d)
                _out_dirs.append("hi" if (_d.get("total_p") or 0) > _dhi
                                 else "lo")
        if _avg_p > _bhi or _avg_p < _blo or len(_out) >= 2:
            # ‏الاتجاه بيتقرر من **الأيام اللي برّه**، مش من المتوسط.
            #
            # ‏كان بيتقرر من المتوسط: "تحت" لو المتوسط تحت الأرضية، وإلا
            # "فوق". والشرط بيولع كمان من (يومين برّه فأكتر) -- وساعتها
            # المتوسط ممكن يكون جوّه النطاق عادي، فالاتجاه كان بيقع على
            # "فوق" افتراضياً.
            #
            # ‏مقيس على ورقة حقيقية: طفل ١٠ سنين، أربع أيام بروتينهم تحت
            # الأرضية (٤٧، ٤٨، ٤٥، ٥٠ والأرضية ٥٢) والمتوسط ٥٥ جوّه
            # النطاق. التحذير قال "فوق نطاق سن الطفل" -- يعني بيقول
            # للدكتور قلّل البروتين، والصح يزوّده. تعليمة بالعكس على
            # ورقة طفل أسوأ من مافيش تعليمة.
            _lo_days = _out_dirs.count("lo")
            _hi_days = _out_dirs.count("hi")
            if _avg_p < _blo:
                _low_side = True
            elif _avg_p > _bhi:
                _low_side = False
            else:
                _low_side = _lo_days >= _hi_days
            _dir_ar = "تحت" if _low_side else "فوق"
            _dir_en = "below" if _low_side else "above"
            # ‏ولو المتوسط جوّه النطاق، الجملة تقول إن الكلام على أيام
            # بعينها -- مش على الأسبوع كله، عشان الدكتور يعرف يدوّر فين.
            _days_ar = ("" if not (_blo <= _avg_p <= _bhi) else
                        " في %d أيام" % len(_out))
            _days_en = ("" if not (_blo <= _avg_p <= _bhi) else
                        " on %d days" % len(_out))
            _note("warn", "%s (%s %s) %s %s (%s-%s %s)%s." % (
                _L("بروتين الأكل", "Plan protein"), _avg_p,
                _L("جم/يوم", "g/day"), _L(_dir_ar, _dir_en),
                _L("نطاق سن الطفل", "the child range"), _blo, _bhi,
                _L("جم", "g"), _L(_days_ar, _days_en)))
    elif _tp and _avg_p:
        _off = abs(_avg_p - _tp) / float(_tp)
        # ‏يوم تحت الأرضية، **أو** يوم ناقص ربع وصفته. التاني لازم:
        # هدف ١.٦ جم/كجم ناقص ٣٦٪ لسه فوق الأرضية (١.٠٢)، فاليوم ده
        # كان بيعدّي من غير تحذير -- والدكتور مايشوفوش. والفحص على
        # الناقص بس، لأن يوم زايد بروتين مش مشكلة.
        _low = [d for d in pdays
                if (_w > 0 and (d.get("total_p") or 0) / _w < 0.95)
                or (d.get("total_p") or 0) < _tp * 0.75]
        if _off > 0.12 or _low:
            _dir_ar = "أقل من" if _avg_p < _tp else "أعلى من"
            _dir_en = "below" if _avg_p < _tp else "above"
            _why_ar = (" ويوم أو أكتر بروتينه تحت ٠.٩٥ جم/كجم"
                       if _low else "")
            _why_en = (" and at least one day is below 0.95 g/kg"
                       if _low else "")
            _note("warn", "%s (%s %s) %s %s (%s %s)%s." % (
                _L("بروتين الأكل", "Plan protein"), _avg_p,
                _L("جم/يوم", "g/day"), _L(_dir_ar, _dir_en),
                _L("المستهدف", "the target"), _tp, _L("جم", "g"),
                _L(_why_ar, _why_en)))

    # ‏الملخص كان على ورقة العميل. بقى أول ملاحظة عند الأخصائي --
    # دي البصة اللي بيتأكد بيها إن الجدول وصل هدفه قبل التسليم.
    # "stored" = the library labels scaled to the target. The sum of the listed
    # foods is shown beside it, and only counted for days that compute fully.
    _calcs = [d.get("calc") for d in pdays if d.get("calc")]
    _full = [c for c in _calcs if c["basis"] == "items"]
    if _calcs:
        _note("info", "%s: %s %s" % (
            _L("السعرات المكتوبة في الجدول هي أرقام الوجبات المخزنة، مش مجموع الأكل المكتوب",
               "The calories stored for this plan are the library's meal labels, not the sum of the listed foods"),
            _L("الأيام اللي كل وجباتها بكميات مكتوبة وتتحسب كاملة:",
               "days where every meal has stated quantities and computes fully:"),
            "%d/%d" % (len(_full), len(_calcs)) + (
                " (%s %s)" % (round(sum(c["computed_cal"] for c in _full) / len(_full)),
                              _L("سعرة في المتوسط", "kcal on average")) if _full else "")))
    _notes_out.insert(0, {
        "kind": "info",
        "short": "%s %s %s · %s %s — %s %s %s · %s %s" % (
            _L("المكتوب", "Stored"), _avg_cal, _L("سعرة", "kcal"),
            _avg_p, _L("جم بروتين", "g protein"),
            _L("الهدف", "target"), _tcal if _tcal else "-",
            _L("سعرة", "kcal"), _tp if _tp else "-",
            _L("جم بروتين", "g protein")),
        "full": "",
    })

    # ═══ التعليمات: اختيارية، ومطفية ══════════════════════════════════
    #
    # ‏الورقة بقت جدول ومسموح وممنوع وبس، بطلب الدكتور. والتعليمات دي
    # اتعملت بالإيد لعميلة واحدة، واتطلبت تاني وتالت -- فبقت في
    # التطبيق، **بزرار**: اللي عايزها يشوّلها، والورقة الافتراضية زي
    # ما هي.
    #
    # ‏ستة سطور بالظبط، وكل واحد **نتيجة** مش شرح: الدكتور طلبها
    # "مختصرة أكتر" مرتين.
    _rules_html = ""
    if str(data.get("print_rules") or "").strip() in ("1", "true", "on", "yes"):
        try:
            _r_w = float(data.get("weight") or 0)
        except (TypeError, ValueError):
            _r_w = 0
        try:
            _r_water = float(data.get("water_l") or 0)
        except (TypeError, ValueError):
            _r_water = 0
        if not _r_water and _r_w > 0:
            # ‏٣٣ مل لكل كيلو -- نفس الرقم المكتوب في ملاحظة سن النمو
            _r_water = round(_r_w * 33 / 1000.0, 1)
        _w_txt = ("%g" % _r_water) if _r_water else "—"

        _sport_key = (data.get("sport") or "").strip()
        if _sport_key:
            _ex = _L("زوّد الحمل كل أسبوع — التقدّم هو المحفّز، مش عدد الأيام.",
                     "Add load every week - progression is the stimulus, "
                     "not the number of days.")
        else:
            _ex = _L("مشي ٢٠ دقيقة، ٥ أيام. زوّد ٥ دقايق كل أسبوع لحد ٤٥.",
                     "Walk 20 minutes, 5 days. Add 5 minutes a week up to 45.")

        _rules = [
            (_L("النوم", "Sleep"),
             _L("٨–٩ ساعات، ونفس الميعاد. آخر أكل قبل النوم بساعتين.",
                "8-9 hours, same time daily. Last meal two hours before bed.")),
            (_L("المياه", "Water"),
             _L("%s لتر. مش مع الأكل — قبله بنص ساعة أو بعده بساعة." % _w_txt,
                "%s litres. Not with meals - half an hour before or an hour "
                "after." % _w_txt)),
            (_L("الرياضة", "Training"), _ex),
            (_L("من برّه", "Eating out"),
             _L("مشويات وكشري وفول وطعمية عادي. شاورما وبرجر مرة في الأسبوع.",
                "Grills, koshari, fava beans and falafel are fine. Shawarma "
                "and burgers once a week.")),
            (_L("الطبق", "The plate"),
             _L("مش لازم مرة واحدة — نصّين بساعة.",
                "It need not go down in one sitting - two halves an hour apart.")),
            (_L("الوزن", "Weighing"),
             _L("مرة في الأسبوع، نفس اليوم، الصبح.",
                "Once a week, same day, in the morning.")),
        ]
        _rows = "".join(
            '<tr><td class="k">%s</td><td>%s</td></tr>' % (k, v)
            for k, v in _rules)
        _rules_html = (
            '<div class="rules"><h4>%s</h4><table>%s</table></div>'
            % (_L("تعليمات", "Instructions"), _rows))

    # ‏مقاس الخط وطول الجدول بيتحطوا مكان /*FIT*/ -- sheet_html بتجرّبهم
    # لحد ما الورقة تتملى وتفضل صفحة واحدة. data["_fit_reserve_mm"]
    # تقدير اللي تحت الجدول، عشان الجدول يتمد للباقي.
    # ‏عنوان فوق الجدول، زي "IR Formula 1" اللي فوق ورقة الشركة. الدكتور
    # بيختاره في صفحة التوليد (١٣ ديسمبر). من لستة ثابتة بس -- اللي جاي من
    # الفورم مابيتطبعش زي ما هو.
    _title = str(data.get("sheet_title") or "").strip()
    _title_html = ('<div class="sheet-title">%s</div>' % _title
                   if _title in SHEET_TITLES else "")
    if _title_html:
        _company_css += """
.sheet-title { text-align:center; font-weight:700; font-size:18px; margin:0 0 6px;
               color:#000; font-family:Calibri,'Cairo','DejaVu Sans',sans-serif; }
"""
    data["_fit_reserve_mm"] = ((96 if _ir else 38) + (10 if _title_html else 0) + (10 if _alert_html else 0)
                               + (34 if _rules_html else 0))

    _foot_html = (
        '<div class="foot">\n'
        f'  <div class="fbox ok"><h4>{_L("مسموح", "Allowed")}</h4><ul>{allowed_html}</ul></div>\n'
        f'  <div class="fbox no"><h4>{_L("ممنوع", "Avoid")}</h4><ul>{forbidden_html}</ul></div>\n'
        '</div>')
    if _ir:
        # ‏تحت الجدول نفس فوتر الورقة: "ملاحظات هامة" ونقط، وفي الآخر
        # "مع أطيب الأمنيات بالتوفيق" في النص. ولعميل عنده حالة، ممنوع
        # حالته سطر جوّه نفس اللستة -- مش صندوق جديد يغيّر شكل الورقة.
        _lines = _ir_notes(symptoms, _water, data.get("allergies"),
                           data.get("disliked_foods"))
        if symptoms and td['forbidden']:
            _lines.append("ممنوع لحالتك: " + "، ".join(
                _plain(x) for x in td['forbidden'][:6]))
        _foot_html = (
            '<div class="irnotes"><h4>ملاحظات هامة :</h4><ul>%s</ul>'
            '<p class="bye">مع أطيب الأمنيات بالتوفيق</p></div>'
            % "".join("<li>%s</li>" % _esc(x) for x in _lines))
        _company_css += """
/* ‏ورقة IR Formula 1: إطار أسود رفيع ومافيش خلفيات (ولا الرأس ولا
   عمود اليوم)، كل حاجة غامق، والأصناف نقط. */
th, td, td.dcell { background:#fff !important; }
th.corner { padding:2px 5px !important;
  background:#fff url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='100' height='100' preserveAspectRatio='none' viewBox='0 0 100 100'><line x1='0' y1='0' x2='100' y2='100' stroke='black' stroke-width='1' vector-effect='non-scaling-stroke'/></svg>") no-repeat !important;
  background-size:100% 100% !important; }
/* ‏الكلمتين بلوكين: position:absolute جوّه خانة جدول WeasyPrint بيحسبها
   من الصفحة مش من الخانة (اتصوّرت: "اليوم" طلعت فوق). */
th.corner .c-meal, th.corner .c-day { display:block; font-size:11px !important; }
th.corner .c-meal { text-align:start !important; }
th.corner .c-day { text-align:end !important; }
.dcol { width:12%; }
/* ‏علامة الـlist في WeasyPrint مع RTL بتطلع بره الجدول على الشمال
   (اتصوّرت)، فالنقطة مرسومة قبل النص. */
ul.bl, .irnotes ul { margin:0; padding:0; list-style:none; }
ul.bl li::before, .irnotes li::before { content:"\\2022\\00a0"; }
/* ‏"التعليمات تكون مكتوبة بنفس الطريقة بالظبط... شفافة" (١٣ ديسمبر):
   في الوورد السطور دي فوتر -- غامق ١٠pt (≈١٣.٣px)، والوورد بيعرض الفوتر
   باهت. فهي هنا بنفس المقاس وبلون رمادي فاتح. */
.irnotes { margin-top:10px; page-break-inside:avoid; color:#7f7f7f; }
.irnotes h4 { margin:0 0 3px; font-size:14px; font-weight:700; color:#7f7f7f !important; }
.irnotes li { font-size:13.3px; font-weight:700; line-height:1.4; }
.irnotes .bye { margin:4px 0 0; text-align:center; font-size:13.3px; font-weight:700; }
"""

    html_string = f"""<!DOCTYPE html><html lang="{_L("ar", "en")}"><head><meta charset="utf-8">
<style>
@page {{ size: A4 {orientation}; margin: 9mm 10mm; }}
* {{ box-sizing: border-box; }}
/* ‏الورقة دي بتتسلّم لعميل. الشاشة تحتمل ألوان وإيموجي، الورقة لأ:
   شريط أخضر غامق + شبكة خطوط غامقة + ١١٢ إيموجي كانت بتخلي الأكل نفسه
   آخر حاجة العين تشوفها. بقى لون واحد للنص، خطوط شعر رمادية، ومساحة
   تفصل بدل ما الخطوط تفصل. */
body {{ font-family: 'Cairo','Amiri','DejaVu Sans',sans-serif;
        direction: {_L('rtl', 'ltr')}; color:#22292b; margin:0;
        font-size:10px; line-height:1.5; }}
/* ‏flex gap مش مضمون في WeasyPrint -- الخانات كانت بتطلع ملزوقة في بعضها
   ("الاسم: ريمالنوع: انثى"). span عادي بمسافة وفاصل بيتقرا في الحالتين. */
table {{ width:100%; border-collapse:collapse; table-layout:fixed; }}
th,td {{ padding:4px 7px; font-size:8.8px; vertical-align:top;
         word-wrap:break-word; line-height:1.5; text-align:start;
         border:0; border-bottom:1px solid #e8ecea; }}
th {{ background:transparent; color:#8a9391; font-weight:600; font-size:8.5px;
      letter-spacing:0.3px; border-bottom:1px solid #c9d0cd;
      padding-bottom:5px; }}
td .it {{ display:block; padding:1px 0; }}
td b {{ color:#22292b; font-weight:600; }}
td.dcell {{ font-weight:700; color:#22292b; font-size:10px; text-align:center;
            background:transparent; }}
.dcol {{ width:58px; }}
tr:nth-child(even) td {{ background:#fbfcfb; }}
.foot {{ display:flex; gap:16px; margin-top:9px; font-size:8.5px;
         page-break-inside:avoid; }}
.fbox {{ flex:1; border:0; border-top:1px solid #d6dbd9; padding:6px 0 0; }}
.fbox h4 {{ margin:0 0 4px; font-size:9px; color:#8a9391; font-weight:600;
            letter-spacing:0.3px; }}
.fbox ul {{ margin:0; padding-inline-start:13px; color:#3f4744; }}
.fbox li {{ margin-bottom:2px; }}
/* ‏سطر المراجعة كان بيزحّف لصفحة تانية لوحده -- صفحة كاملة لسطر. */
/* ‏التعليمات: نفس روح الورقة -- خط شعر فوقها ولون نص واحد، مش
   صندوق ملوّن. وبتتطبع بس لو الدكتور طلبها. */
.rules {{ margin-top:10px; border-top:1px solid #d6dbd9; padding-top:6px; }}
.rules h4 {{ margin:0 0 4px; font-size:9px; color:#8a9391; font-weight:600;
             letter-spacing:.3px; }}
.rules table {{ width:100%; border-collapse:collapse; }}
.rules td {{ border:0; padding:1.5px 0; font-size:8.5px; line-height:1.5;
             vertical-align:top; }}
.rules td.k {{ width:42px; color:#8a9391; font-weight:600; }}

/* ‏سطر التنبيه: بيظهر لما الورقة مش اللي الدكتور طلبها. مابيقرّبش
   من شكل الجدول -- سطر رفيع فوق المسموح والممنوع. */
.alert {{ margin-top:6px; font-size:8.5px; font-weight:700;
          color:#7f1d1d; line-height:1.5; }}
{_company_css}
/*FIT*/
</style></head><body>
{_title_html}<table><thead><tr>{head_cells}</tr></thead><tbody>{body_rows}</tbody></table>
{_alert_html}
{_foot_html}
{_rules_html}
</body></html>"""

    # ‏الأخصائي بيقراها في المعاينة -- الورقة مابتحملهاش
    data["sheet_notes"] = _notes_out
    return html_string


# ‏درجات الخط للورقة، من الأكبر للأصغر: (خط الأكل، المسافة بين السطور،
# الحشو، خط العناوين، خط اليوم، خط المسموح والممنوع). الأولى هي اللي
# صاحب المشروع طلبها ("الكلام مش مضغوط")؛ الأخيرة هي ورقة الشركة القديمة.
SHEET_TIERS = (
    (13, 1.55, 6, 15, 14, 10),
    (12, 1.45, 5, 14, 13, 9.5),
    (11, 1.35, 4, 13, 12, 9),
    (10, 1.3, 3, 12, 11, 8.5),
    (9, 1.25, 2, 11, 10, 8),
    (8.5, 1.2, 1.5, 10.5, 9.5, 7.5),
)
SHEET_TITLES = ("Low Carb", "Moderate Carb", "Low Fat")
SHEET_HEIGHT_MM = 192          # ‏A4 عرضي ناقص هامش ٩ مم فوق وتحت


# ── تعليمات ورقة IR Formula، للنسخة اللي من غير اسم العيادة ──────────
#
# ‏الدكتور بعت IR Formula 1.docx (١٢ ديسمبر) وقال: "محتاج اللي بدون اسم
# العيادة يبقى نفس الشكل بالظبط بتعليمات بكل حاجة"، وبعدها "بس الأكل
# أنا اللي أحطه". فالسطور دي منقولة من فوتر الورقة كلمة بكلمة (المسافات
# الزيادة بس اتشالت)، والأكل في الجدول من الخطة.
#
# ‏السطور اللي فيها لستة أكل متخزّنة كأصناف، عشان عميل عنده حالة: الورقة
# الأصلية مكتوبة "للأشخاص الأصحاء فقط"، ولستة "المسموح" فيها سبانخ --
# ممنوعة على مريض الكلى. فالصنف اللي حالته بتمنعه بيتشال من اللستة
# (_ir_notes تحت)، ومافيش صنف بيتفتح.
IR_NOTE_ROWS = (
    ("healthy", "هذة الإرشادات عامة ومخصصة للأشخاص الأصحاء فقط، وهي نصائح "
                "لتعديل نمط الحياه وليست وصفات طبية أو علاجية"),
    ("water", "يجب تناول الماء لمقدار 33 مل / كجم بالإضافة إلى 400 مل / ساعة رياضة."),
    ("", "يجب ممارسة الرياضة 5 ساعات بالأسبوع."),
    ("", "يجب تجنب الإمساك حيث أنه يقلل من معدلات التمثيل الغذائي."),
    ("", "الوجبات الخفيفة المذكورة بالبرنامج هى اختيارية كما ننصح بعدم "
         "إستبدالها من المحلات التجارية العادية."),
    ("list", ("يمكن إستبدال (", ("الجبن", "الزبادى", "اللبن", "اللبنه",
                                  "المارتيديلا", "البيض", "التركى المدخن"),
              ") بعضهما البعض.", " - ")),
    ("list", ("يمكن إستبدال (", ("اللحم", "الدجاج", "السمك", "الروبيان",
                                  "السالمون", "التونه", "الكبدة"),
              ") بعضهما البعض.", " - ")),
    ("", "الخضار سوتيه أو مطبوخ بطماطم فريش وملعقة صغيرة من زيت الزيتون "
         "وشرائح صغيرة من البصل والثوم والتوابل."),
    ("list", ("المسموح : (", ("كوسة", "بامية", "ملوخية", "باتنجان", "بروكلى",
                              "فاصوليا خضراء", "فطر", "ملفوف", "زهرة",
                              "الهليون", "السبانخ"), ").", ", ")),
    ("list", ("سلطة خضراء متنوعة :", ("خيار", "خس", "جزر", "طماطم", "جرجير",
                                       "فلفل", "ورقيات", "بصل", "ثوم", "خل",
                                       "ليمون", "زيتون", "توابل"), ".", ", ")),
)


def _ir_line(kind, body, drop=None):
    if kind != "list":
        return body
    head, items, tail, sep = body
    items = [i for i in items if not (drop and drop(i))]
    if not items:
        return ""
    return "%s %s %s" % (head, sep.join(items), tail)


IR_NOTES = tuple(_ir_line(k, b) for k, b in IR_NOTE_ROWS)

# ‏حالات ممكن يكون عليها تحديد سوائل (كلى، قلب، وذمة، تليف). رقم ٣٣ مل/كجم
# على ورقة مريض غسيل غلط خطير، فالسطر بيتشال ويحل محله رقم العميل لو
# متسجّل (نفس data["water_l"] اللي في المسموح).
_IR_FLUID_KEYS = ("كلوي", "قلب", "وذمة", "تليف")


def _ir_notes(symptoms, water_l=0, allergies=None, disliked=""):
    """‏سطور الورقة لعميل معيّن: زي ما هي للصحيح، ومن غير الممنوع للمريض.

    ‏والحساسية والأكل اللي مش بيحبه كمان: سطر "يمكن إستبدال (... السمك
    ...)" على ورقة عميل عنده حساسية سمك بيقوله يبدّل بالسمك.
    """
    from meal_database import unsafe_keys_for, _contains_unsafe, normalize_ar, word_hits
    keys = unsafe_keys_for(symptoms or [])
    avoid = [normalize_ar(w) for w in parse_user_exclusions(
        "", disliked or "", allergies if isinstance(allergies, list) else [])]
    avoid = [w for w in avoid if w]

    def _drop(item):
        n = normalize_ar(item)
        return (any(_contains_unsafe(item, k) for k in keys)
                or any(word_hits(n, w) or n.replace("ال", "", 1) in w for w in avoid))

    out = []
    for kind, body in IR_NOTE_ROWS:
        if keys and kind == "healthy":
            continue
        if kind == "water" and any(k in _IR_FLUID_KEYS for k in keys):
            if water_l:
                out.append("مياه %s لتر يومياً." % (("%g" % water_l)))
            continue
        line = _ir_line(kind, body, _drop if (keys or avoid) else None)
        if line:
            out.append(line)
    return out


def _fit_css(tier, table_mm):
    font, lh, pad, th, day, foot = tier
    css = ("th, td { font-size:%spx !important; line-height:%s !important; padding:%spx %spx !important; }\n"
           "th { font-size:%spx !important; }\n"
           "td.dcell { font-size:%spx !important; }\n"
           ".foot { font-size:%spx !important; }\n" % (font, lh, pad, max(1.5, pad - 1), th, day, foot))
    if table_mm:
        # ‏ارتفاع للجدول نفسه WeasyPrint بيطوّل بيه الصندوق ومابيوزّعوش على
        # الصفوف -- الجدول فضل في نص الورقة والفراغ تحته جوّه الصندوق
        # (اتصوّر). فالطول بيتحط على كل صف: سبع صفوف + العناوين.
        css += "body > table > tbody > tr { height:%.1fmm; }\n" % ((table_mm - 12) / 7.0)
    return css


def sheet_html(data, plan=None, clean=False):
    """‏الورقة بأكبر خط يدخل في صفحة واحدة، والجدول ممدود لآخرها.

    ‏صاحب المشروع بعت الـPDF: الجدول واخد نص الصفحة والخط ٩.٥ -- "عايز
    الجدول واخد الورقة كاملة ويكون الكلام مش مضغوط". مقاس ثابت ماينفعش:
    اتقاس، ورقة البالغ ١٦١ مم وخمس وجبات ١٨٧ وورقة بالتعليمات ١٩٢ بنفس
    الخط -- واحدة تدخل والتانية تطلع صفحتين. فالورقة بتتجرّب: أكبر خط
    الأول، ولو طلعت أكتر من صفحة الدرجة اللي بعدها. كل تجربة ~٠.٢ ثانية،
    والبالغ بيدخل من أول مرة.
    """
    from weasyprint import HTML
    base = plan_html(data, plan, clean)
    table_mm = max(100, SHEET_HEIGHT_MM - int(data.get("_fit_reserve_mm") or 38))
    last = None
    for heights in ((table_mm, table_mm - 10, table_mm - 20), (None,)):
        for tier in SHEET_TIERS:
            for h in heights:
                html = base.replace("/*FIT*/", _fit_css(tier, h))
                last = html
                if len(HTML(string=html).render().pages) == 1:
                    return html
    return last


def build_pdf(data, plan=None, clean=False):
    """‏نفس الصفحة، مطبوعة PDF."""
    from weasyprint import HTML
    return HTML(string=sheet_html(data, plan, clean)).write_pdf()
