# -*- coding: utf-8 -*-
"""‏يخلّي بروتين اليوم يوصل للمستهدف، بدل ما الورقة تقول رقم والأكل يدي غيره.

المشكلة اللي الملف ده موجود عشانها
──────────────────────────────────
‏الورقة بتطبع "بروتين: ١٦٢ جم (١.٨ جم/كجم)" -- ده **وصفة**، محسوبة من
وزن العميل. والأكل اللي في الجدول بيدي حاجة تانية خالص. قِسْتها على
أربع حالات حقيقية:

    ذكر ٩٠ كجم، هدف ١٦٢ جم   ->  الأسبوع ١٠٨ إلى ١٧٣   (ناقص ٣٣٪)
    أنثى ٨٢ كجم، هدف ١٣١ جم   ->  الأسبوع  ٨٦ إلى ١٤٨   (ناقص ٣٤٪)
    أنثى ٩٥ كجم، هدف ١٥٢ جم   ->  الأسبوع  ٧٨ إلى ١٤٤   (ناقص ٤٩٪)
    ذكر ٧٠ كجم عضل، هدف ١٤٠   ->  الأسبوع ٢١١ إلى ٢٥٧   (زايد ٨٤٪)

‏ليه بيحصل: وجبات القاعدة حصصها ثابتة، وبتتكبّر أو تتصغّر بمعامل واحد
عشان توصل لسعرات اليوم. والمعامل بيشد **السعرات والبروتين مع بعض**.
فيوم التدوير المنخفض بروتينه بينزل معاه، ويوم التضخيم بروتينه بيطلع
معاه. والتدوير نفسه مبني على مبدأ "البروتين ثابت والكارب هو اللي
يتأرجح" -- وهو ثابت في الوصفة بس، الأكل مابيلتزمش.

‏ويوم الـ٧٨ جم في عجز هو بالظبط اليوم اللي العميل بيفقد فيه عضل.

ليه الترتيب لوحده مش حل
───────────────────────
‏أول حاجة جرّبتها: نوزّع التركيبات على الأيام بحيث التركيبة الأعلى
بروتيناً تقع على اليوم الأقل سعرات. قِسْت كثافة البروتين (جرام لكل
سعرة) في قاعدة الأكل كلها:

    المتاح في القاعدة   ٠.٠٦٨ إلى ٠.٠٧٩ جم/سعرة
    المطلوب ليوم ١٥٣٠ سعرة و١٦٢ جم   ٠.١٠٦ جم/سعرة

‏يعني **مافيش ترتيب** بيوصل: أعلى تركيبة في القاعدة على أعلى يوم
بتطلّع ١٢١ جم والمطلوب ١٦٢. الأكل نفسه مش كفاية بروتين للوصفة دي.

الحل: زيادة بروتين، ومقابلها نقص من الأقل بروتيناً
──────────────────────────────────────────────────
‏ده اللي أخصائي التغذية بيعمله بإيده: اليوم ناقص بروتين، يزوّد بياض
بيض أو تونة بالماء، ويقلّل النشوية. والحسبة لازم تبص للاتنين مع بعض،
لأن الزيادة سعراتها بتخرج من مكان تاني:

    خانة بروتين ناقصة          G
    كثافة البروتين في الزيادة  dP  (بياض البيض ٠.٢١ جم/سعرة)
    كثافة البروتين في المقتطع  dS  (طبق مختلط ~٠.٠٧٥)

    لو زوّدنا G بروتين، سعراتها G/dP، وشِلنا نفس السعرات من طبق
    كثافته dS، نكون خسّرنا (G/dP)×dS بروتين. فالصافي:

        الصافي = G × (1 - dS/dP)

    ومع dS=٠.٠٧٥ وdP=٠.٢١ الصافي = ٠.٦٤ × G. يعني عشان نسد خانة G
    لازم نزوّد G/٠.٦٤ -- والمعادلة دي هي اللي الملف بيحلها.

‏والزيادة بتتقطع من **أقل خانة كثافة بروتين** في اليوم، وهي بالتعريف
الخانة النشوية (مافيش أرقام كارب في القاعدة، فالكثافة هي أحسن دليل
متاح).

حدود مقصودة
───────────
  • ‏الزيادة أكلة حقيقية بحصة معقولة، وفوق ٢٥٠ جم مابنزوّدش أكتر --
    بنسد اللي نقدر عليه ونقول للدكتور الباقي.
  • ‏الزيادة لازم تعدّي حالات العميل زي أي أكل تاني. مافيش استثناء.
  • ‏اليوم اللي بروتينه **زايد** (التضخيم) مابنشيلش منه بروتين:
    مينفعش نلغي أكل من طبق، والزيادة مش خطر. بنقوله الرقم الحقيقي.
"""

import re


# ‏مصادر البروتين للزيادة. الأرقام لكل ١٠٠ جرام، والترتيب بالكثافة:
# الأعلى كثافة الأول عشان السعرات المقتطعة تبقى أقل.
#
# ‏والتلاتة من الـ٤١ صنف اللي بيعدّوا الـ٦٥ حالة كلها -- فمهما كانت
# حالات العميل، فيه مصدر بيملا الخانة.
SOURCES = [
    # ‏العدّ بيتعمل في plan_engine بنفس دالة توزيع الوجبات
    # (_main_base)، مش بتوكن من عندي: جرّبت توكن ("تونة") والدالة
    # بتحوّلها "سمك"، فالعدّ ماشافش أطباق السمك في الطابور والتكرار
    # طلع ٥. المقياس لازم يبقى هو نفسه في المكانين.
    {"ar": "تونة بالماء", "en": "tuna in water", "cal": 100, "p": 23,
     "emoji": "🐟", "token": "تونة"},
    {"ar": "بياض بيض", "en": "egg whites", "cal": 52, "p": 11,
     "emoji": "🥚", "token": "بيض"},
    {"ar": "صدر دجاج مشوي", "en": "grilled chicken breast", "cal": 165,
     "p": 31, "emoji": "🍗", "token": "دجاج"},
]

# ‏أقصى حصة للزيادة الواحدة. فوق كده بقى رقم على ورق مش أكل.
MAX_GRAMS = 250

# ‏أقصى عدد أيام في الأسبوع للمصدر الواحد. نفس الحد اللي توزيع
# الوجبات ماشي عليه (_spread_by_base) -- ٣ من ٧.
MAX_WEEK_USES = 3

# ‏الخانة دي مقفولة لو الفرق أقل من كده. البروتين مش رقم دقيق لدرجة
# إن ٥ جرام فرق يستاهل نغيّر الطبق.
TOL_G = 8
TOL_PCT = 0.07


def _density(cal, protein):
    return (float(protein) / float(cal)) if cal else 0.0


