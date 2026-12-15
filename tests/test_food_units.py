# -*- coding: utf-8 -*-
"""‏وحدات البيت في جدول الأكل (الكوب والمعلقة والحبة جنب الجرامات).

‏تقييم ١٠ ديسمبر لقى ٥٠٨ صنف من ٩٣٨ من غير وحدة، ووحدات اتحطت بالجملة
على أصناف مالهاش علاقة: "موزة بقري (عرق)" وحدتها "موزة متوسطة ١١٨ جم"
(وزن الموزة الفاكهة، الاسم فيه "موزة")، و١١ فاكهة كلها "ثمرة متوسطة ١٢٠
جم" من الأناناس لليتشي، و"قهوة باللبن" بالمعلقة الكبيرة بس.

Run with:  python3 tests/test_food_units.py
"""

import ast
import collections
import contextlib
import io
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("SECRET_KEY", "test-key")
os.environ.setdefault("ADMIN_PASSWORD", "pw123456")
os.environ["NUTRAX_DB"] = "/tmp/nutrax_food_units_test.db"

with contextlib.redirect_stdout(io.StringIO()):
    import app as A  # noqa: E402,F401
import food_data as F  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROWS = {r["n"]: r for r in F.FOODS}


def _units(name):
    return [tuple(u) for u in ROWS[name].get("units") or []]


def test_the_review_examples_are_fixed():
    assert not any("موز" in u for u, _g in _units("موزة بقري (عرق)")), _units("موزة بقري (عرق)")
    assert ("ثمرة متوسطة", 120) not in _units("أناناس"), _units("أناناس")
    assert any(u == "كوب" for u, _g in _units("قهوة باللبن")), _units("قهوة باللبن")


def test_a_banana_unit_is_only_on_bananas():
    for r in F.FOODS:
        for u, _g in r.get("units") or []:
            if "موزة" in u:
                assert r["n"].startswith("موز ") or r["n"] == "موز", r["n"]


def test_no_fruit_carries_the_bulk_120g_default():
    """‏التين ٥٠ جم والليتشي ١٠ والأناناس كله ~٩٠٠: الـ١٢٠ كانت رقم واحد للكل."""
    bad = [r["n"] for r in F.FOODS if ["ثمرة متوسطة", 120] in (r.get("units") or [])]
    assert not bad, bad


def test_the_foods_the_plans_use_most_have_a_household_unit():
    import meal_canon as C
    import meal_macros as MM
    used = collections.Counter()
    for m in C.library_meals():
        for it in MM.macros(m["meal"])["items"]:
            if it.get("food") in ROWS:
                used[it["food"]] += 1
    missing = [(n, c) for n, c in used.most_common() if c >= 2 and not ROWS[n].get("units")]
    assert not missing, missing


def test_every_unit_has_an_english_label():
    html = open(os.path.join(ROOT, "templates", "analyzer.html"), encoding="utf-8").read()
    m = re.search(r"const UNIT_NAMES = \{\{ \(\{\} if is_ar else (\{.*?\})\)", html)
    names = ast.literal_eval(m.group(1))
    labels = {u for r in F.FOODS for u, _g in r.get("units") or []}
    assert not labels - set(names), sorted(labels - set(names))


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
