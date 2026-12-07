# -*- coding: utf-8 -*-
"""‏هدف البروتين: على وزن مين بالظبط؟

‏الموقع كان بيحسبه **وزن العميل × جرام/كجم**، وده صح للبالغ الطبيعي
وغلط خطير في حالتين: الطفل، والسمنة الشديدة.

ورقة نورة -- دي الورقة اللي الدكتور بعتها
──────────────────────────────────────────
    ‏العمر   ١٠ سنين
    ‏الطول   ١٥٢ سم
    ‏الوزن   ١٠٨.٨ كجم
    BMI     ٤٧.١

‏الموقع طبع لها "بروتين مستهدف: ١.٣ جم/كجم = **١٤١ جم**"، والأكل في
الجدول طلّع بين ١٣٣ و**٢٢٢** جم. وزيادة البروتين اللي اتعملت إمبارح
زوّدت لها ١٤٥ جم بياض بيض عشان توصّلها للـ١٤١.

‏والمفروض لبنت عندها ١٠ سنين: التوصية (DRI) **٠.٩٥ جم/كجم**، وعلى
وزن مرجعي لطولها -- مش على ١٠٨.٨. يعني حوالي **٣٦-٤٠ جم**. الورقة
كانت بتطلب **تلات أضعاف**، والأكل بيوصل **خمس أضعاف**.

ليه الوزن المرجعي مش الوزن الفعلي
──────────────────────────────────
‏الدهون الزيادة مش نسيج نشط بيحتاج بروتين. فحساب البروتين على وزن
فيه ٦٠ كيلو دهون بيطلّع رقم مالوش علاقة باحتياج الجسم -- وده معروف
في تغذية الأطفال، والحساب بيتعمل على **الوزن عند منتصف منحنى النمو
لنفس الطول والسن**.

‏الجدول تحت متوسط الـBMI عند منتصف المنحنى لكل سن (CDC/WHO، تقريب
لخانة عشرية واحدة). مش بديل عن منحنى النمو نفسه -- بس بيمنع الرقم
المستحيل.

‏البالغ مابيتغيّرش هنا بالقصد: ١.٨ جم/كجم لبالغ ١٠٠ كجم رقم كبير بس
هو اختيار إكلينيكي معروف، والدكتور هو اللي يقرره. الطفل لأ.
"""

# ‏متوسط الـBMI عند منتصف منحنى النمو، سن 4-18. بنت وولد قريبين جداً
# في السن ده، فجدول واحد -- الفرق بينهم أقل من خطأ التقريب نفسه.
_MEDIAN_BMI = {
    4: 15.3, 5: 15.2, 6: 15.3, 7: 15.5, 8: 15.8, 9: 16.1, 10: 16.6,
    11: 17.2, 12: 17.8, 13: 18.4, 14: 19.0, 15: 19.6, 16: 20.2,
    17: 20.8, 18: 21.3,
}

# ‏التوصية اليومية للبروتين (جم/كجم) حسب السن -- DRI
_CHILD_RDA = ((3, 1.05), (8, 0.95), (13, 0.95), (18, 0.85))

# ‏أقصى جرام/كجم مقبول لطفل حتى في إدارة الوزن. فوق كده مافيش توصية
# بتسنده، والحمل على الكلى في سن النمو مش حاجة نجرّبها.
CHILD_MAX_PER_KG = 2.0

# ‏الوزن الفعلي بيتجاهل لما يعدّي الوزن المرجعي بالنسبة دي. تحتها
# الفرق صغير ومالوش لازمة نلخبط الحساب عشانه.
OBESE_RATIO = 1.2


def is_child(age):
    try:
        return 0 < float(age) < 18
    except (TypeError, ValueError):
        return False


def child_rda(age):
    """‏التوصية اليومية (جم/كجم) للسن ده."""
    try:
        years = float(age)
    except (TypeError, ValueError):
        return 0.95
    for top, value in _CHILD_RDA:
        if years <= top:
            return value
    return 0.85