def pick_source(is_safe, turn=0):
    """‏مصدر بروتين بيعدّي حالات العميل، **بالتدوير على الأيام**.

    ‏turn = رقم اليوم. من غيره كانت بتختار أول مصدر آمن كل يوم،
    والنتيجة تونة ١٧٥-٢٥٠ جم **ستة أيام من سبعة** -- أخصائي تغذية
    مايعملش كده، والعميل مش هيكمّل أسبوع على نفس الصنف.
    """
    safe = [s for s in SOURCES if is_safe(s["ar"])]
    if not safe:
        return None
    return safe[int(turn) % len(safe)]


def grams_needed(gap_g, source, trim_density):
    """‏كام جرام من المصدر عشان نسد خانة gap_g **بعد** حساب المقتطع.

    ‏بترجّع (جرامات, سعرات الزيادة, الصافي اللي هيتحقق) -- والتلاتة
    مقرّبين لأرقام تنفع تتكتب على ورقة.
    """
    dp = _density(source["cal"], source["p"])
    if dp <= 0:
        return 0, 0, 0.0
    # ‏الصافي لكل جرام من المصدر: بروتينه ناقص اللي بيضيع من المقتطع
    net_per_gram = (source["p"] / 100.0) - (source["cal"] / 100.0) * trim_density
    if net_per_gram <= 0:
        # ‏المقتطع كثافته أعلى من المصدر -- الزيادة بتضر مش بتنفع
        return 0, 0, 0.0
    grams = gap_g / net_per_gram
    grams = max(0, min(MAX_GRAMS, int(round(grams / 5.0) * 5)))
    if grams <= 0:
        return 0, 0, 0.0
    return (grams,
            grams * source["cal"] / 100.0,
            grams * net_per_gram)


def shortfall(actual_p, target_p):
    """‏الخانة الناقصة بالجرام، أو صفر لو اليوم مظبوط أو زايد."""
    if not target_p or target_p <= 0:
        return 0.0
    gap = float(target_p) - float(actual_p)
    if gap <= max(TOL_G, target_p * TOL_PCT):
        return 0.0
    return gap


def plan_topup(actual_p, target_p, slots, is_safe, turn=0, used=None):
    """‏يرجّع خطة الزيادة لليوم، أو None لو مش محتاج/مش ممكن.

    slots: {اسم الخانة: (سعراتها, بروتينها)} -- اللي ينفع يتقطع منها.

    ‏بترجّع ديكشنري: المصدر، الجرامات، سعرات الزيادة، الخانة اللي
    هيتقطع منها، السعرات المقتطعة، والصافي المتوقّع.
    """
    gap = shortfall(actual_p, target_p)
    if gap <= 0:
        return None
    safe = [s for s in SOURCES if is_safe(s["ar"])]
    if not safe:
        return None
    # ‏الترتيب: اللي بالدور الأول (عشان الأسبوع ما يبقاش صنف واحد)،
    # وبعده الباقي -- فلو اللي بالدور مش هيسد الخانة، بنكمّل عليه.
    #
    # ‏الحد بالجرامات (٢٥٠) بيظلم المصدر الأقل كثافة: ٢٥٠ جم بياض بيض
    # بتدي ٢٧.٥ جم بروتين بس، و٢٥٠ جم صدر دجاج بتدي ٧٧.٥. فاليوم اللي
    # خانته كبيرة كان بينزل ١.٢٢ جم/كجم لأن الدور وقع على بياض البيض.
    start = int(turn) % len(safe)
    order = safe[start:] + safe[:start]
    # ‏والأقل استخداماً الأول. من غير ده الرجوع للمصدر الأكثف كان
    # بيحط نفس الصنف في نفس الخانة **خمس مرات في الأسبوع** -- والطقم
    # مسكها (اختبار تكرار المكوّن في الخانة). التنويع بيتقدّم على
    # الدور، والسد بيتقدّم على الاتنين.
    # ‏حد صارم على التكرار: مصدر واحد مايزيدش عن MAX_WEEK_USES في
    # الأسبوع.
    #
    # ‏ليه صارم ومش ترتيب بس: الرجوع للمصدر الأكثف (اللي بيسد الخانة)
    # كان بيحط صدر الدجاج في نفس الخانة **خمس مرات في الأسبوع**،
    # والطقم مسكها. والاختبار على حق: لو الزيادة دجاج خمس أيام، العميل
    # بياكل دجاج خمس أيام -- والتنويع شرط التزام مش تجميل.
    #
    # ‏وتلات مصادر × تلات مرات = تسع خانات لسبع أيام، فالحد دايماً
    # قابل للتحقيق لو التلاتة آمنين. ولو الحد خلّى المصدر المتاح
    # مايسدّش الخانة كلها، بناخد اللي نقدر عليه والورقة بتقول الباقي.
    used = used or {}
    under = [src for src in order
             if used.get(src["ar"], 0) < MAX_WEEK_USES]
    if under:
        order = under
    order.sort(key=lambda src: used.get(src["ar"], 0))

    # ‏المقتطع من الخانات الأقل كثافة بروتين (النشوية بالتعريف)،
    # **وأكتر من خانة لو لزم**.
    #
    # ‏أول نسخة كانت بتقطع من خانة واحدة بحد نص سعراتها، والحد ده كان
    # هو اللي بيوقف الإصلاح: أنثى ٩٥ كجم هدفها ١٥٢ جم فضل عندها يوم
    # ٩٧ جم (ناقص ٣٦٪) -- مش لأن الحساب غلط، لأن مافيش سعرات كفاية
    # في طبق واحد. الأسبوع كله بقى محتاج طبقين.
    usable = sorted(
        ((name, cal, p) for name, (cal, p) in slots.items() if cal > 0),
        key=lambda row: _density(row[1], row[2]))
    if not usable:
        return None

    def _trims(want_cal):
        """‏يوزّع want_cal سعرة على الخانات، نص كل خانة بالكتير."""
        out, left = [], float(want_cal)
        for name, cal, protein in usable:
            if left <= 0:
                break
            take = min(cal * 0.5, left)
            if take <= 0:
                continue
            out.append((name, take, _density(cal, protein)))
            left -= take
        return out, left

    def _solve(src):
        """‏يحل التشابك لمصدر واحد: الجرامات بتحدّد السعرات المقتطعة،
        والمقتطع بيحدّد الصافي، والصافي بيحدّد الجرامات. تلات لفّات."""
        blended = _density(usable[0][1], usable[0][2])
        g = c = 0
        n = 0.0
        tr = []
        for _ in range(3):
            g, c, _ = grams_needed(gap, src, blended)
            if g <= 0:
                return None
            tr, _left = _trims(c)
            if not tr:
                return None
            paid = sum(cal for _nm, cal, _d in tr)
            if paid <= 0:
                return None
            blended = sum(cal * d for _nm, cal, d in tr) / paid
            # ── الجرامات تتسقّف على اللي الأطباق تقدر تدفعه ──
            #
            # ‏الغلطة اللي كانت هنا: كنت بسقّف السعرات المدفوعة
            # (c = min(c, paid)) وبسيب الجرامات زي ما هي. فاليوم كان
            # بيزوّد بروتين سعراته أكتر من اللي اتقطع، ويكسب الفرق من
            # فراغ -- والطقم مسكها: يومين من ١٦٨ بعدوا ١٢٪ عن هدفهم،
            # والمقيس قبل كده صفر.
            if paid < c:
                g = int(round((paid / (src["cal"] / 100.0)) / 5.0) * 5)
                if g <= 0:
                    return None
                tr, _left = _trims(g * src["cal"] / 100.0)
                if not tr:
                    return None
            c = g * src["cal"] / 100.0
            n = g * src["p"] / 100.0 - sum(cal * d for _nm, cal, d in tr)
        return (g, c, n, tr) if (g > 0 and n > 0) else None

    # ‏أول مصدر بيسد الخانة فعلاً؛ وإلا أحسن واحد متاح
    best = None
    for src in order:
        got = _solve(src)
        if not got:
            continue
        if got[2] >= gap * 0.9:
            source, (grams, add_cal, net, trims) = src, got
            break
        if best is None or got[2] > best[1][2]:
            best = (src, got)
    else:
        if best is None:
            return None
        source, (grams, add_cal, net, trims) = best
    return {
        "source": source,
        "grams": grams,
        "add_cal": add_cal,
        "add_p": grams * source["p"] / 100.0,
        "trims": [(name, cal) for name, cal, _d in trims],
        "trim_slot": trims[0][0],
        "trim_cal": add_cal,
        "net_p": net,
        "gap": gap,
        "closed": net >= gap * 0.9,
    }


