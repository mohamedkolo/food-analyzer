# -*- coding: utf-8 -*-
"""‏الكمية المكتوبة في الصنف بتتقري زي ما الدكتور كتبها.

‏مراجعة ٨ ديسمبر لقت إن الحساب بيقرا الكميات غلط بطرق بتكبّر السعرات
أو تصغّرها من غير ما حد ياخد باله:

  "1/4 رغيف عيش بلدي"      -> ٤ أرغفة (٩٦٩ سعرة) ومتعلّمة "مؤكدة"
  "كورن فليكس 3 ملاعق"     -> ٣ أكواب (٤٢٨ سعرة)، والجملة دي البرنامج
                              نفسه بيكتبها في الوجبات
  "ملعقة صغيرة زيت زيتون"  -> ملعقة كبيرة (١٢٤ بدل ٤٤)
  "علبة تونة"              -> ملعقة تونة (١٢ سعرة)
  "اومليت بيضتين"          -> بيضة واحدة

Run with:  python3 tests/test_written_amounts.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("SECRET_KEY", "test-key")
os.environ.setdefault("ADMIN_PASSWORD", "pw123456")
os.environ["NUTRAX_DB"] = "/tmp/nutrax_amounts_test.db"

import meal_macros as MM      # noqa: E402

LOAF = 95.0                   # ‏عيش بلدي: رغيف ٩٥ جم في جدول الأكل


def _item(text):
    r = MM.macros(text)
    assert len(r["items"]) == 1, r["items"]
    return r["items"][0]


def _grams(text):
    return _item(text)["grams"]


def test_a_written_fraction_is_a_fraction_not_the_number_under_the_slash():
    """‏"1/2 رغيف" كان بيتقري "2 رغيف"، و"1/4" أربعة أرغفة."""
    cases = {
        "1/2 رغيف عيش بلدي": LOAF / 2,
        "1/4 رغيف عيش بلدي": LOAF / 4,
        "عيش بلدي 1/2 رغيف": LOAF / 2,
        "3/4 رغيف عيش بلدي": LOAF * 3 / 4,
        "½ رغيف عيش بلدي": LOAF / 2,
    }
    for text, want in cases.items():
        got = _grams(text)
        assert abs(got - want) < 1, "%s: %s جم، المفروض %s" % (text, got, want)


def test_spoons_are_spoons_not_the_first_unit_in_the_table():
    """‏"ملاعق" (الجمع) ماكانتش بتطابق "ملعقة كبيرة"، فالعدد كان بيتضرب في
    أول وحدة في جدول الصنف: نص كوب شوفان، أو كوب كورن فليكس.

    ‏و"ملعقة" من غير حجم = كبيرة، زي ما البرنامج نفسه بيكتب "1 ملعقة" زيت.
    ‏والصنف اللي جدوله فيه كوب بس، الملعقة الكبيرة ١/١٦ منه (مكاييل
    المطبخ: الكوب ١٦ ملعقة كبيرة، والكبيرة ٣ صغيرة).
    """
    cases = {
        "3 ملاعق كبيرة شوفان": 3 * 9.0,      # ‏شوفان: ملعقة كبيرة ٩ جم
        "4 ملاعق شوفان": 4 * 9.0,
        "3 ملعقة شوفان": 3 * 9.0,
        "كورن فليكس 3 ملاعق": 3 * 40.0 / 16,  # ‏كورن فليكس: كوب ٤٠ جم
        "2 ملعقة صغيرة عسل": 2 * 7.0,
    }
    for text, want in cases.items():
        got = _grams(text)
        assert abs(got - want) < 0.6, "%s: %s جم، المفروض %s" % (text, got, want)


def test_a_spoon_the_table_cannot_weigh_is_not_priced_as_another_unit():
    """‏جبن قريش جدوله فيه "قطعة" بس (٣٠ جم): ملعقتين مش قطعتين. الصنف
    يفضل غير محسوم بدل رقم غلط."""
    item = _item("2 ملعقة جبن قريش")
    assert item.get("unresolved"), item
    assert not item.get("cal"), item


def test_a_unit_written_without_a_number_is_one_of_that_unit():
    """‏الوحدة كانت بتتقري بس لو قبلها رقم، فـ"نص رغيف" كانت رغيف كامل
    و"ملعقة صغيرة زيت" ملعقة كبيرة (أول وحدة في الجدول)."""
    cases = {
        "نص رغيف عيش بلدي": 48.0,            # ‏الجدول: نص رغيف ٤٨ جم
        "ربع رغيف عيش بلدي": LOAF / 4,
        "ملعقة صغيرة زيت زيتون": 5.0,
        "زيت زيتون ملعقة صغيرة": 5.0,
        "ملعقة كبيرة زيت زيتون": 14.0,
    }
    for text, want in cases.items():
        got = _grams(text)
        assert abs(got - want) < 0.6, "%s: %s جم، المفروض %s" % (text, got, want)


def test_a_can_the_table_cannot_weigh_is_not_priced_as_a_spoon():
    """‏تونة جدولها فيه ملعقة بس (١٠ جم)، فـ"علبة تونة" كانت ١٢ سعرة.
    وزن العلبة مش في الجدول: الصنف غير محسوم لحد ما يتكتب بالجرام."""
    item = _item("علبة تونة")
    assert item.get("unresolved"), item
    assert not item.get("cal"), item


def test_two_eggs_written_as_one_word_are_two_eggs():
    """‏"بيضتين" (المثنّى) ماكانتش رقم، فـ"اومليت بيضتين" -- وجبة جاهزة في
    البرنامج -- كانت بتتحسب بيضة واحدة."""
    for text in ("🥚 اومليت بيضتين", "🥚 عجة بيضتين", "بيضتين مسلوقتين"):
        got = _grams(text)
        assert abs(got - 100.0) < 0.6, "%s: %s جم، المفروض 100" % (text, got)


if __name__ == "__main__":
    passed = failed = 0
    for name, fn in sorted(globals().items()):
        if not name.startswith("test_") or not callable(fn):
            continue
        try:
            fn()
            print(f"  PASS  {name}")
            passed += 1
        except AssertionError as e:
            print(f"  FAIL  {name}\n        {e}")
            failed += 1
    print(f"\n{passed} passed, {failed} failed")
    raise SystemExit(1 if failed else 0)