def median_bmi(age):
    """‏الـBMI عند منتصف منحنى النمو للسن ده."""
    try:
        years = int(round(float(age)))
    except (TypeError, ValueError):
        return None
    if years in _MEDIAN_BMI:
        return _MEDIAN_BMI[years]
    if years < 4:
        return _MEDIAN_BMI[4]
    return None


def reference_weight(height_cm, age):
    """‏وزن الطفل عند منتصف منحنى النمو لطوله وسنه، أو None."""
    bmi = median_bmi(age)
    try:
        metres = float(height_cm) / 100.0
    except (TypeError, ValueError):
        return None
    if not bmi or metres <= 0:
        return None
    return round(bmi * metres * metres, 1)


# ═══ البالغ البدين: البروتين بيتحسب على إيه ═════════════════════════
#
# ‏الجرام/كجم على **الوزن الفعلي** بيدّي أرقام مالهاش معنى في السمنة
# المفرطة: عميل ١٥٠ كجم × ٢ جم = **٣٠٠ جم بروتين**. ده مش وصفة -- ده
# ١٢٠٠ سعرة من خطة ٢٠٠٠، والماكروز كلها بتتلخبط وراه.
#
# ‏والسبب إن الدهن الزيادة **مش نسيج بيطلب بروتين**. فالحساب بيتعمل على
# اللي بيطلبه فعلاً:
#
#   ١) الكتلة الخالية من الدهن، لو نسبة الدهون متسجّلة. ودي الأدق،
#      والدكتور بيقيسها بالإنبودي أصلاً.
#   ٢) ومن غيرها: الوزن المعدّل -- المعادلة الكلاسيكية في التغذية
#      الإكلينيكية (الوزن المثالي + ربع الزيادة). الدهن الزيادة فيه
#      نسيج داعم فعلاً، فمش بيتشال كله.
#
# ‏والرقم مابيتغيّرش في صمت: السبب بيترجّع ويتكتب للأخصائي.
OBESE_BMI = 30          # ‏تحتها الوزن الفعلي زي ما هو
IBW_BMI = 25            # ‏الوزن المثالي = أعلى النطاق الصحي لطوله
ADJUSTED_FRACTION = 0.25


def fat_free_mass(weight, fat_pct):
    """‏الكتلة الخالية من الدهن بالكيلو، أو None لو الرقم ناقص."""
    try:
        w, f = float(weight or 0), float(fat_pct or 0)
    except (TypeError, ValueError):
        return None
    if w <= 0 or not (0 < f < 70):
        return None
    return round(w * (1 - f / 100.0), 1)


def adjusted_weight(weight, height):
    """‏الوزن المعدّل: المثالي + ربع الزيادة عليه، أو None."""
    try:
        w, m = float(weight or 0), float(height or 0) / 100.0
    except (TypeError, ValueError):
        return None
    if w <= 0 or m <= 0:
        return None
    ibw = IBW_BMI * m * m
    if w <= ibw:
        return None
    return round(ibw + ADJUSTED_FRACTION * (w - ibw), 1)


def protein_basis(weight, height, age, fat_pct=None, protect_lean=False):
    """‏الوزن اللي البروتين يتحسب عليه، والسبب. (basis, why)

    protect_lean: في حالة الأرضية اللي موجودة **عشان تحمي العضل**
    (إبر GLP-1 مثلاً)، التخفيض ده بيلغي الغرض منها. على الإبرة ٢٠-٤٠٪
    من الوزن النازل عضل، والأكل نفسه قليل -- فنقص الهدف هنا ضرر صافي.
    ساعتها الحساب بيفضل على الوزن الفعلي.
    """
    if protect_lean:
        return None, None
    try:
        w, m = float(weight or 0), float(height or 0) / 100.0
    except (TypeError, ValueError):
        return None, None
    if w <= 0 or m <= 0:
        return None, None
    if w / (m * m) < OBESE_BMI:
        return None, None          # ‏مش بدين: الوزن الفعلي زي ما هو

    ffm = fat_free_mass(w, fat_pct)
    if ffm:
        return ffm, "ffm"
    adj = adjusted_weight(w, height)
    if adj:
        return adj, "adjusted"
    return None, None


