# -*- coding: utf-8 -*-
"""No Arabic on the screen when the reader picked English.

The site is bilingual, and the way it drifts is always the same: a new string
gets added on one side only. This renders every page in both languages and
fails on any Arabic that reaches an English page.

Three things are deliberately allowed through: the toggle that switches back
to Arabic, stored values (a client's own name, a cuisine key inside a form
value), and the paired name on the food pages, which show the English name
with the Arabic beneath it because that table is a bilingual reference. Meal text and condition names are NOT allowed: those are stored in
Arabic on purpose and have to be translated on the way out.

Run with:  python3 tests/test_translation.py
"""

import json
import os
import re
import sys
from datetime import datetime, timedelta

os.environ.setdefault("SECRET_KEY", "test-key")
# ‏قاعدة خاصة بالاختبار. كانت بتمسح /tmp/nutrax.db وهي قاعدة التشغيل
# المحلي، فتشغيل الاختبارات كان بيضيّع حساب الأدمن.
os.environ.setdefault("NUTRAX_DB", "/tmp/nutrax_suite.db")
if os.path.exists(os.environ["NUTRAX_DB"]):
    os.remove(os.environ["NUTRAX_DB"])

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import session  # noqa: E402
import app as A  # noqa: E402
import meal_database as md  # noqa: E402
from meal_i18n import translate_meal, untranslated_terms  # noqa: E402
from werkzeug.security import generate_password_hash  # noqa: E402

ARABIC = re.compile(r"[؀-ۿ]")
# the language toggle names the other language in its own script, as it should
ALLOWED = {"عربي", "العربية", "ذكر", "أنثى"}


def _mk(name, email, role, **cols):
    row = A.db_row("SELECT id FROM users WHERE email=?", (email,))
    if row:
        return row["id"]
    keys = ["name", "email", "password", "role", "active"] + list(cols)
    vals = [name, email, generate_password_hash("pw"), role, 1] + list(cols.values())
    A.db_run(f"INSERT INTO users ({','.join(keys)}) VALUES ({','.join(['?']*len(keys))})",
             tuple(vals))
    return A.db_row("SELECT id FROM users WHERE email=?", (email,))["id"]


ADMIN = _mk("Admin", "a@t.test", "admin", is_admin=1, onboarded_at=datetime.now())
CLIENT = _mk("Client", "c@t.test", "client", onboarded_at=datetime.now(),
             height=170, weight=80, age=30, gender="ذكر",
             conditions=json.dumps(["سكري النوع الثاني"], ensure_ascii=False))

if not A.db_row("SELECT id FROM payments WHERE user_id=?", (CLIENT,)):
    A.db_run("INSERT INTO payments (user_id,stripe_session_id,plan_key,status,currency,amount,expires_at) "
             "VALUES (?,?,?,?,?,?,?)",
             (CLIENT, "seed", "monthly_subscription", "completed", "EGP", 50000,
              datetime.now() + timedelta(days=20)))

if not A.db_row("SELECT id FROM plan_requests WHERE client_id=?", (CLIENT,)):
    _d = {"goal_type": "weight_loss", "culture": "مصري", "goal_cal": 1600,
          "gender": "ذكر", "height": 170, "weight": 80, "age": 30,
          "diet_plan_type": "standard", "symptoms": ["سكري النوع الثاني"], "notes": ""}
    A.db_run("INSERT INTO plan_requests (client_id,client_name,status,request_data,plan_data) "
             "VALUES (?,?,?,?,?)",
             (CLIENT, "Client", "approved", json.dumps(_d, ensure_ascii=False),
              json.dumps({"data": _d, "plan": []}, ensure_ascii=False)))

# ‏الحجز: من غير خدمة وساعات عمل صفحة /book بتعرض "مش مفتوح" بس، والمسح
# مايشوفش باقي الصفحة. فبنحط خدمة وساعات وطلب معلّق.
if not A.db_row("SELECT id FROM services"):
    A.db_run("INSERT INTO services (name, duration_min, price) VALUES ('Consult', 30, 30000)")
    for _wd in range(7):
        A.db_run("INSERT INTO availability (weekday, start_min, end_min) VALUES (?,0,1440)", (_wd,))
    A.db_run("INSERT INTO booking_settings (name, value) VALUES ('instapay', 'doc@instapay')")
    _at = (datetime.now() + timedelta(days=2)).replace(minute=0, second=0, microsecond=0)
    A.db_run("INSERT INTO appointments (client_id, service_id, start_at, end_at, slot_key) "
             "VALUES (?,1,?,?,?)",
             (CLIENT, _at.strftime("%Y-%m-%d %H:%M:%S"),
              (_at + timedelta(minutes=30)).strftime("%Y-%m-%d %H:%M:%S"),
              _at.strftime("%Y-%m-%dT%H:%M")))

