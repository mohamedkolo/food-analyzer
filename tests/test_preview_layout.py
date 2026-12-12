# -*- coding: utf-8 -*-
"""‏شاشة المعاينة بشكل "جدول اليوم" (١٢ ديسمبر).

‏صاحب المشروع: "عايز شكل الجداول وانا بحطها يكون أكتر احترافية، أكتر
دقة، والشكل أبسط ... الصفحة كلها تبقى شكل محترف وتكون بسيطة". اتعرضت
عليه ٣ أشكال واختار الأول: تابات للأيام، واليوم جدول (الصنف | الكمية |
المكيال | السعرات)، ومن فوق زرارين بس والباقي في قايمة.

‏الصفحة القديمة كانت ٨٠٠٠ بكسل على الكمبيوتر: الوجبة مكتوبة مرتين
(سطر نص + نفس الأصناف كشرايح)، ٦ زراير فوق، ومربع شرح "٣ طرق لتعديل
الجدول"، والسبع أيام تحت بعض.

Run with:  python3 tests/test_preview_layout.py
"""

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("SECRET_KEY", "test-key")
os.environ.setdefault("ADMIN_PASSWORD", "pw123456")
os.environ["NUTRAX_DB"] = "/tmp/nutrax_preview_layout_test.db"

import app as A            # noqa: E402

A.app.config["WTF_CSRF_ENABLED"] = False

FORM = {
    "action": "generate", "name": "ريم محمد", "phone": "01044443333",
    "age": "38", "gender": "انثى", "height": "162", "weight": "95",
    "tdee": "2350", "goal_cal": "1750", "goal_type": "weight_loss",
    "culture": "مصري", "diet_plan_type": "standard", "activity_mult": "1.55",
    "protein_per_kg": "1.6", "fat_pct_cal": "30", "zigzag_mode": "classic",
}

_PAGE = {}


def _page():
    if "html" not in _PAGE:
        c = A.app.test_client()
        c.post("/login", data={"action": "login", "email": "admin@nutrax.com",
                               "password": "pw123456"})
        c.post("/generate", data=FORM)
        _PAGE["html"] = c.get("/preview").get_data(as_text=True)
    return _PAGE["html"]


def test_the_week_is_seven_tabs_one_day_at_a_time():
    html = _page()
    nav = re.search(r'<nav class="pv-tabs" role="tablist"[^>]*>(.*?)</nav>', html, re.S)
    assert nav, "‏مافيش تابات للأيام"
    tabs = re.findall(r'<button[^>]*role="tab"[^>]*>', nav.group(1))
    assert len(tabs) == 7, len(tabs)
    assert 'aria-selected="true"' in tabs[0]
    assert all('aria-selected="false"' in t for t in tabs[1:])
    panels = re.findall(r'<section class="pv-day[^"]*"[^>]*role="tabpanel"[^>]*>', html)
    assert len(panels) == 7, len(panels)
    assert "hidden" not in panels[0]
    assert all(" hidden" in p for p in panels[1:]), panels[1]


def test_each_tab_carries_the_days_target():
    """‏رسمة التدوير كانت كارت لوحدها. الهدف بقى على تاب اليوم نفسه."""
    nav = re.search(r'<nav class="pv-tabs".*?</nav>', _page(), re.S).group(0)
    assert len(re.findall(r'class="pv-tab-kcal"', nav)) == 7, nav[:600]


def test_only_save_and_send_sit_on_top():
    html = _page()
    head = re.search(r'<header class="pv-head".*?</header>', html, re.S)
    assert head, "‏مافيش هيدر"
    head = head.group(0)
    assert 'id="savePlanBtn"' in head and "data-send-plan" in head
    more = re.search(r'<details class="pv-more".*?</details>', head, re.S)
    assert more, "‏مافيش قايمة ⋯"
    menu = more.group(0)
    for href in ("/generate?edit=1", "/regenerate_plan", 'href="/download_pdf"',
                 "/shopping", "/download_pdf?clean=1"):
        assert href in menu, "‏%s مش في القايمة" % href
    outside = head.replace(menu, "")
    assert "/download_pdf" not in outside and "/shopping" not in outside


def test_the_help_box_and_the_long_unsaved_banner_are_gone():
    html = _page()
    assert "3 طرق لتعديل الجدول" not in html
    assert "الجدول ده لسه مش محفوظ" not in html
    assert 'class="pv-unsaved"' in html


def test_the_specialist_notes_fold_into_one_line():
    html = _page()
    notes = re.search(r'<details class="pv-notes[^"]*"[^>]*>\s*<summary[^>]*>(.*?)</summary>', html, re.S)
    assert notes, "‏ملاحظات الأخصائي مش مطوية"
    assert re.search(r"\d", notes.group(1)), "‏العدد مش في السطر"


def test_an_item_is_a_table_row():
    """‏الاسم، ثم الكمية، ثم المكيال، ثم السعرات، ثم الحذف -- أعمدة ثابتة."""
    html = _page()
    row = re.search(r'<div class="qty-row"[^>]*data-day="0"[^>]*data-type="lunch"[^>]*>(.*?)</div>\s*<!--/qty-row-->',
                    html, re.S).group(1)
    chip = re.search(r'<span class="qty-chip[^"]*"[^>]*>(.*?)</span>\s*(?=<span class="qty-chip|$)',
                     row, re.S).group(1)
    order = [m.group(1) for m in re.finditer(
        r'class="(qty-name|qty-ctl|qty-measure|qty-kcal|qty-btn" data-item="\d+" data-remove)', chip)]
    order = [o.split('"')[0] for o in order]
    assert order[:5] == ["qty-name", "qty-ctl", "qty-measure", "qty-kcal", "qty-btn"], order


def test_the_meal_text_line_is_one_click_away_not_always_on():
    """‏الوجبة كانت مكتوبة مرتين. السطر لسه موجود (تعديل كنص)، بس مقفول."""
    html = _page()
    texts = re.findall(r'<div class="meal-text editable"[^>]*>', html)
    assert texts and all(" hidden" in t for t in texts), texts[0]
    assert html.count('class="text-edit"') == len(texts)


if __name__ == "__main__":
    passed = failed = 0
    for name, fn in sorted(globals().items()):
        if not name.startswith("test_") or not callable(fn):
            continue
        try:
            fn()
            print(f"  PASS  {name}")
            passed += 1
        except Exception as e:
            print(f"  FAIL  {name}\n        {type(e).__name__}: {str(e)[:300]}")
            failed += 1
    print(f"\n{passed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