def target_grams(weight, height, age, per_kg, fat_pct=None,
                 protect_lean=False):
    """‏هدف البروتين باليوم، ومعاه على إيه اتحسب.

    ‏بترجّع (جرامات, الوزن اللي اتحسب عليه, سبب, الجرام/كجم المستخدم).
    السبب بيتكتب على الورقة -- مافيش رقم بيتغيّر في صمت.

      None          ‏الحساب على الوزن الفعلي زي ما هو
      "rate"        ‏الجرام/كجم اتظبط على حدود سن النمو
      "reference"   ‏الحساب على الوزن المرجعي لطوله وسنه (طفل)
      "ffm"         ‏بالغ بدين: الحساب على الكتلة الخالية من الدهن
      "adjusted"    ‏بالغ بدين من غير نسبة دهون: الوزن المعدّل
    """
    try:
        actual = float(weight or 0)
        rate = float(per_kg or 0)
    except (TypeError, ValueError):
        return 0, 0.0, None, 0.0
    if actual <= 0 or rate <= 0:
        return 0, actual, None, rate

    if not is_child(age):
        basis, why = protein_basis(actual, height, age, fat_pct,
                                   protect_lean)
        if basis:
            return int(round(basis * rate)), basis, why, rate
        return int(round(actual * rate)), actual, None, rate

    # ‏طفل: الجرام/كجم مايقلّش عن التوصية وماي��دّيش السقف المطلق
    rda = child_rda(age)
    used = min(max(rate, rda), CHILD_MAX_PER_KG)

    basis = actual
    reasons = []
    if abs(used - rate) > 0.01:
        reasons.append("rate")

    ref = reference_weight(height, age)
    if ref and actual > ref * OBESE_RATIO:
        basis = ref
        reasons.append("reference")

    why = "+".join(reasons) if reasons else None
    return int(round(basis * used)), basis, why, used


def note(age, height, weight, per_kg, is_ar=True, fat_pct=None,
         protect_lean=False):
    """‏سطر يتكتب على الورقة لو الحساب اتغيّر، وإلا None.

    ‏السطر بيقول **الرقم اللي اتحسب بيه فعلاً**. أول نسخة كانت بتكتب
    توصية السن (٠.٩٥) والحساب ماشي على ١.٣، فالسطر بيقول رقم والحساب
    بيقول رقم تاني -- نفس العيب اللي الشغل كله بيتصلّح عشانه.
    """
    grams, basis, why, used = target_grams(weight, height, age, per_kg,
                                           fat_pct, protect_lean)
    if not why:
        return None
    parts = []
    if is_ar:
        if "ffm" in why:
            parts.append("اتحسب على الكتلة الخالية من الدهن (%s كجم) مش على "
                         "الوزن الكلي -- الدهن الزيادة مش نسيج بيطلب بروتين"
                         % _fmt(basis))
        if "adjusted" in why:
            parts.append("اتحسب على الوزن المعدّل (%s كجم) مش على الوزن الكلي. "
                         "سجّل نسبة الدهون ويتحسب على الكتلة الخالية منه"
                         % _fmt(basis))
        if "reference" in why:
            parts.append("اتحسب على الوزن المرجعي لطول وسن الطفل (%s كجم) "
                         "مش على الوزن الحالي" % _fmt(basis))
        if "rate" in why:
            parts.append("والجرام/كجم اتظبط على حدود سن النمو (%.2f)" % used)
        return "‏البروتين %s = **%d جم**." % ("، ".join(parts), grams)
    if "ffm" in why:
        parts.append("was computed on fat-free mass (%s kg), not total weight "
                     "- excess fat is not tissue that demands protein"
                     % _fmt(basis))
    if "adjusted" in why:
        parts.append("was computed on adjusted body weight (%s kg), not total "
                     "weight. Record body fat and it will use fat-free mass"
                     % _fmt(basis))
    if "reference" in why:
        parts.append("was computed on the reference weight for this child's "
                     "height and age (%s kg), not the current weight"
                     % _fmt(basis))
    if "rate" in why:
        parts.append("and the g/kg was held to the growth range (%.2f)" % used)
    return "Protein %s = %d g." % (" ".join(parts), grams)