ADMIN_PAGES = ["/dashboard", "/admin/requests", "/admin/users", "/admin/payments",
               "/admin/blocked", "/admin/notifications", "/patients", "/generate",
               "/saved", "/settings", "/clinical", "/knowledge", "/analyzer",
               "/history", "/daily-tips", "/change-password",
               "/admin/calendar", "/admin/booking-settings"]
CLIENT_PAGES = ["/my-plan", "/request-plan", "/my-plans-history", "/settings",
                "/analyzer", "/knowledge", "/daily-tips", "/pricing", "/book",
                "/book/1", "/recommendations"]
PUBLIC_PAGES = ["/", "/login", "/foods", "/foods/chicken-breast", "/pricing",
                "/terms", "/privacy", "/book"]


def visible_arabic(html):
    """Arabic in text the reader actually sees."""
    h = re.sub(r"<(script|style).*?</\1>", "", html, flags=re.S)
    # <option value="مصري"> keeps a stored key; the label is what matters
    h = re.sub(r'<option[^>]*value="[^"]*"[^>]*>.*?</option>', "", h, flags=re.S)
    # the food pages are a bilingual reference: each food shows the English name
    # with the Arabic beneath it on purpose. Those two labels are the only place
    # the other language is meant to appear.
    h = re.sub(r'<[^>]+class="(?:pf-sub|fd-alt)"[^>]*>.*?</[a-z]+>', "", h, flags=re.S)
    out = []
    for line in re.sub(r"<[^>]+>", "\n", h).split("\n"):
        line = " ".join(line.split())
        if line and ARABIC.search(line) and line not in ALLOWED:
            out.append(line)
    return out


def _client(uid=None, role=None, lang="en"):
    c = A.app.test_client()
    with c.session_transaction() as s:
        s["lang"] = lang
        if uid:
            s["uid"] = uid
            s["role"] = role
    return c


def _sweep(uid, role, paths):
    c = _client(uid, role, "en")
    leaks = {}
    for p in paths:
        r = c.get(p, follow_redirects=True)
        assert r.status_code == 200, f"{p} returned {r.status_code} in English"
        found = visible_arabic(r.get_data(as_text=True))
        if found:
            leaks[p] = found[:3]
    return leaks


def test_public_pages_are_english():
    leaks = _sweep(None, None, PUBLIC_PAGES)
    assert not leaks, f"Arabic left on public pages in English mode: {leaks}"


def test_client_pages_are_english():
    leaks = _sweep(CLIENT, "client", CLIENT_PAGES)
    assert not leaks, f"Arabic left on client pages in English mode: {leaks}"


def test_staff_pages_are_english():
    leaks = _sweep(ADMIN, "admin", ADMIN_PAGES)
    assert not leaks, f"Arabic left on staff pages in English mode: {leaks}"


def test_arabic_mode_still_arabic():
    """The other direction: English mode must not have flattened the Arabic."""
    c = _client(ADMIN, "admin", "ar")
    for p in ("/dashboard", "/generate", "/daily-tips"):
        html = c.get(p, follow_redirects=True).get_data(as_text=True)
        assert visible_arabic(html), f"{p} lost its Arabic"


def test_every_meal_in_the_database_translates():
    """A meal with no English falls back to Arabic, which would show up as a
    leak on an English plan. The glossary has to cover the whole database."""
    meals = set()
    # ‏SAFE_BY_SLOT هي اللي بتملا الخانة لما كل الطابور يتصادم مع حالات
    # العميل -- يعني هي بالظبط الوجبات اللي العميل أصعب حالة بياخدها.
    # لو فاتت من الفحص ده، هو اللي بيلاقي عربي في ورقة إنجليزية.
    # ‏CHILD_MEALS جداول الأطفال. أول ما اتكتبت، ورقة الإنجليزي طلعت
    # نُصّها عربي: ١٤ كلمة ناقصة من القاموس كانت كفاية تخلّي ٤٢ وجبة
    # ترجع زي ما هي (translate_meal بترجّع العربي لو فضلت كلمة واحدة).
    for pool in ("WEIGHT_LOSS", "MUSCLE_GAIN", "BULKING", "MAINTENANCE",
                 "SAFE_ALTERNATIVES", "SAFE_BY_SLOT", "KETO_MEALS",
                 "KETO_SNACKS", "KETO_BREAKFAST_NO_EGG_DAIRY",
                 "KETO_DINNER_NO_FISH_DAIRY", "KETO_SNACKS_NO_NUTS_DAIRY",
                 "KETO_LUNCH_NO_FISH_DAIRY",
                 "CHILD_MEALS"):
        node = getattr(md, pool, None)
        if node is None:
            for mod in ("meal_extra", "child_meals"):
                try:
                    node = getattr(__import__(mod), pool, None)
                except ImportError:
                    node = None
                if node is not None:
                    break
        stack = [node]
        while stack:
            cur = stack.pop()
            if isinstance(cur, dict):
                if isinstance(cur.get("meal"), str):
                    meals.add(cur["meal"])
                else:
                    stack.extend(cur.values())
            elif isinstance(cur, (list, tuple)):
                stack.extend(cur)
            elif isinstance(cur, str) and ARABIC.search(cur):
                meals.add(cur)
    assert meals, "found no meals to check"
    missing = {m: untranslated_terms(m) for m in meals if untranslated_terms(m)}
    assert not missing, f"{len(missing)} meals have untranslated terms, e.g. {list(missing.items())[:2]}"


