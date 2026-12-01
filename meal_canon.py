# -*- coding: utf-8 -*-
"""‏أسماء الأكل في مكتبة الوجبات بأسماء صنفها في جدول الأكل.

‏ليه: مراجعة ٣٠ نوفمبر لقت إن من ١٦٤٢ وجبة في المكتبة، ٢٦٠ بس بتتحسب من
أكلها. الباقي مكتوب بأسماء عامة ("خبز ٢"، "سلطة ١٥٠جم"، "جبن ٦٠جم")،
فالمحرك كان بيجمع الرقم المكتوب جنب الوجبة بالإيد -- وفيه أرقام ضعف الأكل:
"جبن قريش ١٥٠جم + خيار + طماطم + زيتون" مكتوب ٦٢٠ سعرة وأكلها ٢٥٢. فيوم
بيتكتب ١٥٤٥ سعرة والعميل بياكل ~١٠٠٠، والدكتور شايف الهدف متحقق.

‏القواعد هنا بتكتب الاسم العام باسم الصنف، والوجبة بعدها بتتحسب من أكلها
ورقمها بيتحسب منه (apply). ثلاث حواجز:
  ‏١. الاسم لازم يطابق المفتاح **كله** -- "سلطة تونة" مش "سلطة".
  ‏٢. الصنف اللي اتحسب بالظبط قبل كده مابيتلمسش.
  ‏٣. لو الصنف بعد التحويل مابيتحسبش بالظبط، بيرجع زي ما كان.

‏وكل اختيار متعمّد بيتكتب هنا بسببه. أغلبها نفس الصنف اللي الجسر العام
(meal_macros) كان بيختاره أصلًا، فالرقم مابيتغيّرش -- بيتحسب بس.
"""

import re
from functools import lru_cache

import meal_macros as MM

# ‏_verdicts بيتعرّف تحت؛ canon_segment بيستخدمه وقت النداء

# ‏قطعة الخبز = ٣٠ جم: "بديل النشويات" في قوايم الاستبدال (شريحة ٣٠ جم ≈
# ٨٠ سعرة، 15 جم كارب)، ومعهد التغذية القومي: تلت الرغيف البلدي (٩٠ جم)
# ≈ ٨٠ سعرة. وأرقام المكتبة نفسها كانت بتدّي ٧٥-٩٥ سعرة للقطعة.
# صاحب المشروع طلب الرقم من الأبحاث (١ ديسمبر).
BREAD_PIECE_G = 30

_BREAD = "خبز أسمر"
_CHICKEN = "صدر دجاج بدون جلد مطبوخ أو مشوى"
_FISH = "سمك بلطى مشوى او بالفرن"