def line(topup, is_ar=True):
    """‏سطر الزيادة زي ما بيتكتب في الوجبة."""
    source = topup["source"]
    name = source["ar"] if is_ar else source["en"]
    unit = "جم" if is_ar else "g"
    # ‏إيموجي المصدر نفسه. كان 🥚 لكل المصادر، فصدر الدجاج كان بيطلع
    # على الورقة برسمة بيضة.
    return "%s %s %d%s" % (source.get("emoji", "🥚"), name,
                           topup["grams"], unit)


def _density(cal, protein):
    return (float(protein) / float(cal)) if cal else 0.0


def pick_source(is_safe, turn=0):
    """‏مصدر بروتين بيعدّي حالات العميل، **بالتدوير على الأيام**.

    ‏turn = رقم اليوم. من غيره كانت بتختار أول مصدر آمن كل يوم،
    والنتيجة تونة ١٧٥-٢٥٠ جم **ستة أيام من سبعة** -- أخصائي تغذية
    مايعملش كده، والعميل مش هيكمّل أسبوع على نفس الصنف.
    """
    safe = [s for s in SOURCES if is_safe(s["ar"])]
    if not safe:
        return None
    return safe[int(turn) % len(safe)]


def grams_needed(gap_g, source, trim_density):
    """‏كام جرام من المصدر عشان نسد خانة gap_g **بعد** حساب المقتطع.

    ‏بترجّع (جرامات, سعرات الزيادة, الصافي اللي هيتحقق) -- والتلاتة
    مقرّبين لأرقام تنفع تتكتب على ورقة.
    """
    dp = _density(source["cal"], source["p"])
    if dp <= 0:
        return 0, 0, 0.0
    # ‏الصافي لكل جرام من المصدر: بروتينه ناقص اللي بيضيع من المقتطع
    net_per_gram = (source["p"] / 100.0) - (source["cal"] / 100.0) * trim_density
    if net_per_gram <= 0:
        # ‏المقتطع كثافته أعلى من المصدر -- الزيادة بتضر مش بتنفع
        return 0, 0, 0.0
    grams = gap_g / net_per_gram
    grams = max(0, min(MAX_GRAMS, int(round(grams / 5.0) * 5)))
    if grams <= 0:
        return 0, 0, 0.0
    return (grams,
            grams * source["cal"] / 100.0,
            grams * net_per_gram)


def shortfall(actual_p, target_p):
    """‏الخانة الناقصة بالجرام، أو صفر لو اليوم مظبوط أو زايد."""
    if not target_p or target_p <= 0:
        return 0.0
    gap = float(target_p) - float(actual_p)
    if gap <= max(TOL_G, target_p * TOL_PCT):
        return 0.0
    return gap


