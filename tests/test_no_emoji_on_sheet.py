# -*- coding: utf-8 -*-
"""‏ورقة العميل من غير إيموجي.

‏صاحب المشروع (٥ ديسمبر): "شيل الصور الصغيره جنب الاكل، بحسها مش موقع
برفشنل". الورقة كان فيها إيموجي جنب كل صنف ("🍞 توست أبيض 4 + 🍌 موز")
وجنب اسم كل وجبة (🌅 ☀️ 🌙 🍎)، وفي زرار الـPDF.

‏الإيموجي بيتشال وقت العرض بس: النص المتخزّن بيفضل زي ما هو، لأن
التبديلات الطبية (INGREDIENT_SWAPS) والجداول المحفوظة مكتوبة بيه.

Run with:  python3 tests/test_no_emoji_on_sheet.py
"""

import contextlib
import io
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("SECRET_KEY", "test-key")
os.environ.setdefault("ADMIN_PASSWORD", "pw123456")
os.environ["NUTRAX_DB"] = "/tmp/nutrax_no_emoji_test.db"

with contextlib.redirect_stdout(io.StringIO()):
    import app as A  # noqa: E402

EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿⬀-⯿️]")
MEAL = "🍞 توست أبيض 4 + 🍌 موز 2 + 🥛 زبادي خالي الدسم 330جم"


def _tokens():
    """‏توكن لكل عيّنة: نفس طريقة routes_plans._demo_data في اختيار العميل."""
    import zlib
    import routes_plans as RP
    n = len(RP._DEMO_PROFILES)
    return [next("e%dx%d" % (pi, k) for k in range(1000)
                 if zlib.crc32(("e%dx%d" % (pi, k)).encode()) % n == pi) for pi in range(n)]


def test_a_meal_is_shown_without_emoji_in_both_languages():
    import core
    import routes_plans as RP
    with A.app.test_request_context("/"):
        for fn in (core.meal_sheet, core.meal_en, RP._meal_display):
            out = fn(MEAL)
            assert not EMOJI.search(out), (fn.__name__, out)
            assert out.startswith("توست أبيض 4") and "+ موز 2 +" in out, (fn.__name__, out)
        assert [i["name_label"] for i in core.meal_items(MEAL)][:2] == ["توست أبيض", "موز"]


def test_the_client_sheet_has_no_emoji():
    c = A.app.test_client()
    for tok in _tokens():
        html = c.get("/demo/%s" % tok).get_data(as_text=True)
        found = sorted(set(EMOJI.findall(html)))
        assert not found, (tok, found)


def test_the_pdf_has_no_emoji():
    import routes_plans as RP
    from plan_engine import generate_weekly_plan, sheet_html
    with A.app.test_request_context("/"):
        for tok in _tokens()[:3]:
            data = RP._demo_data(tok)
            data["zigzag"] = RP.zigzag_from_data(data)
            with contextlib.redirect_stdout(io.StringIO()):
                plan = generate_weekly_plan(data, seed="emoji:" + tok)
            found = sorted(set(EMOJI.findall(sheet_html(data, plan))))
            assert not found, (tok, found)


def _template(name):
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    src = open(os.path.join(root, "templates", name), encoding="utf-8").read()
    return re.sub(r"\{#.*?#\}|<!--.*?-->", "", src, flags=re.S)


def test_pricing_and_welcome_have_no_emoji():
    """‏صاحب المشروع (٢٥ ديسمبر): شيل الإيموجي من الأسعار والترحيب وأعلام
    المطابخ. علامة ✓ حرف في الخط، مش إيموجي."""
    from payments import PRICING
    for name in ("pricing.html", "subscription_required.html", "onboarding.html", "request_plan.html"):
        found = sorted(set(EMOJI.findall(_template(name).replace("✓", ""))))
        assert not found, (name, found)
    assert not EMOJI.search(repr(PRICING)), EMOJI.findall(repr(PRICING))


def test_cuisines_have_no_flags():
    flags = re.compile("[\U0001F1E6-\U0001F1FF\U0001F30D]")
    for name in ("generate.html", "preview.html", "knowledge_hub.html"):
        lines = [l.strip()[:80] for l in _template(name).splitlines()
                 if flags.search(l) and re.search("مصري|خليجي|شامي|مغربي|عالمي", l)]
        assert not lines, (name, lines)


def test_the_welcome_page_says_the_doctor_reviews_every_plan():
    """‏الموقع بيعمل مسودة ود. محمد بيراجعها، فـ"مش خوارزمية" ماكانتش دقيقة."""
    src = _template("onboarding.html")
    assert "خوارزمية" not in src and "algorithm" not in src
    assert "كل خطة بيراجعها د. محمد بنفسه" in src


