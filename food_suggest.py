# -*- coding: utf-8 -*-
"""Suggestions shown while the doctor types a food name.

Only rows whose identity is source-qualified are offered: the named cooked options (meal_option_foods) and the library rows
whose source was reviewed against USDA (food_provenance.REVIEWED). Each suggestion says what it is (USDA description and
preparation) and its per-100 g values, so the choice is explicit. Choosing one only puts its name in the text box; the amount in
grams (after cooking) is typed by the doctor, and nothing is replaced or saved until the doctor saves the line as usual.
"""
import re

MAX = 80   # the list scrolls. No Arabic food word matches more than 80 rows (tested); if a query ever does, the endpoint reports the total and the page says so

# Arabic wording for each preparation note shown to the doctor (the English USDA text stays in "usda"/"basis" for the record).
BASIS_AR = {
    "breaded and fried": "مقلي بالبقسماط",
    "cooked": "مطبوخ",
    "cooked (roasted, meat and skin)": "مطبوخ مشوي، لحم مع الجلد",
    "cooked weight, dry heat": "الوزن بعد الطبخ، حرارة جافة (شوي/فرن)",
    "cooked weight, hard-boiled, whole egg without shell (100 g = about 2 large eggs)": "الوزن بعد السلق، بدون القشر (100 جم تقريبًا بيضتين كبار)",
    "cooked weight, moist heat": "الوزن بعد الطبخ، بالبخار/السلق",
    "cooked weight, moist heat; Alaska king crab, species may differ from the one meant": "الوزن بعد الطبخ بالبخار، كابوريا ألاسكا (النوع قد يختلف)",
    "cooked weight, pan-fried": "الوزن بعد الطبخ، مقلي في المقلاة",
    "cooked weight, roasted, meat only (no skin, no bone)": "الوزن بعد الشوي، لحم فقط بدون جلد وعظم",
    "cooked weight": "الوزن بعد الطبخ",
    "cooked (stewed, meat and skin)": "مطبوخ مطهي، لحم مع الجلد",
    "cooked (stewed, meat only)": "مطبوخ مطهي، لحم فقط",
    "nonfat milk, as sold": "حليب خالي الدسم",
    "whole milk, as sold": "حليب كامل الدسم",
    "cooked, boiled, without salt": "مسلوق بدون ملح",
    "cooked, dry heat": "مطبوخ بحرارة جافة",
    "dried seeds": "بذور جافة",
    "nuts, as sold": "مكسرات كما تُباع",
    "olive oil, as sold": "زيت زيتون",
    "plain whole-milk yogurt, as sold": "زبادي سادة كامل الدسم",
    "raw": "نيّء",
    "raw, with peel": "نيّء بقشره",
    "raw, with skin": "نيّء بجلده",
    "smoked as sold (lox)": "مدخن كما يُباع",
}
_AMOUNT = re.compile(r"^[\s\d\.\u0660-\u0669٫,/]*(?:(?:جم|جرام|غ|g|gm|gram|grams)(?=\s|$))?\s*", re.I)


def split_query(text):
    """The part of the line being typed: after the last '+' or line break, without the leading amount."""
    seg = re.split(r"[+\n،]", str(text or ""))[-1]
    return _AMOUNT.sub("", seg, count=1).strip()


def weigh_state(usda, basis=""):
    """Which weight the doctor must type for this row: 'raw' (weighed before cooking), 'cooked' (weighed after cooking) or
    'as_sold' (dried, canned, oil, nuts, smoked: as it is). Decided from the USDA description, never guessed from numbers."""
    d = (str(usda) + " " + str(basis)).lower()
    if re.search(r"\b(cooked|boiled|roasted|fried|stewed|poached|scrambled|omelet|steamed|prepared|baked|simmered)\b", d):
        return "cooked"
    if re.search(r"\b(raw|uncooked)\b", d):
        return "raw"
    return "as_sold"


_FULLS = None


def _ref_names():
    """Stored name (with its "(USDA n)" key) -> clean name, for the named USDA choices only. Longest first."""
    global _FULLS
    if _FULLS is None:
        import meal_option_foods as O
        import meal_variant_foods as V
        pairs = {}
        for f in list(O.OPTION_FOODS) + list(V.VARIANT_FOODS):
            full = f["n"]
            clean = re.sub(r"\s*\(USDA\s*\d+\)", "", full).strip()
            if clean != full:
                pairs[full] = clean
        _FULLS = sorted(pairs.items(), key=lambda kv: -len(kv[0]))
    return _FULLS


# ‏نطاقات الإيموجي اللي بتظهر في نصوص الوجبات: الأكل والرموز والأسهم والعلامات.
# الورقة المطبوعة كانت بتشيلها من الأول (plan_engine)، والشاشة لأ؛ صاحب المشروع
# (٥ ديسمبر): "شيل الصور الصغيره جنب الاكل، بحسها مش موقع برفشنل". العرض بس:
# النص المتخزّن بيفضل بإيموجي، والتبديلات الطبية (INGREDIENT_SWAPS) مكتوبة عليه.
EMOJI_RX = re.compile(
    "[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U00002B00-\U00002BFF"
    "\U0001F000-\U0001F2FF\U0000FE00-\U0000FE0F\U00002190-\U000021FF"
    "\U00002700-\U000027BF\U0000200D]+")


