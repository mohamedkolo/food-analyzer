# -*- coding: utf-8 -*-
"""‏"برنامج جديد" في صفحة واحدة، والنظام أول حاجة، وعنوان للورقة.

‏الدكتور (١٣ ديسمبر): "عايز كمان أختار أكتب إيه من فوق low carb ولا low
fat ولا متوسط كارب، وعايز برضه على أي نظام بعمله أبقى أختار من البداية،
وعايز الصفحات بتاعت الاختيار أكتر احترافية ... الأربعة في صفحة واحدة".

Run with:  python3 tests/test_generate_one_page.py
"""

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("SECRET_KEY", "test-key")
os.environ.setdefault("ADMIN_PASSWORD", "pw123456")
os.environ["NUTRAX_DB"] = "/tmp/nutrax_generate_one_page_test.db"

import app as A            # noqa: E402
import plan_engine         # noqa: E402

A.app.config["WTF_CSRF_ENABLED"] = False

FORM = {
    "action": "generate", "name": "ريم", "age": "38", "gender": "انثى",
    "height": "162", "weight": "95", "tdee": "2350", "goal_cal": "1750",
    "goal_type": "weight_loss", "culture": "مصري",
    "diet_plan_type": "standard", "activity_mult": "1.55",
    "protein_per_kg": "1.6", "fat_pct_cal": "30", "zigzag_mode": "off",
}


def _client():
    c = A.app.test_client()
    c.post("/login", data={"action": "login", "email": "admin@nutrax.com",
                           "password": "pw123456"})
    return c


_G = {}


def _form_page():
    if "html" not in _G:
        _G["html"] = _client().get("/generate").get_data(as_text=True)
    return _G["html"]


def test_all_four_sections_are_on_one_page():
    html = _form_page()
    assert ".wz-step { display:none }" not in html, "‏لسه خطوات مخفية"
    assert 'id="wzNext"' not in html and 'id="wzPrev"' not in html, (
        "‏لسه زراير التالي والسابق")
    for sec in ("system", "client", "health", "prefs"):
        assert 'data-step="%s"' % sec in html, sec


def test_the_system_comes_first():
    html = _form_page()
    form = html[html.index('action="/generate"'):]
    assert form.index('name="diet_plan_type"') < form.index('name="age"'), (
        "‏النظام لسه بعد بيانات العميل")


def test_the_sheet_title_can_be_picked():
    html = _form_page()
    picks = re.findall(r'<input[^>]*name="sheet_title"[^>]*value="([^"]*)"', html)
    assert picks == ["", "Low Carb", "Moderate Carb", "Low Fat"], picks


def test_one_generate_button_in_the_side_rail():
    html = _form_page()
    rail = re.search(r'<aside class="gen-rail".*?</aside>', html, re.S)
    assert rail and 'id="wzSubmit"' in rail.group(0), "‏زرار التوليد مش في الجنب"
    assert html.count('type="submit" class="btn btn-success"') == 1


def test_the_title_is_printed_on_top_of_the_sheet():
    c = _client()
    c.post("/generate", data=dict(FORM, sheet_title="Low Carb"))
    import draft_store
    with A.app.test_request_context("/"):
        from flask import session
        with c.session_transaction() as s:
            session.update(s)
        data = draft_store.draft_data()
        plan = draft_store.draft_plan()
        assert data.get("sheet_title") == "Low Carb", data.get("sheet_title")
        for clean in (False, True):
            html = plan_engine.plan_html(dict(data), plan, clean=clean)
            body = html.split("</style>", 1)[1]
            assert '<div class="sheet-title">Low Carb</div>' in body, clean
            assert body.index("sheet-title") < body.index("<table"), clean


def test_no_title_means_the_sheet_is_unchanged():
    with A.app.test_request_context("/"):
        data = dict(FORM)
        data["symptoms"], data["allergies"] = [], []
        html = plan_engine.plan_html(data, clean=True)
    assert 'class="sheet-title"' not in html.split("</style>", 1)[1]


def test_a_made_up_title_is_not_printed():
    with A.app.test_request_context("/"):
        data = dict(FORM, sheet_title="<b>hi</b>")
        data["symptoms"], data["allergies"] = [], []
        html = plan_engine.plan_html(data, clean=True)
    assert 'class="sheet-title"' not in html.split("</style>", 1)[1]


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
