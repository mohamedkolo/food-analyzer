# -*- coding: utf-8 -*-
"""Suggestions while typing a food name: only source-qualified named foods, read-only, staff only.
Run with:  ADMIN_PASSWORD=pw123456 python3 tests/test_food_suggest.py"""
import os
import sys

os.environ.setdefault("SECRET_KEY", "k")
os.environ.setdefault("ADMIN_PASSWORD", "pw123456")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_household_measures as H
import food_suggest as F
import meal_option_foods as O
import food_provenance as P
import meal_variant_foods as V


def _names(q):
    return [i["text"] for i in F.suggest(q)]


def test_the_part_being_typed_is_the_last_item_without_its_amount():
    assert F.split_query("150 جم دجاج") == "دجاج"
    assert F.split_query("150 جم صدر دجاج + 200 جم ارز") == "ارز"
    assert F.split_query("2") == ""
    # a word that merely STARTS with the letters of a unit is a food, not a unit (جمبري = shrimp, غزل = candy floss)
    assert F.split_query("جمبري") == "جمبري" and F.split_query("200 جم جمبري") == "جمبري" and F.split_query("غزل البنات") == "غزل البنات"
    assert F.split_query("150جم دجاج") == "دجاج" and F.split_query("150 g chicken") == "chicken"
    assert any(i["fdc"] == 175180 for i in F.suggest("جمبري")), "typing shrimp must offer the shrimp rows"


def test_typing_chicken_offers_named_cooked_chicken_with_its_source_and_values():
    got = {i["text"]: i for i in F.suggest("150 جم دجاج")}
    opt = got["صدر دجاج مشوي بدون جلد (USDA 171477)"]
    row = next(f for f in O.OPTION_FOODS if f["fdc"] == 171477)
    assert opt["kind"] == "option" and opt["fdc"] == 171477 and "cooked" in opt["basis"]
    assert opt["per100"] == [row["cal"], row["p"], row["c"], row["f"]]
    assert "صدر دجاج بالجلد مطبوخ أو مشوى" in got and got["صدر دجاج بالجلد مطبوخ أو مشوى"]["kind"] == "verified"


def test_a_reviewed_row_keeps_its_source_and_a_table_row_says_it_has_none():
    """‏لحد ٢٨ ديسمبر الأصناف غير المراجَعة ماكانتش بتتعرض خالص، فـ"توست" و"جبن"
    كانوا بيطلّعوا قايمة فاضية. صاحب المشروع طلب كل الاختيارات تطلع؛ فبتطلع
    بعد المراجَع، ومكتوب إنها من غير مراجعة."""
    ok = {f["n"] for f in O.OPTION_FOODS} | {f["n"] for f in V.VARIANT_FOODS} | set(P.REVIEWED)
    for q in ["دجاج", "ارز", "سمك", "بيض", "عدس", "حمص", "لبن", "موز", "تفاح", "لحم", "تونه", "جبن"]:
        for i in F.suggest(q):
            if i["kind"] == "table":
                assert i["fdc"] is None and "مراجَع" in i["label"] and "مش" in i["label"], (q, i)
            else:
                assert i["text"] in ok and i["fdc"] and i["usda"] and i["basis"], (q, i)
        kinds = [i["kind"] == "table" for i in F.suggest(q)]
        assert kinds == sorted(kinds), "المراجَع الأول: %s" % q


def test_typing_any_common_food_offers_its_kinds():
    """‏صاحب المشروع (٢٨ ديسمبر): "اكتب توست يطلع اوبشن من تحت، كتبت سمك يطلع كل
    الاوبشن"."""
    for q, want in (("توست", "توست أسمر"), ("خبز", "عيش بلدي"), ("عيش", "خبز أسمر"),
                    ("جبنة", "جبن قريش"), ("تونة", "تونة معلبة بالماء"), ("رز", "أرز أبيض مطبوخ"),
                    ("فراخ", "دجاج مشوى"), ("بطاطس", "بطاطس مسلوقة"), ("مكرونة", "مكرونة مسلوقة"),
                    ("سمك", "سمك بلطى مشوى او بالفرن"), ("فول", "فول مدمس"), ("خيار", "خيار")):
        assert want in _names(q), (q, _names(q))


def test_nothing_is_offered_that_the_calculator_would_not_count():
    """‏اختيار من القايمة وبعده "مش محسوب" يبقى فخ: زي صفوف اللحم النيّء."""
    import meal_macros as M
    for r in F._catalog():
        got = M.macros("%s %dجم" % (r["text"], r["serving_g"]))["items"][0]
        assert got["food"] == r["text"] and not got.get("unresolved") and got["grams"] == r["serving_g"], (r["text"], got)


def test_every_choice_carries_one_sensible_serving():
    by = {r["text"]: r["serving_g"] for r in F._catalog()}
    for name, grams in (("توست أسمر", 25), ("عيش بلدي", 95), ("أرز أبيض مطبوخ", 160),
                        ("سمك بلطى مشوى او بالفرن", 150), ("صدر دجاج مشوي بدون جلد (USDA 171477)", 150),
                        ("جبن قريش", 30), ("بيض مسلوق صلب (USDA 173424)", 50), ("موز", 118),
                        # ‏وحدتهم في الجدول معلقة (١٠ جم) وطبق (١٥٠ جم = ٨٥٠ سعرة)
                        ("تونة معلبة بالماء", 100), ("فول سوداني", 30), ("لوز", 30), ("زيت زيتون", 14)):
        assert by[name] == grams, (name, by[name])
    odd = {n: g for n, g in by.items() if not 3 <= g <= 500}
    assert not odd, odd