# ‏المفتاح (الاسم في الوجبة) -> (اسم الصنف في الجدول، كمية افتراضية لو
# الوجبة مش كاتبة كمية، أو None).
RULES = {
    # ‏نفس صنف الجسر العام: الرقم هو هو، بس بقى يتحسب
    "سلطة": ("سلطة خضراء", None), "سلطة خضرا": ("سلطة خضراء", None),
    "سلطة خس": ("سلطة خضراء", None), "سلطة خيار": ("سلطة خضراء", None),
    "ارز": ("أرز أبيض مطبوخ", None), "ارز ابيض": ("أرز أبيض مطبوخ", None),
    "ارز قليل": ("أرز أبيض مطبوخ", None), "رز": ("أرز أبيض مطبوخ", None),
    "ارز بني": ("أرز بني مطبوخ", None),
    "خضار": ("خضار مشكل مجمد", None), "خضار مشكل": ("خضار مشكل مجمد", None),
    "خضار مسلوق": ("خضار مشكل مجمد", None), "خضار مشوية": ("خضار مشكل مجمد", None),
    "شوفان": ("شوفان خام", None), "شوفان بالماء": ("شوفان خام", None),
    "حمص": ("حمص مسلوق", None),
    "بطاطا": ("بطاطا حلوة", None), "بطاطا مشوية": ("بطاطا حلوة", None),
    "بطاطا مسلوقة": ("بطاطا حلوة", None),
    "تمر": ("تمر جاف", None),
    "عسل": ("عسل نحل", None), "زيت": ("زيت زيتون", None),
    "زبادي": ("زبادي خالي الدسم", None),
    "فيتا": ("جبنة فيتا", None), "زبدة فول": ("زبدة فول سوداني", None),
    "فول": ("فول مدمس", None), "جوز": ("عين جمل", None),
    "كينوا": ("كينوا مطبوخة", None),
    "تونة بالماء": ("تونة معلبة بالماء", None), "تونة مصفاة": ("تونة معلبة بالماء", None),
    "فطر": ("مشروم", None), "مكرونة": ("مكرونة مسلوقة", None),
    "كفتة": ("كفتة مشوية", None), "توست": ("توست أسمر", None),
    "فروج مشوي": ("فراخ مشوية (ربع فرخة)", None),
    "حليب اللوز": ("حليب اللوز غير محلى", None),
    "بذر شيا": ("شيا", None),
    # ‏الجبن من غير نوع = قريش، والحليب من غير دسم = قليل الدسم: منظمة الصحة
    # العالمية لشرق المتوسط بتوصي بالألبان قليلة الدسم، ومعهد التغذية بيحط
    # الدهون المشبعة تحت ١٠٪ من السعرات. (صاحب المشروع: "دور في آخر الدراسات")
    "جبن": ("جبن قريش", None), "جبنة": ("جبن قريش", None),
    "حليب": ("حليب قليل الدسم", None), "لبن": ("حليب قليل الدسم", None),
    # ‏اسم أعم من الجدول: أقرب صنف مطبوخ (الكميات في المكتبة مطبوخة)
    "مكسرات": ("مكسرات متنوعة", None),
    "زيت نباتي": ("زيت عباد الشمس", None),
    "بطاطس مشوية": ("بطاطس مخبوزة أو مهروسة", None),
    "بطاطس مهروسة": ("بطاطس مخبوزة أو مهروسة", None),
    "سمك": (_FISH, None), "سمك مشوي": (_FISH, None), "سمك فيليه": (_FISH, None),
    "سمك فيليه مشوي": (_FISH, None), "فيليه سمك مسلوق": (_FISH, None),
    "فيليه سمك بالليمون": (_FISH, None), "سمك مشوي بالليمون": (_FISH, None),
    "دجاج": (_CHICKEN, None), "صدر دجاج": (_CHICKEN, None), "دجاج مسلوق": (_CHICKEN, None),
    "صدر دجاج مسلوق": (_CHICKEN, None), "صدر دجاج مشوي": (_CHICKEN, None),
    "شيش طاووق": (_CHICKEN, None), "تكا دجاج": (_CHICKEN, None),
    "دجاج بالزعفران": (_CHICKEN, None), "دجاج بالكوسة": (_CHICKEN, None),
    "طاجين دجاج": (_CHICKEN, None),
    "لحم": ("لحم بقرى مشوى", None), "لحم بقري مسلوق": ("لحم بقرى مشوى", None),
    "ستيك": ("لحم بقرى مشوى", None),
    # ‏من غير كمية: الكمية اللي المعنى بيقولها (بيضة = ١، موز = ١)، والتوابل
    # والخضار الجانبية بأقل حصة -- سعراتها صغيرة بس كانت بتوقف حساب الوجبة كلها
    "بيضة": ("بيضة كاملة", "1"), "بيضة مسلوقة": ("بيضة كاملة", "1"),
    "موز": ("موز", "1"),
    "قرفة": ("قرفة", "1جم"), "ليمون": ("ليمون", "10جم"), "زعتر": ("زعتر ناشف", "2جم"),
    "خيار": ("خيار", "100جم"), "خس": ("خس", "50جم"), "بروكلي": ("بروكلي", "100جم"),
    # ‏الجولة التانية (نفس المبدأ: الصنف اللي الاسم بيقوله)
    "تونة": ("تونة معلبة بالماء", None), "سلطة كبيرة": ("سلطة خضراء", None),
    "سلطة راهب": ("سلطة خضراء", None), "حريرة كبيرة": ("حريرة مغربية", None),
    "ارز بني قليل": ("أرز بني مطبوخ", None), "زبادي لبني": ("زبادي خالي الدسم", None),
    "زبدة لوز": ("زبدة اللوز", None), "لبن لوز": ("حليب اللوز غير محلى", None),
    "تفاح اخضر": ("تفاح", None), "تفاح مبشور": ("تفاح", None),
    "فواكه": ("سلطة فواكه", None), "خضار ورقية": ("خس", None),
    "لوز نيئ": ("لوز", None), "بذر كتان": ("بذور كتان", None),
    "عجة": ("بيضة كاملة", None),          # ‏"عجة ٥" = ٥ بيضات؛ الزيت بيتكتب لوحده لو فيه
    "بروتين": ("واي بروتين (سكوب)", None),
    # ‏السلمون في المكتبة مطبوخ، وصنف الجدول "سلمون" نيّء -- المطبوخ مكتوب
    # بمرجعه، والمرجع بيتخبّى في العرض (food_suggest.hide_ref)
    "سلمون": ("سلمون أطلسي مستزرع مطبوخ بالحرارة الجافة (USDA 175168)", None),
    "سلمون مشوي": ("سلمون أطلسي مستزرع مطبوخ بالحرارة الجافة (USDA 175168)", None),
}
# ‏الخبز بالوزن: نفس صنف العدد
for _k, _v in (("خبز", _BREAD), ("خبز عربي", _BREAD), ("خبز بلدي", _BREAD), ("خبز اسمر", _BREAD),
               ("خبز كامل", _BREAD), ("خبز مرقوق", "خبز الرقاق")):
    RULES[_k] = (_v, None)