def _pictures(text):
    """‏الإيموجي بس. ✓ ✕ ✎ → حروف في الخط بتاخد لون الكلام، مش صور."""
    return sorted(set(re.sub("[✓✕✎\ufe0f]", "", c) for c in EMOJI.findall(text)) - {""})


def test_no_template_has_emoji():
    """‏صاحب المشروع (٢٥ ديسمبر): "شيل الإيموجي من باقي الصفحات".

    ‏meal_plan.html برّه: مفيش ولا مسار بيفتحها."""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    left = {}
    for name in sorted(os.listdir(os.path.join(root, "templates"))):
        if name.endswith(".html") and name != "meal_plan.html":
            src = re.sub(r"^\s*//.*$", "", _template(name), flags=re.M)
            found = _pictures(src)
            if found:
                left[name] = "".join(found)[:30]
    assert not left, left


def test_no_page_shows_emoji():
    """‏القالب ممكن يبقى نضيف والإيموجي جاية من البيانات (النصايح، الإشعارات)،
    فالصفحات نفسها بتتفتح: كل صفحة من غير رقم في عنوانها، باللغتين."""
    import json
    from datetime import datetime
    now = datetime.now()
    # ‏ملف القاعدة بيفضل بين التشغيلات
    A.db_run("DELETE FROM users WHERE email='nopic@example.test'")
    A.db_run("INSERT INTO users (name, email, password, role, active, email_verified, "
             "onboarded_at, conditions) VALUES (?,?,?,'client',1,1,?,?)",
             ("ندى", "nopic@example.test", "x", now, json.dumps(["سكري", "ضغط الدم", "G6PD"])))
    client = A.db_row("SELECT id FROM users WHERE email='nopic@example.test'")["id"]
    admin = A.db_row("SELECT id FROM users WHERE is_admin=1")["id"]
    skip = ("/logout", "/demo", "/static", "/admin/backup", "/admin/users/export")
    pages = sorted({r.rule for r in A.app.url_map.iter_rules()
                    if "GET" in r.methods and not r.arguments and not r.rule.startswith(skip)})
    bad, opened = {}, 0
    for uid in (None, client, admin):
        for lang in ("ar", "en"):
            for url in pages + (["/admin/users/%d" % client] if uid == admin else []):
                c = A.app.test_client()
                with c.session_transaction() as s:
                    s["lang"] = lang
                    if uid:
                        s["uid"] = uid
                with contextlib.redirect_stdout(io.StringIO()):
                    r = c.get(url)
                if r.status_code != 200 or r.mimetype != "text/html":
                    continue
                opened += 1
                html = re.sub(r"(?m)^\s*//.*$|^const FOODS = .*$", "",
                              re.sub(r"(?s)<!--.*?-->", "", r.get_data(as_text=True)))
                found = _pictures(html)
                if found:
                    bad[(url, lang)] = "".join(found)[:30]
    assert opened > 60, opened
    assert not bad, bad


def test_messages_to_clients_have_no_emoji():
    """‏رسايل الشات والإشعارات والإيميل بتتبني في البايثون، مش في القوالب."""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    left = []
    for name in ("booking_notify.py", "notifications.py", "day_progress.py", "routes_admin.py", "app.py"):
        src = open(os.path.join(root, name), encoding="utf-8").read()
        # ‏get_starter: وجبات بتتخزّن بإيموجيها، والعرض بيشيله (test_the_stored_meal_keeps_its_text)
        src = re.sub(r"(?s)    def get_starter\(.*?\n    empty_plan = ", lambda m: "\n" * m.group(0).count("\n"), src)
        for i, line in enumerate(src.split("\n"), 1):
            code = "" if line.lstrip().startswith(("#", '"""')) else line
            # ‏message_icon بيتعرض في meal_plan.html بس، ودي محدش بيفتحها
            if "message_icon" not in code and '"badge"' not in code and _pictures(code):
                left.append("%s:%d" % (name, i))
    assert not left, left


def test_every_template_that_draws_an_icon_imports_it():
    """‏أيقونة من غير import بتوقّع الصفحة ٥٠٠ ساعة ما تتفتح (حصلت في المعاينة)."""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    bad = []
    for name in sorted(os.listdir(os.path.join(root, "templates"))):
        src = _template(name) if name.endswith(".html") else ""
        if name != "_nx_icons.html" and "nxicon(" in src and not re.search(
                r'from "_nx_icons.html" import nxicon|import "_nx_icons.html"', src):
            bad.append(name)
    assert not bad, bad