def _fmt(value):
    return ("%g" % round(float(value), 1))


# ‏نطاق توزيع الطاقة المقبول (AMDR) للبروتين، كنسبة من سعرات اليوم.
# ‏التوصية (RDA) **أرضية** -- أقل كمية تمنع النقص. والسؤال التاني،
# "طيب وإيه السقف؟"، جوابه مش الـRDA مضروبة في رقم من عندي: الـAMDR
# هو الحد المنشور، ١٠-٣٠٪ من السعرات لسن ٤-١٨ (و٥-٢٠٪ تحت ٤ سنين).
#
# ‏ليه ده بيهم هنا: قاعدة الأكل أطباق بالغين. أقل كثافة بروتين فيها
# (الغدا) ٠.٠٤٤ جم/سعر، وكثافة احتياج نورة ٠.٠٢٦ -- يعني **مافيش**
# أسبوع من القاعدة دي بيوصّلها ٥٠ جم بالظبط. اللي ينفع يتعمل إن الأكل
# يبقى جوه النطاق المنشور، والورقة تقول النطاق بدل ما تقول رقم واحد
# والأكل بعيد عنه بالضعف.
_AMDR = ((3, 0.05, 0.20), (18, 0.10, 0.30))


def energy_band(kcal, age):
    """‏(أقل، أكتر) جرامات بروتين مقبولة لسعرات اليوم، أو None للبالغ."""
    if not is_child(age):
        return None
    try:
        energy = float(kcal or 0)
        years = float(age)
    except (TypeError, ValueError):
        return None
    if energy <= 0:
        return None
    for top, low, high in _AMDR:
        if years <= top:
            return (int(round(energy * low / 4.0)),
                    int(round(energy * high / 4.0)))
    return None


# ‏أعلى جرام/كجم من الوزن **الفعلي** يتقبل في أكل طفل. مافيش حد أعلى
# (UL) منشور للبروتين، بس الممارسة بتعتبر فوق ٣ جم/كجم في الطفل زيادة.
#
# ‏ليه الوزن الفعلي هنا والمرجعي في الهدف: الطفل السمين سعراته سعرات
# جسم كبير، فسقف محسوب على وزنه المرجعي (٣٨ كجم لنورة) بيطلّع رقم
# أقل من أكل يوم عادي -- والبروتين العالي في عجز السعرات هو اللي
# بيحمي الكتلة العضلية أصلاً. والطفل الصغير العكس: نطاق الطاقة
# لوحده بيسمح لطفل ٢٢ كجم بـ١٠٥ جم، وده ٤.٨ جم/كجم.
#
# ‏فالسقف أقل الاتنين: نطاق الطاقة، والجرام/كجم. كل واحد فيهم بيمسك
# الحالة اللي التاني بيسيبها.
DELIVERED_MAX_PER_KG = 3.0


def band(weight, height, age, per_kg, kcal):
    """‏الأرضية والسقف لطفل: (أرضية, سقف) أو None.

    ‏الأرضية هي الأعلى من التوصية وأقل الـAMDR -- التوصية مابتنزلش،
    والـAMDR على سعرات اليوم. والسقف أعلى الـAMDR.
    """
    amdr = energy_band(kcal, age)
    if not amdr:
        return None
    grams, _basis, _why, _used = target_grams(weight, height, age, per_kg)
    low = max(grams, amdr[0])
    high = amdr[1]
    try:
        actual = float(weight or 0)
    except (TypeError, ValueError):
        actual = 0.0
    if actual > 0:
        high = min(high, int(round(actual * DELIVERED_MAX_PER_KG)))
    if high < low:
        high = low
    return (low, high)