# ‏الخبز بالعدد: "خبز ٢" = قطعتين × ٣٠ جم
BREAD = {"خبز": _BREAD, "خبز عربي": _BREAD, "خبز بلدي": _BREAD, "خبز اسمر": _BREAD,
         "خبز كامل": _BREAD, "خبز مرقوق": "خبز الرقاق"}
# ‏الأفوكادو: "نص ثمرة" = ٧٥ جم (وحدة الصنف نفسه في الجدول)
HALF_FRUIT = {"افوكادو": ("أفوكادو", 75)}

_KEYS = {MM._norm(k): v for k, v in RULES.items()}
_BREAD_KEYS = {MM._norm(k): v for k, v in BREAD.items()}
_HALF_KEYS = {MM._norm(k): v for k, v in HALF_FRUIT.items()}
_SEG = re.compile(r"^(?P<pre>[^\w؀-ۿ(]*)(?P<body>.*?)(?P<post>\s*(?:\)+|-\s*\d+\s*kcal.*)?)$", re.S)
_QTY_WORDS = ("نص", "ثمرة", "ملعقة", "ملعقتين", "كوب", "حبة", "حبات", "شريحة", "رغيف")


def _split(body):
    """‏"خبز عربي 3" -> ("خبز عربي", "3")، "عسل 1 ملعقة" -> ("عسل", "1 ملعقة")."""
    words = body.split()
    for i, w in enumerate(words):
        if re.search(r"\d", w) or w in _QTY_WORDS:
            return " ".join(words[:i]), " ".join(words[i:])
    return body.strip(), ""


def targets():
    names = {v[0] for v in RULES.values()} | set(BREAD.values()) | {v[0] for v in HALF_FRUIT.values()}
    return sorted(names)


@lru_cache(maxsize=32768)
def _exact(seg):
    return MM.macros(seg)["exact"]