def test_translated_meals_keep_their_numbers():
    """Quantities must survive translation -- a plan is useless without them."""
    for meal in ("🍗 صدر دجاج مشوي 150جم + 🍚 ارز بني 100جم",
                 "🥚 بيض مسلوق 2 + 🧀 جبن قريش 60جم"):
        en = translate_meal(meal)
        assert not ARABIC.search(en), f"not fully translated: {en}"
        for num in re.findall(r"\d+", meal):
            assert num in en, f"quantity {num} lost from {en}"


def test_a_childs_english_sheet_carries_no_arabic():
    """‏الجدول اللي بيتسلّم. القاموس ممكن يغطّي الوجبة ومع ذلك يفضل
    عربي في الورقة (سطر ملاحظة، اسم خانة)، فالفحص على الناتج نفسه."""
    import plan_engine
    import zigzag
    child = {"name": "Child", "age": "10", "gender": "انثى", "height": "152",
             "weight": "108.8", "tdee": "1912", "goal_cal": "1912",
             "goal_type": "weight_loss", "culture": "مصري",
             "diet_plan_type": "standard", "protein_per_kg": "1.3",
             "fat_pct_cal": "30", "symptoms": [], "allergies": [],
             "zigzag_mode": "classic", "activity_level": "light"}
    for culture in ("مصري", "خليجي"):
        data = dict(child, culture=culture)
        data["zigzag"] = zigzag.zigzag_from_data(data)
        with A.app.test_request_context("/"):
            session["lang"] = "en"
            plan = plan_engine.generate_weekly_plan(data)
            html = plan_engine.plan_html(data, plan)
        cells = re.findall(r'<td[^>]*>(.*?)</td>', html, re.S)
        leaks = [re.sub(r"<[^>]+>", "", c).strip()
                 for c in cells if ARABIC.search(re.sub(r"<[^>]+>", "", c))]
        assert not leaks, "‏عربي في ورقة إنجليزية (%s): %s" % (
            culture, leaks[:3])


def test_a_unit_in_the_glossary_does_not_carry_its_own_number():
    """‏كان في المعجم "ملعقة صغيرة" -> "1 tsp" -- الرقم جوه الوحدة.
    والنص العربي أصلاً بيجي "1 ملعقة صغيرة"، فلما المقياس كبّر
    الكمية الورقة طلعت للعميل "olive oil 2 1 tsp".

    الفحص على المعجم كله مش على الملعقة بس: أي وحدة شايلة رقم جواها
    هي نفس الغلطة مستنية كمية تتغير.

    اتنين بس مسموحين، والاتنين الرقم فيهم **ترجمة** مش زيادة:
    العربي فيه رقم أصلاً ("3 ملاعق")، أو العربي مثنّى -- الكلمة
    نفسها معناها اتنين ("ملعقتين"، "شريحتين")، فلازم تطلع "2".
    """
    import meal_i18n
    units = ("g", "ml", "cup", "cups", "tsp", "tbsp", "pcs", "slice",
             "slices", "piece", "pieces")
    rx = re.compile(r"(\d+)\s+(?:%s)\Z" % "|".join(units))
    for src in (meal_i18n.PHRASES, meal_i18n.WORDS):
        for ar, en in src.items():
            m = rx.match(str(en).strip())
            if not m:
                continue
            ar = ar.strip()
            if re.search(r"\d", ar):
                continue                      # ‏الرقم مكتوب في العربي
            is_dual = ar.endswith(("ين", "ان")) and m.group(1) == "2"
            assert is_dual, (
                '"%s" -> "%s": وحدة شايلة رقم جواها. لو الكمية اتغيرت '
                "الورقة هتطبع رقمين جنب بعض" % (ar, en))


def test_a_scaled_spoon_prints_one_number_not_two():
    """‏نفس الغلطة من ناحية المخرج: الورقة اللي العميل بياخدها."""
    import portion_scale
    base = "🧒 زيت زيتون 1 ملعقة صغيرة"
    for factor in (1.0, 1.5, 2.0, 3.0):
        scaled, _eff = portion_scale.scale_meal(base, factor)
        en = translate_meal(scaled)
        assert not re.search(r"\d+\s+\d+\s*(?:tsp|tbsp|cup|g|ml)", en), (
            "‏رقمين جنب بعض على الورقة: %s" % en)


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
            print(f"  FAIL  {name}\n        {str(e)[:300]}")
            failed += 1
    print(f"\n{passed} passed, {failed} failed")
    raise SystemExit(1 if failed else 0)