def plan_topup(actual_p, target_p, slots, is_safe, turn=0, used=None):
    """‏يرجّع خطة الزيادة لليوم، أو None لو مش محتاج/مش ممكن.

    slots: {اسم الخانة: (سعراتها, بروتينها)} -- اللي ينفع يتقطع منها.

    ‏بترجّع ديكشنري: المصدر، الجرامات، سعرات الزيادة، الخانة اللي
    هيتقطع منها، السعرات المقتطعة، والصافي المتوقّع.
    """
    gap = shortfall(actual_p, target_p)
    if gap <= 0:
        return None
    safe = [s for s in SOURCES if is_safe(s["ar"])]
    if not safe:
        return None
    # ‏الترتيب: اللي بالدور الأول (عشان الأسبوع ما يبقاش صنف واحد)،
    # وبعده الباقي -- فلو اللي بالدور مش هيسد الخانة، بنكمّل عليه.
    #
    # ‏الحد بالجرامات (٢٥٠) بيظلم المصدر الأقل كثافة: ٢٥٠ جم بياض بيض
    # بتدي ٢٧.٥ جم بروتين بس، و٢٥٠ جم صدر دجاج بتدي ٧٧.٥. فاليوم اللي
    # خانته كبيرة كان بينزل ١.٢٢ جم/كجم لأن الدور وقع على بياض البيض.
    start = int(turn) % len(safe)
    order = safe[start:] + safe[:start]
    # ‏والأقل استخداماً الأول. من غير ده الرجوع للمصدر الأكثف كان
    # بيحط نفس الصنف في نفس الخانة **خمس مرات في الأسبوع** -- والطقم
    # مسكها (اختبار تكرار المكوّن في الخانة). التنويع بيتقدّم على
    # الدور، والسد بيتقدّم على الاتنين.
    used = used or {}
    order.sort(key=lambda src: used.get(src["ar"], 0))

    # ‏المقتطع من الخانات الأقل كثافة بروتين (النشوية بالتعريف)،
    # **وأكتر من خانة لو لزم**.
    #
    # ‏أول نسخة كانت بتقطع من خانة واحدة بحد نص سعراتها، والحد ده كان
    # هو اللي بيوقف الإصلاح: أنثى ٩٥ كجم هدفها ١٥٢ جم فضل عندها يوم
    # ٩٧ جم (ناقص ٣٦٪) -- مش لأن الحساب غلط، لأن مافيش سعرات كفاية
    # في طبق واحد. الأسبوع كله بقى محتاج طبقين.
    usable = sorted(
        ((name, cal, p) for name, (cal, p) in slots.items() if cal > 0),
        key=lambda row: _density(row[1], row[2]))
    if not usable:
        return None

    def _trims(want_cal):
        """‏يوزّع want_cal سعرة على الخانات، نص كل خانة بالكتير."""
        out, left = [], float(want_cal)
        for name, cal, protein in usable:
            if left <= 0:
                break
            take = min(cal * 0.5, left)
            if take <= 0:
                continue
            out.append((name, take, _density(cal, protein)))
            left -= take
        return out, left

    def _solve(src):
        """‏يحل التشابك لمصدر واحد: الجرامات بتحدّد السعرات المقتطعة،
        والمقتطع بيحدّد الصافي، والصافي بيحدّد الجرامات. تلات لفّات."""
        blended = _density(usable[0][1], usable[0][2])
        g = c = 0
        n = 0.0
        tr = []
        for _ in range(3):
            g, c, _ = grams_needed(gap, src, blended)
            if g <= 0:
                return None
            tr, _left = _trims(c)
            if not tr:
                return None
            paid = sum(cal for _nm, cal, _d in tr)
            if paid <= 0:
                return None
            blended = sum(cal * d for _nm, cal, d in tr) / paid
            # ── الجرامات تتسقّف على اللي الأطباق تقدر تدفعه ──
            #
            # ‏الغلطة اللي كانت هنا: كنت بسقّف السعرات المدفوعة
            # (c = min(c, paid)) وبسيب الجرامات زي ما هي. فاليوم كان
            # بيزوّد بروتين سعراته أكتر من اللي اتقطع، ويكسب الفرق من
            # فراغ -- والطقم مسكها: يومين من ١٦٨ بعدوا ١٢٪ عن هدفهم،
            # والمقيس قبل كده صفر.
            if paid < c:
                g = int(round((paid / (src["cal"] / 100.0)) / 5.0) * 5)
                if g <= 0:
                    return None
                tr, _left = _trims(g * src["cal"] / 100.0)
                if not tr:
                    return None
            c = g * src["cal"] / 100.0
            n = g * src["p"] / 100.0 - sum(cal * d for _nm, cal, d in tr)
        return (g, c, n, tr) if (g > 0 and n > 0) else None

    # ‏أول مصدر بيسد الخانة فعلاً؛ وإلا أحسن واحد متاح
    best = None
    for src in order:
        got = _solve(src)
        if not got:
            continue
        if got[2] >= gap * 0.9:
            source, (grams, add_cal, net, trims) = src, got
            break
        if best is None or got[2] > best[1][2]:
            best = (src, got)
    else:
        if best is None:
            return None
        source, (grams, add_cal, net, trims) = best
    return {
        "source": source,
        "grams": grams,
        "add_cal": add_cal,
        "add_p": grams * source["p"] / 100.0,
        "trims": [(name, cal) for name, cal, _d in trims],
        "trim_slot": trims[0][0],
        "trim_cal": add_cal,
        "net_p": net,
        "gap": gap,
        "closed": net >= gap * 0.9,
    }


def line(topup, is_ar=True):
    """‏سطر الزيادة زي ما بيتكتب في الوجبة."""
    source = topup["source"]
    name = source["ar"] if is_ar else source["en"]
    unit = "جم" if is_ar else "g"
    # ‏إيموجي المصدر نفسه. كان 🥚 لكل المصادر، فصدر الدجاج كان بيطلع
    # على الورقة برسمة بيضة.
    return "%s %s %d%s" % (source.get("emoji", "🥚"), name,
                           topup["grams"], unit)


# ‏الزيادة **إضافة** مش هوية الطبق. الفرق ده مهم لأن توزيع الأسبوع
# بيتقاس بمكوّن الطبق الأساسي (_main_base في plan_engine)، واللي
# بيرجع للنص الكامل لو أول صنف مش معروف. فطبق زي "طاجن خضار" مع
# زيادة دجاج كان بيتحسب "دجاج" -- والأسبوع بقى ٥ أيام دجاج في عين
# الاختبار، والطقم مسكها.
#
# ‏الحذف دقيق بالقصد: الشكل اللي line() بتطلّعه بالظبط، وفي آخر النص
# بس. طبق حقيقي آخره "صدر دجاج مشوي 150جم" مابيتلمسش -- الإيموجي
# والترتيب هما الفرق.
_TAIL = re.compile(
    r"\s*\+\s*(?:%s)\s+\d+\s*(?:جم|g)\s*$"
    % "|".join(re.escape("%s %s" % (s.get("emoji", ""), s["ar"]))
               for s in SOURCES))


def strip_topup(text):
    """‏نص الوجبة من غير سطر الزيادة، للمقارنات اللي بتخص الطبق نفسه."""
    return _TAIL.sub("", str(text or ""))


# ═══════════════════════════════════════════════════════════════════════
#  تنزيل البروتين لمريض الكلى (٧ ديسمبر)
# ═══════════════════════════════════════════════════════════════════════
#
# ‏هدف الكلى ٠٫٨ جم/كجم (protein_need.kidney_rate)، وأسبوع عميل ٨٠ كجم على
# ٢٠٠٠ سعرة طلع ٩٧-٢٢٢ جم. الترتيب بالكثافة مش كفاية: أقل وجبات المطابخ كثافة
# حوالي ٠٫٠٥ جم/سعرة والهدف ٠٫٠٣٢، والتكبير للسعرات بيكبّر البروتين معاه.
#
# ‏فالصنف الكثيف (فراخ، سمك، بيض، جبن) بيصغر، وسعراته بترجع لنشويات في نفس
# الوجبة. رز وعيش ومكرونة بس: البطاطس والبطاطا عاليين بوتاسيوم، وقايمة الكلى
# نفسها بتحذّر من "بطاطا كتير".
_DENSE = 0.08                 # ‏جم بروتين لكل سعرة: البيض ٠٫٠٨٤، صدر الفراخ ~٠٫٣
_DENSE_SECOND = 0.05
# ‏بالترتيب: الرز الأول (~٢٫٧ جم بروتين لكل ١٠٠جم) والعيش آخر (~٩). وكل واحد ليه
# سقف: من غيره السعرات كانت بتتكوّم على العيش لحد ٤٤٠ جم (٤٨ جم بروتين).
_KIDNEY_STARCH = ((("ارز", "أرز", "رز"), 300), (("مكرونة", "معكرونة"), 300),
                  (("خبز", "عيش", "توست"), 150))
_MIN_GRAMS = 60
_SLOTS = ("lunch", "dinner", "breakfast", "meal1", "meal2", "iftar", "suhoor")


