# -*- coding: utf-8 -*-
"""النسخة اللي من غير اسم العيادة = ورقة IR Formula بالظبط، بأكل الدكتور.

‏الدكتور (١٢ ديسمبر) بعت IR Formula 1.docx وقال: "محتاج اللي بدون اسم
العيادة يبقى نفس الشكل بالظبط بتعليمات بكل حاجة" -- وبعدها: "بس الأكل
أنا اللي أحطه". فالشكل والتعليمات من الورقة، والأكل من الخطة.

Run with:  python3 tests/test_unbranded_ir_sheet.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("SECRET_KEY", "test-key")
os.environ.setdefault("ADMIN_PASSWORD", "pw123456")

import app as A          # noqa: E402
import plan_engine       # noqa: E402

BASE = {
    "name": "عميل", "age": "30", "gender": "أنثى", "height": "165",
    "weight": "80", "tdee": "2200", "goal_cal": "1700",
    "goal_type": "weight_loss", "culture": "مصري",
    "diet_plan_type": "standard", "symptoms": [], "allergies": [],
}
KIDNEY = dict(BASE, symptoms=["الفشل الكلوي المزمن"])
FISH = dict(BASE, allergies=["الأسماك"], disliked_foods="كبدة")

_C = {}


def _page(data, clean):
    key = (id(data), clean)
    if key not in _C:
        with A.app.test_request_context("/"):
            if id(data) not in _C:
                _C[id(data)] = plan_engine.generate_weekly_plan(dict(data))
            _C[key] = plan_engine.plan_html(dict(data), _C[id(data)], clean=clean)
    return _C[key]


def test_the_unbranded_sheet_carries_the_ir_notes_word_for_word():
    html = _page(BASE, True)
    assert "ملاحظات هامة" in html
    for line in plan_engine.IR_NOTES:
        assert line in html, "‏سطر من تعليمات الورقة ناقص: %s" % line
    assert "مع أطيب الأمنيات بالتوفيق" in html


def test_the_branded_sheet_is_left_as_it_was():
    html = _page(BASE, False)
    assert "ملاحظات هامة" not in html
    assert "fbox" in html


def test_days_and_header_are_the_ir_ones():
    html = _page(BASE, True)
    for d in ("اليوم الاول", "اليوم الثانى", "اليوم الثالث", "اليوم الرابع",
              "اليوم الخامس", "اليوم السادس", "اليوم السابع"):
        assert d in html, "‏%s ناقص" % d
    assert ' corner">' in html, "‏خانة الركن (الوجبة / اليوم) ناقصة"


def test_every_item_is_a_bullet_like_the_docx():
    html = _page(BASE, True)
    assert '<ul class="bl">' in html
    assert html.count("<li>") > 30


def test_the_food_is_the_plan_not_the_docx_sample():
    html = _page(BASE, True)
    assert "قهوة التنحيف كارفر" not in html
    assert "برجر فريش" not in html


def test_no_allowed_forbidden_boxes_for_a_healthy_client():
    body = _page(BASE, True).split("</style>", 1)[1]
    assert "fbox" not in body


def test_a_condition_never_gets_a_food_it_forbids_from_the_notes():
    """‏الورقة مكتوبة "للأشخاص الأصحاء فقط"، وورقة الدكتور بتتبني على
    حالات. لعميل كلى: السبانخ ممنوعة عليه، فماتتطبعش في "المسموح"،
    والجملة اللي بتقول إنها للأصحاء ماتتطبعش على ورقة مريض."""
    html = _page(KIDNEY, True)
    notes = html.split("ملاحظات هامة", 1)[1]
    assert "السبانخ" not in notes
    assert "للأشخاص الأصحاء فقط" not in notes
    assert "ممنوع لحالتك" in notes


def test_an_allergy_or_a_dislike_is_never_offered_as_a_swap():
    """‏سطر "يمكن إستبدال (اللحم - الدجاج - السمك ...)" على ورقة عميل عنده
    حساسية سمك بيقوله يبدّل بالسمك."""
    notes = _page(FISH, True).split("ملاحظات هامة", 1)[1]
    for word in ("السمك", "التونه", "السالمون", "الكبدة"):
        assert word not in notes, "‏%s اتعرض كبديل" % word
    assert "الدجاج" in notes


def test_the_unbranded_sheet_is_still_one_page():
    try:
        import pypdfium2 as pdfium
    except ImportError:
        return
    for data in (BASE, KIDNEY):
        _page(data, True)
        with A.app.test_request_context("/"):
            pdf = plan_engine.build_pdf(dict(data), _C[id(data)], clean=True)
        assert len(pdfium.PdfDocument(pdf)) == 1


def test_the_columns_follow_the_ir_order_and_names():
    """‏الدكتور (١٣ ديسمبر): "السناك بعد الفطار" -- زي الورقة: الافطار،
    وجبة خفيفة، الغداء، العشاء."""
    import re
    html = _page(BASE, True)
    head = re.search(r"<thead><tr>(.*?)</tr></thead>", html, re.S).group(1)
    cols = [re.sub(r"<[^>]+>", "", c).strip()
            for c in re.findall(r"<th[^>]*>(.*?)</th>", head)][1:]
    assert cols == ["الافطار", "وجبة خفيفة", "الغداء", "العشاء"], cols
    # ‏والخانات ماشية مع العناوين: أول صف، تاني خانة = السناك
    branded = _page(BASE, False)
    assert "سناك" in branded, "‏النسخة اللي باسم العيادة اتغيّرت"


def test_the_notes_are_written_like_the_docx_footer():
    """‏"التعليمات تكون مكتوبة بنفس الطريقة بالظبط... شفافة": فوتر الوورد
    غامق ١٠pt (≈١٣px)، وبيبان باهت في الوورد."""
    html = _page(BASE, True)
    css = html.split("</style>")[0]
    assert ".irnotes li { font-size:13.3px" in css
    assert "color:#7f7f7f" in css


if __name__ == "__main__":
    import traceback
    ok = bad = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); ok += 1; print("  PASS ", name)
            except Exception:
                bad += 1; print("  FAIL ", name); traceback.print_exc()
    print("\n%d passed, %d failed" % (ok, bad))
    sys.exit(1 if bad else 0)
