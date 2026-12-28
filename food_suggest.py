# -*- coding: utf-8 -*-
"""Suggestions shown while the doctor types a food name.

Source-qualified rows come first: the named cooked options (meal_option_foods) and the library rows whose source was reviewed
against USDA (food_provenance.REVIEWED). Since 28 Dec 2026 (the owner's request: "اكتب توست يطلع اوبشن") the rest of the food
table follows, labelled as not reviewed. A row the calculator would not count is never offered. Choosing one puts its name and
the grams of one serving in the text box; nothing is saved until the doctor adds the line as usual.
"""
import re

MAX = 150  # the list scrolls. No Arabic food word matches more than MAX rows (tested); if a query ever does, the page says so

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


# ‏وزن الحصة الواحدة. من وحدات جدول الأكل نفسه (كف اليد ١٥٠ جم، رغيف ٩٥...). المعلقة
# مش حصة غير للدهون والبهارات والمربى: "تونة: ملعقة ١٠ جم" كانت هتتكتب ١٠ جم تونة.
_SPOONY = ("spice", "sweet", "supplement", "fat")
# ‏صنف مالوش وحدة في الجدول بياخد الوحدة الشائعة لفئته فيه. الفاكهة ١٥٠: قرار صاحب
# المشروع للحصة (portion_scale.FRUIT_MAX_G).
_CAT_SERVING = {"poultry": 150, "meat": 150, "fish": 150, "egg": 50, "dairy": 30, "grain": 160, "legume": 150,
                "veg": 100, "fruit": 150, "nut": 30, "fat": 14, "spice": 5, "drink": 240, "sweet": 40,
                "fast": 200, "supplement": 30}
# ‏أول الاسم بيغلب الفئة، واللي معاه True بيغلب وحدة الجدول كمان (فول سوداني: "طبق
# صغير ١٥٠ جم" = ٨٥٠ سعرة).
_WORD_SERVING = (
    ("فول سوداني|فول سودانى", 30, True), ("زيتون", 20, True), ("تونه|سردين|سلمون معلب", 100, False),
    ("لانشون|بسطرمه|سلامي|سلامى|مرتديلا|مارتيديلا|بيبروني|بيبرونى|لحم مقدد|لحم مجفف|سجق", 30, False), ("مرق|مكعب", 5, False),
    ("كفته", 150, True), ("بطاطا شيبس", 30, True),
    ("لبن بودره|حليب بودره", 30, False), ("زبده|سمن|سمنه|كريمه|قشطه|زيت", 14, False), ("بيض|بيضه", 50, False),
    ("حليب|لبن", 240, False), ("زبادي|زبادى", 105, False), ("خبز|عيش|توست|بقسماط|بسكويت|دقيق", 30, False), ("شوربه", 240, False))
# ‏فوقها الصنف بودرة أو ناشف، فحصته مش كوباية: "نسكافيه ٣ في ١" ٢٤٠ جم بودرة = ١٠٠١ سعرة.
_DRY_KCAL = 200
_DRY_SERVING = {"drink": 15.0, "dairy": 30.0, "grain": 40.0, "fruit": 30.0, "veg": 30.0}
# ‏مش بتتعرض: وزن قبل الطبخ (الأوزان كلها بعد الطبخ، ٢٨ نوفمبر)، وكحول وخنزير.
_NOT_FOR_LIST = re.compile(r"\b(uncooked|beer|vodka|whiske?y|pork|ham|bacon)\b|(?<!\S)(?:نئ|نيء|نيئ)(?!\S)", re.I)


def serving(food):
    """(grams, unit name or "") of one serving of a table row."""
    grams, unit = _serving(food)
    dry = _DRY_SERVING.get(food.get("cat"))
    if dry and grams > 100 and float(food.get("cal") or 0) > _DRY_KCAL:
        return dry, ""
    return grams, unit


def _serving(food):
    from meal_macros import _norm
    from portion_scale import FRUIT_MAX_G, WATERMELON_MAX_G
    name, cat = _norm(food.get("n")), food.get("cat")
    units = food.get("units") or []
    whole = [u for u in units if "ملعقة" not in u[0]]
    whole = [u for u in whole if "حفنة" in u[0]] or whole
    for words, grams, always in _WORD_SERVING:
        if (always or not whole) and re.match(r"(?:%s)(?:\s|$)" % "|".join(_norm(w) for w in words.split("|")), name):
            return float(grams), ""
    if whole:
        grams, unit = float(whole[0][1]), re.sub(r"\s*\(.*?\)", "", whole[0][0])
        cap = WATERMELON_MAX_G if name.startswith("بطيخ") else FRUIT_MAX_G
        return (float(cap), "") if cat == "fruit" and grams > cap else (grams, unit)
    if units and (cat in _SPOONY or cat in ("nut", "dairy")):
        return float(units[0][1]), units[0][0]
    return float(_CAT_SERVING.get(cat, 100)), ""