def _item_macros(text):
    import meal_macros
    r = meal_macros.macros(text)
    return float(r.get("cal") or 0), float(r.get("p") or 0)


def _trim_meal(text, over_p, min_density=None):
    """‏بيصغّر أصناف البروتين لحد ما يشيل over_p جرام. بيرجّع (النص, اتشال بروتين, اتشال سعرات)."""
    import portion_scale as ps
    removed_p = removed_cal = 0.0
    items = ps.meal_items(text)
    dense = []
    for it in items:
        cal, p = _item_macros(it["text"])
        if cal > 0 and p / cal >= (min_density or _DENSE) and it["qty"] and it["unit"] in ("جم", "جرام", ""):
            dense.append((p, cal, it))
    for p, cal, it in sorted(dense, key=lambda x: -x[0]):
        need = over_p - removed_p
        if need <= 0:
            break
        qty, grams = float(it["qty"]), it["unit"] != ""
        floor = _MIN_GRAMS if grams else 1
        new = max(floor, qty - need / (p / qty))
        new = round(new / 10.0) * 10 if grams else int(-(-new // 1))
        if new >= qty:
            continue
        out = ps.set_item_qty(text, it["index"], new)
        if not out:
            continue
        text = out
        removed_p += (qty - new) * p / qty
        removed_cal += (qty - new) * cal / qty
    return text, removed_p, removed_cal


def _give_back(text, cal, starch=None):
    """‏بيرجّع السعرات للرز أو العيش أو المكرونة اللي في الوجبة. بيرجّع (النص, اللي اترجع)."""
    import portion_scale as ps
    from meal_database import normalize_ar
    given = 0.0
    for words, cap in starch or _KIDNEY_STARCH:
        for it in ps.meal_items(text):
            if cal - given <= 1:
                return text, given
            if it["unit"] not in ("جم", "جرام") or not it["qty"]:
                continue
            if not any(normalize_ar(w) in normalize_ar(it["name"]) for w in words):
                continue
            icl, _ip = _item_macros(it["text"])
            qty = float(it["qty"])
            if icl <= 0:
                continue
            per_g = icl / qty
            new = min(qty + (cal - given) / per_g, max(qty, min(cap, qty * 2)))
            new = int(new // 10) * 10
            if new <= qty:
                continue
            out = ps.set_item_qty(text, it["index"], new)
            if out:
                text = out
                given += (new - qty) * per_g
    return text, given


_OIL = "🫒 زيت زيتون %d ملعقة"
_OIL_CAL = 124                # ‏الملعقة في جدول الأكل (١٤ جم)
_OIL_MAX = 2                  # ‏في الوجبة


def _add_oil(text, cal, is_safe):
    """‏اللي فضل من السعرات بيتحط زيت زيتون: سعرات من غير بروتين، وده اللي
    KDOQI 2020 بيقوله لمريض الكلى (٢٥-٣٥ سعرة/كجم). من غيره الأيام نزلت ٣٠٪
    تحت هدفها لما البروتين اتشال. بيرجّع (النص, اللي اتحط)."""
    import portion_scale as ps
    if "زيت" in text:
        return text, 0.0
    spoons = min(_OIL_MAX, int(round(cal / _OIL_CAL)))
    if spoons < 1:
        return text, 0.0
    out = ps.add_item(text, _OIL % spoons)
    if not out or (is_safe and not is_safe(out)):
        return text, 0.0
    return out, spoons * _OIL_CAL


# ‏البطاطس والبطاطا في الكلى المتقدمة والغسيل (صاحب المشروع، ٢٨ ديسمبر: "قلّل
# البطاطس والبطاطا لمرضى الكلى"). National Kidney Foundation، "Potassium in Your CKD
# Diet": الحصة نص كوب (~١٠٠ جم)، وأكتر من ٢٠٠ مجم بوتاسيوم في الحصة يبقى عالي.
_POTATO_MAX = 100
_POTATO_SWAP = ("🍚 أرز أبيض مطبوخ %dجم", "🍚 أرز بني مطبوخ %dجم")


def limit_potato(day, is_safe=None):
    """‏بيقصّر البطاطس لحصة صغيرة، ويحط رز مكانها في الغدا والعشا. بيعدّل day."""
    import portion_scale as ps
    for k in [k for k in day if (k in _SLOTS or k.startswith("snack")) and isinstance(day[k], str)]:
        text, cut = strip_topup(day[k]), 0.0
        tail = day[k][len(text):]
        for it in ps.meal_items(text):
            # ‏أول الاسم بس: "طاجن بطاطس باللحمة" طبق مش بطاطس
            if not re.match(r"\W*(?:ال)?(?:بطاطس|بطاطا|بطاطة)", it["name"]) or \
                    it["unit"] not in ("جم", "جرام") or not it["qty"] or float(it["qty"]) <= _POTATO_MAX:
                continue
            out = ps.set_item_qty(text, it["index"], _POTATO_MAX)
            if out:
                text = out
                cut += _item_macros(it["text"])[0] * (1 - _POTATO_MAX / float(it["qty"]))
        if not cut:
            continue
        text, back = _give_back(text, cut)
        for item in _POTATO_SWAP if k in _SLOTS and k not in _FILL_BREAKFAST and "أرز" not in text else ():
            grams = min(300, int(round((cut - back) / _item_macros(item % 100)[0] * 10)) * 10)
            if grams < 50:
                break
            out = ps.add_item(text, item % grams)
            if out and (not is_safe or is_safe(out)):
                text = out
                break
        day[k] = text + tail


def day_protein(day):
    """‏بروتين اليوم من الأكل المكتوب."""
    import meal_macros
    return sum(float(meal_macros.macros(day[k]).get("p") or 0) for k in day
               if (k in _SLOTS or k.startswith("snack")) and isinstance(day[k], str))


def trim_for_kidney(day, target_p, slack=0.10, is_safe=None):
    """‏بيوصّل بروتين اليوم لـ target_p (+١٠٪) ويحافظ على السعرات. بيعدّل day في مكانه.
    is_safe: الوجبة بعد إضافة الزيت لازم تعدّي حالات العميل وممنوعاته."""
    import meal_macros
    if not target_p:
        return
    slots = [k for k in _SLOTS if day.get(k)] + sorted(k for k in day if k.startswith("snack") and day.get(k))
    total_p = sum(float(meal_macros.macros(day[k]).get("p") or 0) for k in day
                  if k in _SLOTS or k.startswith("snack"))
    over = total_p - target_p * (1 + slack)
    owed = 0.0
    # ‏التانية بس لو الأولى مكفّتش: الحمص والفول (~٠٫٠٥٥) -- يوم فيه حمص مرتين
    # فضل ١٠٧ جم (١٫٣٤ جم/كجم) بعد ما الفراخ والبيض وصلوا لأقل كمية.
    for min_density in (_DENSE, _DENSE_SECOND):
        for k in slots:
            if over <= 0:
                break
            text, rp, rc = _trim_meal(day[k], over, min_density)
            text, back = _give_back(text, rc)
            day[k] = text
            over -= rp
            owed += rc - back
    for k in slots:
        if owed <= 1:
            break
        day[k], back = _give_back(day[k], owed)
        owed -= back
    for k in ("lunch", "dinner", "breakfast", "meal1", "meal2", "iftar", "suhoor"):
        if owed < _OIL_CAL / 2:
            break
        if day.get(k):
            day[k], back = _add_oil(day[k], owed, is_safe)
            owed -= back


# ═══════════════════════════════════════════════════════════════════════
#  حصص البروتين لباقي العملاء (٨ ديسمبر)
# ═══════════════════════════════════════════════════════════════════════
#
# ‏عميل ٩٢ كجم تخسيس على ٢٢١٧ سعرة، هدفه ١٢٤ جم بروتين، خد ١٧٠-٢٦٩ جم في
# اليوم و"صدر دجاج ٣٩٠جم + أرز ٢٦٠جم" في الغدا: معامل التكبير بيشد البروتين
# مع السعرات. القص بتاع الكلى فوق اتجرّب على الكل وطلّع مشكلتين: الزيادة
# كلها اتقصت من أول وجبة ("صدر دجاج ٦٠جم" والعشا فضل "سمك ٢٩٠جم")، والسعرات
# اللي ملهاش مكان راحت للعشا فكبّرته (نظام التلات وجبات العشا فيه ٣٠٪)
# أو ضاعت (يوم نزل ١٥٪ تحت هدفه).
#
# ‏فهنا كل وجبة بتتقص لوحدها وسعراتها بترجع فيها هي: رز أو عيش أو بطاطس،
# وبعدين زيت. والقص على قد اللي الوجبة تقدر ترجّعه -- يوم بروتينه أعلى
# شوية أحسن من يوم ناقص سعرات أو عشا مقلوب.

# ‏أكبر حصة لصنف بروتين واحد في وجبة. رقم هندسي مش إكلينيكي، زي ITEM_MAX_G
# في portion_scale: اتقترح في تقييم الموقع (٨ ديسمبر) بمثال "صدر الفراخ
# مايعدّيش ٢٠٠ جم"، وصاحب المشروع قال صلّح.
ITEM_CAP_G = 200
# ‏أقل حصة بعد القص. الكلى ٦٠؛ هنا أعلى عشان الطبق يفضل طبق فراخ.
_ADULT_MIN_GRAMS = 100
# ‏اللي مسموح يضيع من سعرات الوجبة بعد ما ترجع (تقريب لأقرب ١٠ جم).
_LOST_OK = 40
# ‏البيض بالعدد: أقل من بيضتين الطبق مابقاش طبق بيض.
_MIN_COUNT = 2
# ‏جم بروتين لكل ١٠٠ جم (أو للحبة) عشان الصنف يتحسب مصدر بروتين: الكوسة
# والسلطة كثافتهم للسعرة عالية (~٠٫٠٧) فكانت بتتقص هي ومابتشيلش بروتين.
_SOURCE_P = 5
# ‏اليوم بعد القص يفضل جوه ٤٪ من سعراته (الحكم على الخطة ±٥٪).
_CAL_OK = 0.04


# ‏النشويات اللي السعرات بترجع فيها. أوسع من الكلى: البطاطس والبطاطا
# والشوفان ممنوعين هناك عشان البوتاسيوم بس.
_ADULT_STARCH = _KIDNEY_STARCH + ((("بطاطس", "بطاطا"), 300), (("شوفان",), 100))


def _give_back_adult(text, cal):
    return _give_back(text, cal, _ADULT_STARCH)


_TSP_CAL = 44                 # ‏المعلقة الصغيرة في جدول الأكل


def _add_oil_adult(text, cal, is_safe):
    """‏زي _add_oil بس بالمعلقة الصغيرة: التقريب لأقرب معلقة كبيرة كان بيضيّع
    لحد ٦٢ سعرة في كل وجبة، وفي يوم فيه ٣ وجبات اتقصّت ده كان ٨٪ من اليوم."""
    import portion_scale as ps
    if "زيت" in text:
        return text, 0.0
    tsp = min(_OIL_MAX * 3, int(round(cal / _TSP_CAL)))
    if tsp < 1:
        return text, 0.0
    item = _OIL % (tsp // 3) if tsp % 3 == 0 else "🫒 زيت زيتون %d ملعقة صغيرة" % tsp
    out = ps.add_item(text, item)
    if not out or (is_safe and not is_safe(out)):
        return text, 0.0
    return out, _item_macros(item)[0]


_BREAD = "🍞 خبز أسمر %dجم"
_BREAD_CAL_G = 2.93           # ‏خبز أسمر في جدول الأكل: ٢٩٣ سعرة/١٠٠ جم
_BREAD_MAX = 100              # ‏رغيف تقريبًا


def _add_bread(text, cal, is_safe):
    """‏وجبة مالهاش نشويات خالص (سمك + سلطة) كانت بتسيب البروتين زي ما هو:
    مافيش مكان للسعرات غير معلقتين زيت. فبيتحط عيش أسمر لحد رغيف.
    بيرجّع (النص, اللي اتحط)."""
    import portion_scale as ps
    from meal_database import normalize_ar
    norm = normalize_ar(text)
    if any(normalize_ar(w) in norm for words, _cap in _ADULT_STARCH for w in words):
        return text, 0.0
    grams = min(_BREAD_MAX, int(cal / _BREAD_CAL_G // 10) * 10)
    if grams < 30:
        return text, 0.0
    out = ps.add_item(text, _BREAD % grams)
    if not out or (is_safe and not is_safe(out)):
        return text, 0.0
    return out, _item_macros(_BREAD % grams)[0]


def _room(text, is_safe):
    """‏السعرات اللي الوجبة تقدر تاخدها: نشويات لحد سقفها + عيش لو مافيش + زيت."""
    _t, starch = _give_back_adult(text, 1e6)
    starch += _add_bread(text, 1e6, is_safe)[1]
    oil = 0.0
    if "زيت" not in text:
        out = _add_oil_adult(text, _OIL_MAX * _OIL_CAL, is_safe)[0]
        oil = _OIL_MAX * _OIL_CAL if out != text else 0.0
    return starch + oil


def _meal_trim_body(text, over_p, is_safe, min_density=_DENSE, lost_ok=_LOST_OK):
    """‏بيسقّف كل صنف بروتين على ITEM_CAP_G ويشيل over_p، على قد ما الوجبة
    تقدر ترجّع السعرات في نفسها. (النص, اتشال بروتين, سعرات ماترجعتش)."""
    import portion_scale as ps
    room = _room(text, is_safe) + lost_ok
    removed_p = removed_cal = 0.0
    dense = []
    for it in ps.meal_items(text):
        if it["unit"] not in ("جم", "جرام", "") or not it["qty"]:
            continue
        cal, p = _item_macros(it["text"])
        per = p / float(it["qty"]) * (100 if it["unit"] else 1)
        if cal > 0 and p / cal >= min_density and per >= _SOURCE_P:
            dense.append((p, cal, it))
    for p, cal, it in sorted(dense, key=lambda x: -x[0]):
        qty = float(it["qty"])
        grams = it["unit"] != ""
        cap, floor, step = (ITEM_CAP_G, _ADULT_MIN_GRAMS, 10) if grams else (qty, _MIN_COUNT, 1)
        cut = max(qty - cap, (over_p - removed_p) * qty / p)
        cut = min(cut, qty - floor, (room - removed_cal) * qty / cal)
        cut = int(cut // step) * step
        if cut <= 0:
            continue
        out = ps.set_item_qty(text, it["index"], int(qty - cut))
        if not out:
            continue
        text = out
        removed_p += p * cut / qty
        removed_cal += cal * cut / qty
    if removed_cal <= 0:
        return text, 0.0, 0.0
    text, back = _give_back_adult(text, removed_cal)
    text, bread = _add_bread(text, removed_cal - back, is_safe)
    back += bread
    if removed_cal - back >= _TSP_CAL / 2:
        text, oil = _add_oil_adult(text, removed_cal - back, is_safe)
        back += oil
    return text, removed_p, removed_cal - back


def _day_cal(day, slots):
    return sum(_item_macros(day[k])[0] for k in slots)


def _meal_p(day, slots):
    return dict((k, _item_macros(day[k])[1]) for k in slots)


def trim_protein(day, target_p, slack=0.10, is_safe=None):
    """‏بيقرّب بروتين اليوم من target_p (+١٠٪) ويسقّف الصنف الواحد، والقص
    بيتقسم على الوجبات بنسبة بروتين كل واحدة. بيعدّل day في مكانه."""
    if not target_p:
        return
    # ‏نص بس: بعض الأنظمة بتحط في اليوم مفاتيح snack... قيمتها dict، وأول
    # تشغيل للطقم وقع عليها.
    slots = [k for k in _SLOTS if isinstance(day.get(k), str) and day.get(k)] + sorted(
        k for k in day if k.startswith("snack") and isinstance(day.get(k), str) and day.get(k))
    total_p = sum(_meal_p(day, slots).values())
    over = max(0.0, total_p - target_p * (1 + slack))
    # ‏القص الكامل ممكن يسيب اليوم بعيد عن سعراته لو وجباته مالهاش مكان.
    # فلو بعد عن هدفه أكتر من ٤٪ وأكتر مما كان، بنقص أقل؛ ولو مافيش ولا
    # واحدة نفعت، بناخد الأقرب للسعرات.
    want_cal = float(day.get("target_cal") or day.get("goal_cal_day") or 0)
    before = dict((k, day[k]) for k in slots)
    gap0 = abs(_day_cal(day, slots) - want_cal)
    best = None
    for part in (1.0, 0.75, 0.5, 0.25, 0.0):
        _trim_passes(day, slots, total_p - over * part, is_safe)
        gap = abs(_day_cal(day, slots) - want_cal)
        if not want_cal or gap <= max(_CAL_OK * want_cal, gap0 + _LOST_OK):
            return
        if best is None or gap < best[0]:
            best = (gap, dict((k, day[k]) for k in slots))
        day.update(before)
    day.update(best[1])


def _trim_passes(day, slots, limit_p, is_safe):
    """‏بيقص لحد ما بروتين اليوم يوصل limit_p.

    ‏لفّة واحدة كانت بتسيب البروتين ٢٢٪ فوق الهدف في المتوسط (تقييم ١٥
    ديسمبر): وجبة مالهاش مكان للسعرات بتقص أقل من نصيبها والباقي كان بيضيع،
    والرز والعيش اللي بيرجعوا مكان الفراخ فيهم بروتين ماكانش بيتحسب. فهنا
    الزيادة بتتحسب من جديد كل لفّة، واللفّات الأخيرة بتوصل للبيض والأطباق
    المخلوطة (مندي، كبسة، حمص)."""
    owed = 0.0
    for turn, min_density in enumerate((_DENSE, _DENSE, _DENSE_SECOND, _DENSE_SECOND)):
        share = _meal_p(day, slots)
        whole = sum(share.values())
        over = whole - limit_p
        # ‏اللفّة الأولى بتتعمل دايمًا: فيها سقف الـ٢٠٠ جم حتى لو البروتين مظبوط
        if turn and over <= 0.5 or whole <= 0:
            break
        for k in slots:
            # ‏أول لفّة بنصيب كل وجبة. بعدها الباقي كله بيتطلب من كل وجبة لحد
            # ما يخلص: نصيب صغير زي ٢ جم بروتين = ٧ جم سمك، والقص بالعشرات
            # كان بيصفّره. والـ_LOST_OK في أول لفّة بس: ٤ لفّات في ٣ وجبات
            # كانوا بيبقوا ٤٨٠ سعرة.
            want = max(0.0, over) * share[k] / whole if turn == 0 else over
            if turn and want <= 0.5:
                break
            day[k], rp, lost = _meal_trim(day[k], want, is_safe, min_density,
                                          0 if turn else _LOST_OK)
            over -= rp
            owed += lost
    # ‏اللي ماترجعش في وجبته (الزيت بيتقرّب لأقرب معلقة صغيرة) بيروح نشويات وجبة تانية
    for k in slots:
        if owed <= 1:
            break
        day[k], back = _give_back_adult(day[k], owed)
        owed -= back


def _meal_trim(text, over_p, is_safe, min_density=_DENSE, lost_ok=_LOST_OK):
    """‏سطر الزيادة (line()) بيفضل آخر الوجبة: المقارنات اللي بعد كده بتدوّر
    عليه هناك، وأول نسخة كانت بتحط الزيت بعده."""
    tail = text[len(strip_topup(text)):]
    out, rp, lost = _meal_trim_body(text[:len(text) - len(tail)], over_p, is_safe, min_density,
                                    lost_ok)
    return out + tail, rp, lost


# ═══════════════════════════════════════════════════════════════════════
#  اليوم اللي سعراته قليلة (٢٨ ديسمبر)
# ═══════════════════════════════════════════════════════════════════════
#
# ‏"بيض + جرجير + زيتون" مافيهاش صنف بيكبر، فالمعامل بيقف والباقي كان بيضيع: يوم
# صيام هدفه ١٥٠٠ طلع ٨٢٤، ويوم من كل ٤٠ كان ناقص أكتر من ١٥٪. صاحب المشروع قال
# صلّحه. فالناقص بيتحط بنفس اللي trim_protein بترجّع بيه السعرات: النشويات اللي
# في الوجبة لسقفها، وبعدين صنف نشوي لوجبة مافيهاش، وبعدين زيت.
_FILL_ITEMS = (("🍞 خبز أسمر %dجم", 100), ("🍚 أرز أبيض مطبوخ %dجم", 200))
_FILL_BREAKFAST = ("breakfast", "suhoor")      # ‏مفيش رز في الفطار


def _add_starch(text, cal, is_safe, slot):
    """‏عيش أسمر، ولو مقفول على العميل (جلوتين) رز. (النص, اللي اتحط)."""
    import portion_scale as ps
    for item, cap in _FILL_ITEMS:
        if item.split()[1] in text or ("أرز" in item and slot in _FILL_BREAKFAST):
            continue
        grams = min(cap, int(cal / (_item_macros(item % 100)[0] / 100.0) // 10) * 10)
        if grams < 30:
            continue
        out = ps.add_item(text, item % grams)
        if out and (not is_safe or is_safe(out)):
            return out, _item_macros(item % grams)[0]
    return text, 0.0


_OIL_WRITTEN = re.compile(r"زيت زيتون (\d+) ملعقة( صغيرة)?")


def _top_oil(text, cal, is_safe, spoons=_OIL_MAX):
    """‏زيت لمريض الكلى لحد سقف الوجبة. _add_oil_adult بتسيب أي وجبة فيها كلمة
    "زيت"، فالوجبة اللي فيها زيتون أو معلقة واحدة كانت بتفضل ناقصة."""
    import portion_scale as ps
    m = _OIL_WRITTEN.search(text)
    rest = text.replace(m.group(0), "") if m else text
    if re.search(r"زيت(?!ون)", rest):
        return text, 0.0
    have = int(m.group(1)) * (1 if m.group(2) else 3) if m else 0
    add = min(spoons * 3 - have, int(round(cal / _TSP_CAL)))
    if add < 1:
        return text, 0.0
    tsp = have + add
    item = _OIL % (tsp // 3) if tsp % 3 == 0 else "🫒 زيت زيتون %d ملعقة صغيرة" % tsp
    out = text.replace(m.group(0), item.split(" ", 1)[1]) if m else ps.add_item(text, item)
    if not out or (is_safe and not is_safe(out)):
        return text, 0.0
    return out, _item_macros(item)[0] - (_item_macros("🫒 " + m.group(0))[0] if m else 0.0)


# ‏اللي الزيت مايكفيهوش عند مريض الكلى (صاحب المشروع، ٢٨ ديسمبر: "صلّح أيام مرضى
# الكلى اللي لسه ناقصة"). سعرات من غير بروتين: National Kidney Foundation،
# "How to Increase Calories in Your CKD Diet" و"Low Protein Diet and CKD" --
# زيوت، عسل ومربى، ورز. والسكري والكبد الدهني العسل والمربى مقفولين عليهم في الفلتر.
_KIDNEY_OIL_LAST = 3                    # ‏معالق في الوجبة، بعد ما الباقي مايكفيش
_KIDNEY_SWEET = ("🍯 عسل نحل %d ملعقة", "🍓 مربى %d ملعقة")
_KIDNEY_FRUIT = "🍎 تفاح 150جم"         # ‏حصة واحدة، بوتاسيومه قليل
_RICE = "🍚 أرز أبيض مطبوخ %dجم"


def _add_if_safe(text, item, is_safe):
    import portion_scale as ps
    out = ps.add_item(text, item)
    if not out or (is_safe and not is_safe(out)):
        return text, 0.0
    return out, _item_macros(item)[0]


def _kidney_steps(is_safe, carbs, protein_room):
    """‏خطوات تكميل يوم الكلى بالترتيب. كل خطوة: وجبة ← دالة (نص، سعرات)."""
    import portion_scale as ps
    room = [float(protein_room or 0)]

    def rice(k):
        def fn(t, c):
            if k in _FILL_BREAKFAST or any(w in t for words, _cap in _ADULT_STARCH for w in words):
                return t, 0.0
            cal, p = _item_macros(_RICE % 100)
            grams = int(min(200, c / cal * 100, room[0] / p * 100) // 10) * 10
            if grams < 50:
                return t, 0.0
            out, got = _add_if_safe(t, _RICE % grams, is_safe)
            if got:
                room[0] -= grams * p / 100
            return out, got
        return fn

    def fruit(t, c):
        if c < 60 or any(w in t for w in ps._FRUIT_WORDS):
            return t, 0.0
        return _add_if_safe(t, _KIDNEY_FRUIT, is_safe)

    def sweet(t, c):
        if any(w in t for w in ("عسل", "مربى", "مربي")):
            return t, 0.0
        for item in _KIDNEY_SWEET:
            n = min(2, int(round(c / _item_macros(item % 1)[0])))
            out, got = _add_if_safe(t, item % n, is_safe) if n else (t, 0.0)
            if got:
                return out, got
        return t, 0.0

    oil = lambda n: lambda k: lambda t, c: _top_oil(t, c, is_safe, n)
    if not carbs:
        return [oil(_OIL_MAX), oil(_KIDNEY_OIL_LAST)]
    return [oil(_OIL_MAX), rice, lambda k: fruit, lambda k: sweet, oil(_KIDNEY_OIL_LAST)]


def fill_short_day(day, missing, is_safe=None, starch=True, kidney=False, protein_room=0):
    """‏بيزوّد وجبات اليوم الرئيسية لحد missing سعرة. بيعدّل day ويرجّع اللي اتزوّد.
    starch=False للكيتو واللو كارب: زيت بس. kidney=True: _kidney_steps، وprotein_room
    جرامات البروتين اللي فاضلة لحد سقفه."""
    slots = [k for k in _SLOTS if isinstance(day.get(k), str) and day.get(k)]
    given = 0.0

    def grow(k, fn):
        text = day[k]
        body = strip_topup(text)      # ‏سطر الزيادة بيفضل آخر الوجبة (_meal_trim)
        out, got = fn(body, missing - given)
        day[k] = out + text[len(body):]
        return got

    steps = [lambda k: lambda t, c: _add_oil_adult(t, c, is_safe)]
    if kidney:
        steps = _kidney_steps(is_safe, starch, protein_room)
    elif starch:
        has = lambda t: any(w in t for words, _cap in _ADULT_STARCH for w in words)
        steps = [lambda k: _give_back_adult,
                 lambda k: lambda t, c: (t, 0.0) if has(t) else _add_starch(t, c, is_safe, k)
                 ] + steps + [lambda k: lambda t, c: _add_starch(t, c, is_safe, k)]
    for step in steps:
        for k in slots:
            if missing - given < _TSP_CAL / 2:
                return given
            given += grow(k, step(k))
    return given