# ‏أرضية البروتين لعميل على إبر الـGLP-1 (أوزمبيك، مونجارو، ساكسيندا).
#
# ‏الإبرة بتبطّء تفريغ المعدة، فالعميل بيشبع بعد لقمتين والنزول بيبقى
# سريع -- واللي بينزل مش دهون بس، عضل كمان. اللي بيحدد النسبة دي هو
# اللي بيدخل جوه الحجم الصغير ده، والبروتين أهم حاجة فيه.
#
# ‏الرقم من إجماع خبراء ٢٠٢٥ (Delphi) ومراجعات ٢٠٢٦: ١.٢-١.٦ جم/كجم
# والشائع ١.٥. وأرضية مش سقف -- الدكتور يقدر يزوّد.
#
# ‏ليه ده كان لازم: الملاحظة اللي بتتطبع على الورقة بتقول "المطلوب
# ١.٢-١.٥ جم/كجم" بالنص، والجدول تحتها كان متبني على جرام/كجم مستوى
# النشاط. فعميلة ٩٥ كجم خاملة على أوزمبيك كانت الورقة تقول ١.٢-١.٥
# والهدف المطبوع ٩٥ جم (١.٠). الورقة بتقول رقم والأكل بيدي غيره --
# نفس العيب اللي الشغل كله بيتصلّح عشانه.
GLP1_FLOOR_PER_KG = 1.5

# ‏تحت السن ده الأرضية مابتتطبقش. الدليل كله على البالغين، ومنظمة
# الصحة العالمية (٢٠٢٦) مابتوصيش بالإبر تحت ١٠ سنين أصلاً، وللمراهقين
# بس لو نمط الحياة فشل. فوق ١٤ (نفس فاصل التوصيات ١٤-١٨) الأرضية
# بتتطبق، وحدود سن النمو في target_grams بتفضل ماسكة فوقها.
GLP1_MIN_AGE = 14


def on_glp1(symptoms):
    """‏العميل على إبرة GLP-1؟"""
    try:
        from meal_extra import conditions_to_keys
        return "glp1" in (conditions_to_keys(symptoms or []) or [])
    except Exception:
        # ‏لو الخريطة مش متاحة، المطابقة على أسماء الأدوية نفسها
        names = ("سيماجلوتايد", "تيرزيباتايد", "ليراجلوتايد", "أوزمبيك",
                 "ويجوفي", "مونجارو", "زيباوند", "ساكسيندا",
                 "semaglutide", "tirzepatide", "liraglutide")
        joined = " ".join(str(s) for s in (symptoms or [])).lower()
        return any(n.lower() in joined for n in names)


# ‏مراحل الكلى (صاحب المشروع، ٧ ديسمبر). قبل كده الحالة ماكانتش بتلمس البروتين:
# عميل كلى ٨٠ كجم خد ١٢٨ جم (١٫٦ من الفورم) والأيام طلعت ١٣٨-٢٢٣.
#   ‏قبل الغسيل (كل المراحل): ٠٫٨ جم/كجم كحد أعلى -- KDIGO 2024، الفصل ٣. لو الدكتور
#   كاتب أقل (نظام قليل البروتين تحت إشراف، KDOQI 2020: ٠٫٥٥-٠٫٦) بيفضل.
#   ‏على الغسيل: ١٫٠-١٫٢ -- KDOQI 2020؛ الغسيل نفسه بيسحب بروتين.
#   ‏الأطفال لأ: مابيتنزلوش تحت احتياج النمو، ده قرار أخصائي أطفال.
KIDNEY_PRE_DIALYSIS_MAX = 0.8
KIDNEY_DIALYSIS_RANGE = (1.0, 1.2)
_KIDNEY_PRE_DIALYSIS = ("مرض الكلى المزمن - مرحلة 1-2", "مرض الكلى المزمن - مرحلة 3-5 (قبل الغسيل)",
                        "الفشل الكلوي المزمن")