# ‏صنف مكتوب بالإيموجي لوحده ("... + 🧀"): ٧٣ مرة في مكتبة الوجبات. الاسم من
# نفس الإيموجي في باقي المكتبة. للقراءة بس (عرض وفلترة)، ومابيتخزّنش: الحاسبة
# بتفترض ١٠٠ جم لأي اسم من غير كمية، فالسعرات كانت هتتقلب.
EMOJI_NAMES = {
    "🧀": "جبن", "🥛": "حليب", "🥚": "بيض", "🍚": "أرز", "🍞": "خبز", "🥔": "بطاطس",
    "🥗": "سلطة", "🥦": "بروكلي", "🥬": "خضار ورقية", "🍅": "طماطم", "🥒": "خيار",
    "🥕": "جزر", "🫘": "فاصوليا", "🍋": "ليمون", "🍌": "موز", "🫐": "توت", "🥑": "أفوكادو",
    "🫒": "زيتون", "🥜": "فول سوداني", "🌿": "سمسم", "🍯": "عسل", "🍵": "شاي",
}
_BARE_RX = re.compile(r"((?:^|[+(])\s*)(%s)\uFE0F?(?=\s*(?:$|[+)]|\(\s*~?\d))" % "|".join(EMOJI_NAMES))

def name_bare(text):
    """The meal with a name beside every item written only as an emoji ("+ 🧀" -> "+ 🧀 جبن"). Never store the result."""
    return _BARE_RX.sub(lambda m: "%s%s %s" % (m.group(1), m.group(2), EMOJI_NAMES[m.group(2)]), str(text or ""))

def no_emoji(text):
    """DISPLAY ONLY: the meal without its emoji ("🍞 توست 4 + 🍌 موز" -> "توست 4 + موز")."""
    if not text:
        return text
    return re.sub(r"[ \t]{2,}", " ", EMOJI_RX.sub("", name_bare(text))).strip()


def hide_ref(text):
    """DISPLAY ONLY: show a known food's name without its "(USDA 175123)" key. The stored text keeps the key (it picks the exact
    USDA row for the calculation). Only a key written right after the exact name it belongs to is hidden; an unknown or
    mismatched reference stays visible so a wrong number is never hidden. Grams stay beside the name as written."""
    if not text or "USDA" not in text:
        return text
    for full, clean in _ref_names():
        if full in text:
            text = text.replace(full, clean)
    return text


GRAMS_AR = {"raw": "اكتب الوزن بالجرام وهو نيّء (قبل الطبخ)", "cooked": "اكتب الوزن بالجرام بعد الطبخ", "as_sold": "اكتب الوزن بالجرام كما يُباع"}
GRAMS_EN = {"raw": "Type the grams weighed RAW (before cooking)", "cooked": "Type the grams weighed AFTER cooking", "as_sold": "Type the grams as sold"}


def _catalog():
    import food_data
    import food_provenance as P
    import meal_option_foods as O
    import meal_variant_foods as V
    rows = []
    for f in O.OPTION_FOODS:
        rows.append({"text": f["n"], "also": [f.get("option_for", ""), f.get("en", "")], "usda": f["usda"], "fdc": f["fdc"], "basis": f["basis"],
                     "kind": "option", "per100": [f["cal"], f["p"], f["c"], f["f"]]})
    for f in V.VARIANT_FOODS:
        rows.append({"text": f["n"], "also": [f.get("en", "")], "usda": f["usda"], "fdc": f["fdc"], "basis": f["basis"], "basis_ar": f["basis_ar"],
                     "kind": "option", "per100": [f["cal"], f["p"], f["c"], f["f"]]})
    for f in food_data.FOODS:
        r = P.REVIEWED.get(f.get("n"))
        if r and f.get("n") not in P.NOT_OFFERED:
            rows.append({"text": f["n"], "also": [f.get("en", "")], "usda": r[1], "fdc": int(r[0]), "basis": r[2],
                         "kind": "verified", "per100": [r[3], r[4], r[5], r[6]]})
    for r in rows:
        r["weigh"] = weigh_state(r["usda"], r["basis"])
    # 28 Nov 2026: foods that are cooked before eating are offered only as cooked rows (the user wants every weight after cooking).
    # Raw meat, poultry, fish, shellfish, rice, eggs and dry legumes are not offered; fruit, vegetables and as-sold items are untouched.
    import meal_macros as _M
    _tb = {f.get("n"): f for _n, f in _M._table()}
    def _cook_raw(r):
        f = _tb.get(r["text"]) or {}
        return r["weigh"] == "raw" and (_M.basis_of(f) == "raw" or f.get("cat") in ("legume", "egg"))
    return [r for r in rows if not _cook_raw(r)]


_CAT = None


def suggest(text, limit=None):
    global _CAT
    from meal_macros import _norm
    q = _norm(split_query(text))
    if len(q) < 2:
        return []
    if _CAT is None:
        _CAT = _catalog()
    out = []
    for r in _CAT:
        hay = [_norm(r["text"])] + [_norm(a) for a in r["also"] if a]
        # a word must START with what was typed ("بيض" must not match "أبيض")
        pos = [m.start() for h in hay for m in [re.search(r"(?:^|[\s(\-/])" + re.escape(q), h)] if m]
        if pos:
            out.append((min(pos), len(r["text"]), r))
    out.sort(key=lambda x: (x[0], x[1]))
    return [dict(r, basis_ar=(r.get("basis_ar") or BASIS_AR.get(r["basis"], "")), grams_ar=GRAMS_AR[r["weigh"]], grams_en=GRAMS_EN[r["weigh"]], label_en=("named USDA option" if r["kind"] == "option" else "reviewed USDA source"), label=("خيار مسمّى من USDA" if r["kind"] == "option" else "مصدر USDA مراجَع"))
            for _, _, r in out[:(MAX if limit is None else limit)]]


def total(text):
    """How many rows match what is typed, before the list is cut at MAX (the page says so when the list is cut)."""
    return len(suggest(text, limit=10 ** 6))