def test_adding_a_food_without_an_amount_writes_its_serving():
    c = H._staff()
    def add(text):
        j = c.post("/add_item", data={"day_idx": 0, "meal_type": "breakfast", "text": text}).get_json()
        assert j["ok"], j
        return j["new_meal"].split(" + ")[-1]
    assert add("توست أسمر") == "توست أسمر 25جم"
    # ‏اللي الدكتور كتب كميته مابيتلمسش، واللي البرنامج مايعرفوش مايتخمّنلوش
    assert add("توست أسمر 3") == "توست أسمر 3"
    assert add("زبادي يوناني 150جم") == "زبادي يوناني 150جم"
    assert add("كبسة ستي") == "كبسة ستي"


def test_every_suggestion_has_an_arabic_preparation_line():
    import re
    for r in F._catalog():
        ar = r.get("basis_ar") or F.BASIS_AR.get(r["basis"])
        assert ar, ("no Arabic wording for", r["text"], r["basis"])
        assert not re.search(r"[A-Za-z]", ar), (r["text"], ar)
    assert all(i["basis_ar"] and i["label"] for i in F.suggest("دجاج"))


def test_a_word_must_start_with_what_is_typed():
    got = _names("بيض")
    # ‏كان len == 8؛ من ٢٨ نوفمبر (ce6ac0c) البيض النيّء مابيتعرضش -- الأوزان
    # بعد الطبخ بس، بقرار صاحب المشروع. فالعدد اتغيّر بالقصد، والاختبار ماتحدّثش.
    assert "بيض مسلوق صلب (USDA 173424)" in got and got, got
    assert not any("نيّء" in n or "نيء" in n for n in got), got
    assert not any(n.startswith("أبيض") or " أبيض" in n for n in got), got    # not 'أبيض'


def test_the_endpoint_is_staff_only_and_changes_nothing():
    anon = H.A.app.test_client()
    r = anon.get("/api/food_suggest", query_string={"q": "دجاج"})
    assert r.status_code in (302, 401, 403), r.status_code
    c = H._staff()
    import re
    # ‏كود الـCSRF فيه ختم وقت بالثانية: لو التحميلتين وقعوا في ثانيتين مختلفتين
    # كان الاختبار بيقع مرة من ست (١ ديسمبر)، والصفحة نفسها ماتغيّرتش
    def page():
        return re.sub(r'(csrf[-_]token"? (?:content|value)=")[^"]+', r"\1", c.get("/preview").get_data(as_text=True))
    before = page()
    j = c.get("/api/food_suggest", query_string={"q": "150 جم دجاج"}).get_json()
    assert j["ok"] and j["q"] == "دجاج" and len(j["items"]) >= 2
    assert page() == before, "asking for suggestions changed the draft"


def test_editing_starts_from_the_stored_text_not_the_translated_display():
    import html as _h
    c = H._staff()
    stored = "100 جم موز + 200 جم حليب كامل الدسم"
    j = c.post("/edit_meal", data={"day_idx": 0, "meal_type": "breakfast", "new_text": stored}).get_json()
    assert j["ok"] and j["new_meal"] == stored and j["display"], j
    c.get("/lang/en")
    page = c.get("/preview").get_data(as_text=True)
    assert 'data-raw="%s"' % _h.escape(stored, quote=True) in page, "stored text missing from the English page"
    shown = page.split('data-type="breakfast"', 1)[1].split('cursor:text">', 1)[1].split("</div>", 1)[0]
    assert "banana" in shown and "موز" not in shown, shown          # display is translated, the stored record is not
    assert "storedMeal(this)" in page and "function showMeal" in page and "textContent.trim().replace(ob.dataset.old" not in page


def test_the_meal_list_cannot_widen_past_its_card_on_a_phone():
    page = H._staff().get("/preview").get_data(as_text=True)
    assert 'grid-template-columns:minmax(0,1fr);gap:8px' in page and ".meal-row{min-width:0;" in page


def test_the_preview_wires_suggestions_to_the_editor_and_the_add_box():
    html = H._staff().get("/preview").get_data(as_text=True)
    assert "function attachSuggest" in html and "attachSuggest(textarea)" in html
    assert "form.add-item input[name=\"text\"]" in html
    assert "serving_g" in html, "الاختيار لازم يكتب جرامات الحصة"


if __name__ == "__main__":
    passed = failed = 0
    for name, fn in sorted(globals().items()):
        if not name.startswith("test_") or not callable(fn):
            continue
        try:
            fn(); print(f"  PASS  {name}"); passed += 1
        except AssertionError as e:
            print(f"  FAIL  {name}\n        {str(e)[:600]}"); failed += 1
    print(f"\n{passed} passed, {failed} failed")
    raise SystemExit(1 if failed else 0)