def kidney_rate(rate, symptoms, age=None):
    """‏الجرام/كجم لمريض الكلى، أو None لو مش كلى (أو طفل)."""
    symptoms = symptoms or []
    try:
        if 0 < float(age) < 18:
            return None
    except (TypeError, ValueError):
        pass
    if "غسيل كلوي" in symptoms:
        low, high = KIDNEY_DIALYSIS_RANGE
        return min(max(rate, low), high)
    if any(c in symptoms for c in _KIDNEY_PRE_DIALYSIS):
        return min(rate, KIDNEY_PRE_DIALYSIS_MAX)
    return None


def kidney_note(per_kg, symptoms, age=None, weight=None, is_ar=True):
    """‏سطر على الورقة: البروتين اتحسب على مرحلة الكلى، وإلا None."""
    try:
        rate = kidney_rate(float(per_kg or 0), symptoms, age)
    except (TypeError, ValueError):
        rate = None
    if rate is None:
        return None
    try:
        grams = int(round(float(weight or 0) * rate))
    except (TypeError, ValueError):
        grams = 0
    dialysis = "غسيل كلوي" in (symptoms or [])
    if is_ar:
        why = ("على الغسيل الكلوي (KDOQI 2020: ١٫٠-١٫٢)، لأن الغسيل بيسحب بروتين" if dialysis else
               "قبل الغسيل الكلوي (KDIGO 2024: ٠٫٨ كحد أعلى)، لأن البروتين الزيادة بيتعب الكلى")
        return "‏البروتين %.1f جم/كجم%s %s." % (rate, (" = %d جم" % grams) if grams else "", why)
    why = ("on dialysis (KDOQI 2020: 1.0-1.2), because dialysis removes protein" if dialysis else
           "before dialysis (KDIGO 2024: at most 0.8), because extra protein strains the kidneys")
    return "Protein %.1f g/kg%s %s." % (rate, (" = %d g" % grams) if grams else "", why)


def rate_with_meds(per_kg, symptoms, age=None):
    """‏الجرام/كجم بعد مراعاة أدوية العميل. بترجّع (الرقم, اتغيّر؟).

    ‏دالة واحدة بتتنادى من المحرك ومن الورقة. كانوا اتنين قبل كده
    والنتيجة إن الورقة طبعت رقم والجدول اتبنى على رقم تاني.
    """
    try:
        rate = float(per_kg or 0)
    except (TypeError, ValueError):
        return 0.0, False
    if rate <= 0:
        return rate, False
    kidney = kidney_rate(rate, symptoms, age)
    if kidney is not None:
        return kidney, False
    if not on_glp1(symptoms):
        return rate, False
    try:
        years = float(age)
    except (TypeError, ValueError):
        years = None
    if years is not None and 0 < years < GLP1_MIN_AGE:
        return rate, False
    if rate >= GLP1_FLOOR_PER_KG:
        return rate, False
    return GLP1_FLOOR_PER_KG, True


def glp1_note(per_kg, symptoms, age=None, weight=None, is_ar=True):
    """‏سطر على الورقة لو الجرام/كجم اترفع عشان الإبرة، وإلا None."""
    rate, raised = rate_with_meds(per_kg, symptoms, age)
    if not raised:
        return None
    try:
        grams = int(round(float(weight or 0) * rate))
    except (TypeError, ValueError):
        grams = 0
    tail = (" = %d جم" % grams) if grams else ""
    tail_en = (" = %d g" % grams) if grams else ""
    if is_ar:
        return ("‏البروتين اترفع لـ%.1f جم/كجم%s عشان إبرة التخسيس: "
                "النزول السريع بياخد عضل، والحجم الصغير لازم يبقى بروتين "
                "الأول." % (rate, tail))
    return ("Protein was raised to %.1f g/kg%s because of the weight-loss "
            "injection: rapid loss costs lean mass, and the smaller meal has "
            "to lead with protein." % (rate, tail_en))