def test_the_reference_meals_keep_every_item():
    """‏صنف كان مكتوب بالإيموجي لوحده ("+ 🥗 +") بيختفي من الوجبة لو اتشال."""
    meals = re.findall(r"\{m:'(.*?)',me:'(.*?)',c:", _template("knowledge_hub.html"))
    assert len(meals) > 200, len(meals)
    gone = [m for pair in meals for m in pair
            if any(not re.search(r"[A-Za-z\u0600-\u06FF]", i) for i in re.sub(r"\(.*?\)", "", m).split("+"))]
    assert not gone, gone


def test_the_admin_email_is_sent_without_emoji():
    """‏الإيميل بيتبعت من thread والخطأ فيه بيتاكل، فلو وقع محدش هيعرف."""
    import email
    import email.header
    import notifications as N
    sent = []

    class Box:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def ehlo(self, *a): pass
        def starttls(self, *a, **k): pass
        def login(self, *a): pass
        def quit(self): pass
        def sendmail(self, _from, _to, raw): sent.append(raw)
        def send_message(self, m, *a, **k): sent.append(m.as_string())

    names = ("SMTP_HOST", "SMTP_USER", "SMTP_PASS")
    old, real = [getattr(N, n) for n in names], (N.smtplib.SMTP, N.smtplib.SMTP_SSL)
    try:
        for n in names:
            setattr(N, n, "x")
        N.smtplib.SMTP = N.smtplib.SMTP_SSL = Box
        for kind in list(N.NOTIF_TYPES) + ["unknown"]:
            N.send_admin_email(kind, "عنوان", "رسالة")
    finally:
        for n, v in zip(names, old):
            setattr(N, n, v)
        N.smtplib.SMTP, N.smtplib.SMTP_SSL = real
    assert len(sent) == len(N.NOTIF_TYPES) + 1, len(sent)
    for raw in sent:
        m = email.message_from_string(raw)
        subject = str(email.header.make_header(email.header.decode_header(m["Subject"])))
        body = m.get_payload()[0].get_payload(decode=True).decode("utf-8")
        assert not _pictures(subject + body), subject


def _edit_js(case):
    """‏كود "دوس عشان تعدّل" من preview.html، شغّال على node."""
    import json
    import subprocess
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    src = open(os.path.join(here, "templates", "preview.html"), encoding="utf-8").read()
    a = src.index("function nxPlain(")
    b = src.index("\n}\n", a) + 3
    code = src[a:b] + "\n" + case
    out = subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_the_edit_box_shows_the_meal_without_emoji():
    """‏صاحب المشروع (٧ ديسمبر): "شيل الصور من خانة التعديل كمان". الخانة
    بتبدأ من النص المتخزّن، فكانت بتطلّع الإيموجي اللي اتشال من العرض."""
    shown = _edit_js("console.log(JSON.stringify(nxPlain(%s)))" % __import__("json").dumps(MEAL, ensure_ascii=False))
    assert shown == "توست أبيض 4 + موز 2 + زبادي خالي الدسم 330جم", shown
    src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "templates", "preview.html"), encoding="utf-8").read()
    assert "textarea.value = nxPlain(nxHide(currentText, textarea._nxAllowed));" in src


def test_opening_and_closing_the_edit_box_does_not_rewrite_the_meal():
    """‏الخانة بتحفظ لما تتقفل. لو الدكتور فتحها وقفلها من غير ما يغيّر حاجة،
    الوجبة بتتحفظ زي ما كانت (بإيموجيها)، مش بالنص اللي اتعرض في الخانة."""
    src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "templates", "preview.html"), encoding="utf-8").read()
    assert "if (textarea.value === shownText) newText = currentText;" in src


def test_the_stored_meal_keeps_its_text():
    """‏العرض بس اللي بيتغيّر: الوجبة المتخزّنة زي ما هي."""
    import routes_plans as RP
    from plan_engine import generate_weekly_plan
    with A.app.test_request_context("/"):
        data = RP._demo_data(_tokens()[1])
        data["zigzag"] = RP.zigzag_from_data(data)
        with contextlib.redirect_stdout(io.StringIO()):
            plan = generate_weekly_plan(data, seed="emoji-store")
    assert any(EMOJI.search(d.get("lunch") or "") for d in plan)


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print("PASS", name)
        except Exception as e:  # noqa: BLE001
            failed += 1
            print("FAIL", name, "--", repr(e)[:600])
    print("\n%d passed, %d failed" % (len(tests) - failed, failed))
    sys.exit(1 if failed else 0)