@lru_cache(maxsize=32768)
def canon_segment(seg, keys=None):
    """‏صنف واحد من الوجبة بعد كتابته باسم الجدول، أو زي ما هو.

    keys: حالات العميل (unsafe_keys_for). من غيرها كل الحالات -- المكتبة نفسها
    مشتركة بين كل العملاء، فاسمها مايتغيّرش لو هيغيّر حكم أي حالة."""
    m = _SEG.match(seg)
    if not m or not m.group("body").strip() or _exact(seg):
        return seg
    name, qty = _split(m.group("body").strip())
    key = MM._norm(name)
    new = None
    if key in _BREAD_KEYS and re.fullmatch(r"\d+", qty or ""):
        new = "%s %dجم" % (_BREAD_KEYS[key], int(qty) * BREAD_PIECE_G)
    elif key in _HALF_KEYS and qty.startswith("نص ثمرة"):
        row, grams = _HALF_KEYS[key]
        new = "%s %dجم" % (row, grams)
    elif key in _KEYS:
        row, default = _KEYS[key]
        if qty:
            new = "%s %s" % (row, qty)
        elif default:
            new = "%s %s" % (row, default)
    if not new:
        return seg
    out = m.group("pre") + new + m.group("post")
    if not _exact(out) or _verdicts(out, keys) != _verdicts(seg, keys):
        return seg
    return out


@lru_cache(maxsize=16384)
def _verdicts(text, keys=None):
    """‏الصنف ممنوع على أنهي حالات (UNSAFE_FOODS). الاسم الجديد لازم يدّي نفس
    الحكم بالظبط: "خضار ورقية" ممكن تبقى ممنوعة على حالة و"خس" لأ -- والتحويل
    ماينفعش يفتح ولا يقفل أكل لحالة (CLAUDE.md: الفلترة الطبية)."""
    import meal_database as M
    return tuple(sorted(k for k in (M.UNSAFE_FOODS if keys is None else keys)
                        if M._contains_unsafe(text, k)))


def canon_meal(text, keys=None):
    if not isinstance(text, str) or not text:
        return text
    return " + ".join(canon_segment(s, keys) for s in text.split(" + "))


def library_meals():
    """‏كل وجبات المكتبة اللي المحرك بيبني منها الأيام (أهداف × مطابخ × خانات)."""
    import meal_database as M
    out = []
    for pool in (M.WEIGHT_LOSS, M.MUSCLE_GAIN, M.BULKING, M.MAINTENANCE):
        for slots in pool.values():
            for meals in slots.values():
                out.extend(m for m in meals if isinstance(m, dict) and isinstance(m.get("meal"), str))
    return out


def apply():
    """‏بيكتب وجبات المكتبة بأسماء الجدول، ولو الوجبة بقت بتتحسب من أكلها،
    رقمها (cal/p) بيبقى المحسوب. الرقم القديم بيتحفظ في cal_label للمراجعة."""
    changed = computed = 0
    seen = set()
    for m in library_meals():
        if id(m) in seen:
            continue
        seen.add(id(m))
        new = canon_meal(m["meal"])
        if new != m["meal"]:
            m["meal"] = new
            changed += 1
        r = MM.macros(m["meal"])
        if r["exact"]:
            m.setdefault("cal_label", m.get("cal"))
            m.setdefault("p_label", m.get("p"))
            m["cal"], m["p"] = int(round(r["cal"])), int(round(r["p"]))
            computed += 1
    return changed, computed


@lru_cache(maxsize=16384)
def computable(text, keys=None):
    """‏الوجبة (بعد كتابتها بأسماء الجدول لحالات العميل) بتتحسب كلها من أكلها؟"""
    if not isinstance(text, str) or not text:
        return False
    return _meal_ok(canon_meal(text, keys))


@lru_cache(maxsize=16384)
def _meal_ok(text):
    r = MM.macros(text)
    return bool(r["complete"] and r["items"] and r["exact"])


def computable_first(meals, keys=None):
    """‏الوجبات اللي بتتحسب من أكلها الأول، بنفس ترتيبها، وبعدهم الباقي.

    ‏يوم واحد فيه وجبة مابتتحسبش كان بيرجع اليوم كله للرقم المكتوب بالإيد،
    والمراجعة لقت ٣٣ يوم من ٣٥ كده للعميل الواحد."""
    def text(m):
        return m.get("meal") if isinstance(m, dict) else m
    good = [m for m in meals if computable(text(m), keys)]
    # ‏الباقي بييجي وراهم ومابيتشالش: التنويع (_spread_by_base) بيكمّل منه لو
    # المحسوب كله دجاج -- أسبوع غدا دجاج ٦ مرات اتمسك في اختبار التنويع.
    return good + [m for m in meals if not computable(text(m), keys)]