def with_serving(item):
    """An item typed with no amount gets the grams of one serving; anything the calculator does not know is left as typed."""
    import meal_macros as M
    text = str(item or "").strip()
    if not text or "+" in text or re.search(r"\d|[\u0660-\u0669]", re.sub(r"\(USDA\s*\d+\)", "", text)):
        return text
    food = M.find_food(text)
    if not food or M._names_spoon(text):
        return text
    out = "%s %gجم" % (text, serving(food)[0])
    rows = M.macros(out)["items"]
    return out if len(rows) == 1 and rows[0].get("food") and not rows[0].get("unresolved") else text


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
    have = {r["text"] for r in rows}
    for f in food_data.FOODS:
        if f["n"] not in have and f["n"] not in P.NOT_OFFERED and f["n"] not in P.QUARANTINE \
                and not _NOT_FOR_LIST.search(f["n"] + " " + f.get("en", "")):
            rows.append({"text": f["n"], "also": [f.get("en", "")], "usda": f.get("en", ""), "fdc": None, "basis": "",
                         "basis_ar": "الوزن وهو جاهز للأكل", "kind": "table", "cat": f["cat"], "per100": [f["cal"], f["p"], f["c"], f["f"]]})
    for r in rows:
        r["weigh"] = weigh_state(r["usda"], r["basis"])
        if r["kind"] == "table":       # ‏النيّء اتشال، فاللي فاضل من الأكل المطبوخ وزنه بعد الطبخ
            r["weigh"] = "cooked" if r["cat"] in ("poultry", "meat", "fish", "grain", "legume") else "as_sold"
    # 28 Nov 2026: foods that are cooked before eating are offered only as cooked rows (the user wants every weight after cooking).
    # Raw meat, poultry, fish, shellfish, rice, eggs and dry legumes are not offered; fruit, vegetables and as-sold items are untouched.
    import meal_macros as _M
    _tb = {f.get("n"): f for _n, f in _M._table()}
    def _cook_raw(r):
        f = _tb.get(r["text"]) or {}
        return r["weigh"] == "raw" and (_M.basis_of(f) == "raw" or f.get("cat") in ("legume", "egg"))
    out = []
    for r in rows:
        if _cook_raw(r) or r["text"] not in _tb:
            continue
        r["serving_g"], r["serving_unit"] = serving(_tb[r["text"]])
        got = _M.macros("%s %gجم" % (r["text"], r["serving_g"]))["items"][0]
        if r["kind"] == "table" and (got["food"] != r["text"] or got.get("unresolved") or got["grams"] != r["serving_g"]):
            continue
        out.append(r)
    return out


# ‏نفس الأكل باسمين: اللي بيكتب "رز" عايز الأرز، واللي بيكتب "فراخ" عايز الدجاج.
_SAME = {"رز": "ارز", "خبز": "عيش", "عيش": "خبز", "فراخ": "دجاج", "دجاج": "فراخ", "جبنه": "جبن"}


_CAT = None


_LABEL = {"option": ("خيار مسمّى من USDA", "named USDA option"), "verified": ("مصدر USDA مراجَع", "reviewed USDA source"),
          "table": ("من جدول الأكل، مصدره مش مراجَع", "from the food table, source not reviewed")}


def suggest(text, limit=None):
    global _CAT
    from meal_macros import _norm
    q = _norm(split_query(text))
    if len(q) < 2 or q == "ال":        # ‏أداة التعريف لوحدها مش أكل
        return []
    if _CAT is None:
        _CAT = _catalog()
    first, _, rest = q.partition(" ")
    qs = [q] + ([(_SAME[first] + " " + rest).strip()] if first in _SAME else [])
    typed = "|".join(re.escape(x) for x in qs)
    out = []
    for r in _CAT:
        hay = [_norm(r["text"])] + [_norm(a) for a in r["also"] if a]
        # a word must START with what was typed ("بيض" must not match "أبيض")
        pos = [m.start() for h in hay for m in [re.search(r"(?:^|[\s(\-/])(?:" + typed + ")", h)] if m]
        if pos:
            out.append((min(pos), len(r["text"]), r))
    out.sort(key=lambda x: (x[2]["kind"] == "table", x[0], x[1]))
    return [dict(r, basis_ar=(r.get("basis_ar") or BASIS_AR.get(r["basis"], "")), grams_ar=GRAMS_AR[r["weigh"]], grams_en=GRAMS_EN[r["weigh"]], label_en=_LABEL[r["kind"]][1], label=_LABEL[r["kind"]][0])
            for _, _, r in out[:(MAX if limit is None else limit)]]


def total(text):
    """How many rows match what is typed, before the list is cut at MAX (the page says so when the list is cut)."""
    return len(suggest(text, limit=10 ** 6))
