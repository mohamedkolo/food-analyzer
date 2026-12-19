# -*- coding: utf-8 -*-
"""NutraX routes.

The app object, configuration, database layer, auth decorators and shared
template helpers live in core.py. This file holds the routes.
"""

from core import *                      # noqa: F401,F403
import draft_store
# names starting with an underscore are not covered by `import *`
from core import (                      # noqa: F401
    _CULTURE_EN, _GENDER_EN, _clear_login_attempts, _is_login_rate_limited,
    _login_msg, _plan_name, _record_failed_login,
)

# the public, crawlable pages live on their own
import routes_public
app.register_blueprint(routes_public.bp)

# everything that touches money
import routes_billing
app.register_blueprint(routes_billing.bp)

# building and editing a plan
import routes_plans
app.register_blueprint(routes_plans.bp)

# the clinic's own screens
import routes_admin
app.register_blueprint(routes_admin.bp)

# ── الحجز: صفحة العميل وتقويم الأخصائي ──
import routes_booking
app.register_blueprint(routes_booking.bp)

# ── يوميات العميل: المياه، ملاحظات الوجبات، التوصيات، التقييم ──
import client_app
app.register_blueprint(client_app.bp)
import email_codes  # noqa: E402
app.register_blueprint(email_codes.bp)
# ‏الدخول بالبصمة أو Face ID
import passkeys  # noqa: E402
app.register_blueprint(passkeys.bp)

# how a plan is actually built -- pure logic, no routes
from plan_engine import (              # noqa: F401
    ALLERGY_KEYWORDS, parse_user_exclusions, filter_meals_by_exclusions,
    filter_carbs, _rank_by_condition, _apply_clinical_safety_caps,
    generate_weekly_plan, get_allowed_forbidden, build_pdf, _has,
)


@app.route("/login", methods=["GET", "POST"])
@app.route("/", methods=["POST"])
def login():
    if "uid" in session: return redirect("/dashboard")
    lang = session.get("lang", "ar")
    error = ""
    is_success = False
    tab = request.args.get("tab", "login")
    if request.method == "POST":
        check_email = normalize_email(request.form.get("email", ""))
        if is_email_blocked(check_email):
            error = _login_msg("blocked", lang)
            return render_template("login.html", error=error, tab="login", lang=lang, is_success=False)
        action = request.form.get("action")
        if action == "login":
            if _is_login_rate_limited(check_email):
                error = _login_msg("rate_limited", lang)
                return render_template("login.html", error=error, tab="login", lang=lang, is_success=False)
            u = get_user(check_email, request.form.get("password",""))
            if u:
                if not u.get("active", 1):
                    error = _login_msg("inactive", lang)
                elif email_codes.needs_verification(u):
                    # ‏حساب جديد لسه ماأكّدش إيميله: كود الأول، والجلسة بعده.
                    _clear_login_attempts(check_email)
                    nxt = (session.pop("after_login", None) if u.get("onboarded_at") else None)
                    return email_codes.start_verification(u, nxt or "/dashboard")
                else:
                    _clear_login_attempts(check_email)
                    session.permanent = True
                    session["uid"] = u["id"]
                    session["lang"] = u["lang"] or "ar"
                    session["role"] = get_user_role(u)
                    # ‏لو جه من صفحة الحجز وهو مش داخل، بيرجع لموعده اللي
                    # اختاره. القيمة بيكتبها routes_booking بس، من عنده.
                    # ‏وحساب لسه ماعدّاش على الاستبيان بيتحوّل له الأول، فالموعد
                    # بيفضل محفوظ لحد ما الاستبيان يخلص (شوف onboarding).
                    if u.get("onboarded_at"):
                        return redirect(session.pop("after_login", None)
                                        or "/dashboard")
                    return redirect("/dashboard")
            else:
                _record_failed_login(check_email)
                error = _login_msg("bad_creds", lang)
        elif action == "register":
            tab = "register"
            name = request.form.get("name","").strip()
            email = normalize_email(request.form.get("reg_email",""))
            pw = request.form.get("reg_password","")
            country = request.form.get("country","")
            age = request.form.get("age","")
            phone = request.form.get("phone","").strip()
            if not name or not email or not pw or not country or not phone:
                error = _login_msg("all_required", lang)
            elif len(pw) < 6:
                error = _login_msg("pw_short", lang)
            else:
                try: age_int = int(age) if age else None
                except: age_int = None
                r = register(name, email, pw, country, age_int, phone)
                if r == "ok":
                    # ‏الاستبيان الطويل (/register) كان بيبلّغ الدكتور، والتبويب ده لأ،
                    # فعميل يسجّل من هنا كان بيدخل من غير ما حد يعرف.
                    try:
                        new_u = db_row("SELECT id FROM users WHERE email=?", (email,))
                        add_notification(
                            db_run, "new_client", f"عميل جديد سجّل: {name}",
                            f"الاسم: {name}\nالبلد: {country}\nالتليفون: {phone}\nالإيميل: {email}",
                            link="/admin/users",
                            related_user_id=new_u["id"] if new_u else None)
                    except Exception as _e:
                        print(f"notif new_client error: {_e}")
                    error = _login_msg("registered", lang)
                    is_success = True
                    tab = "login"
                else:
                    error = _login_msg("email_taken", lang)
    return render_template("login.html", error=error, tab=tab, lang=lang, is_success=is_success)

@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")

@app.route("/lang/<l>")
def set_lang(l):
    if l in ["ar","en"]: session["lang"] = l
    return redirect(request.referrer or "/dashboard")

@app.route("/dashboard")
@login_required
def dashboard():
    u = get_user_by_id(session["uid"])
    role = get_user_role(u)
    if role == "client":
        return redirect("/my-plan")

    pending_count = 0
    total_clients = 0
    total_plans = 0
    recent_requests = []
    unread_messages = 0
    try:
        pending_count = get_pending_requests_count()
        r = db_row("SELECT COUNT(*) as cnt FROM users WHERE role='client'")
        total_clients = r.get("cnt", 0) if r else 0
        r2 = db_row("SELECT COUNT(*) as cnt FROM plan_requests WHERE status='approved'")
        total_plans = r2.get("cnt", 0) if r2 else 0
        recent_requests = db_rows("SELECT * FROM plan_requests ORDER BY created_at DESC LIMIT 5")
        r3 = db_row("SELECT COUNT(*) as cnt FROM messages WHERE receiver_id=? AND is_read=0", (session["uid"],))
        unread_messages = r3.get("cnt", 0) if r3 else 0
    except:
        pass

    analytics = build_admin_analytics(db_rows)
    # ‏كل أرقام العملاء في ٣ استعلامات، مش ٦ لكل عميل (شوف bulk_client_stats).
    client_stats = bulk_client_stats()
    at_risk = get_at_risk_clients(stats=client_stats)

    # ‏أرقام اللوحة الجديدة: كلها من الجداول، على ساعة القاهرة.
    import dashboard_data as DD
    now_local = client_now(u)
    lang = session.get("lang", "ar")
    week = DD.clients_logging_week(db_rows, now_local.date())
    goal_mix = DD.goal_breakdown(db_rows)
    plans_now = DD.plan_cards(db_rows, datetime.now())
    leaders = DD.streak_leaders(db_rows, lambda uid: client_stats.get(uid, {}))
    recent = DD.recent_ticks(db_rows)
    for r in recent:
        r["meal"] = DD.meal_name(r["meal_key"], lang == "ar")

    return render_template("dashboard.html", user=u, lang=session.get("lang","ar"),
                           greeting=DD.greeting(now_local, lang == "ar"), today=now_local.date(),
                           week=week, week_max=max([d["count"] for d in week] + [1]),
                           active_today=week[-1]["count"], recent_ticks=recent,
                           revenue_chart=analytics["revenue_chart"],
                           revenue_max=analytics["revenue_max"] or 1,
                           tz_name=(u.get("timezone") or "Africa/Cairo"), goal_mix=goal_mix,
                           plan_cards=plans_now, leaders=leaders,
                           role=role, pending_count=pending_count, total_clients=total_clients,
                           total_plans=total_plans, recent_requests=recent_requests,
                           unread_messages=unread_messages, renewals_soon=analytics["renewals_soon"],
                           recently_lost=analytics["recently_lost"], at_risk_clients=at_risk)



@app.route("/me/timezone", methods=["POST"])
@login_required
def save_my_timezone():
    """‏المتصفح بيبعت منطقته الزمنية، فاللوحة تمشي على البلد اللي إنت فيه
    (مصر، الإمارات...) من غير ما حد يختارها بإيده."""
    from zoneinfo import ZoneInfo
    name = ((request.get_json(silent=True) or {}).get("tz") or "").strip()
    try:
        if not name or "/" not in name:
            raise ValueError(name)
        ZoneInfo(name)
    except Exception:
        return jsonify({"ok": False}), 400
    db_run("UPDATE users SET timezone=? WHERE id=?", (name, session["uid"]))
    return jsonify({"ok": True, "tz": name})


def build_weight_progress(user_id, user=None):
    """بيحضّر بيانات رسم تطور الوزن للعميل (نقاط SVG + أرقام + إحصائيات تحفيزية)."""
    out = {"has_data": False, "count": 0, "start": None, "current": None,
           "change": 0.0, "points": "", "dots": [],
           "pace": None, "bmi": None, "bmi_label": "", "bmi_color": "#475569",
           "days_tracking": 0, "message": "", "message_icon": "💪"}
    try:
        logs = db_rows("SELECT weight, logged_at FROM weight_log WHERE user_id=? ORDER BY logged_at ASC LIMIT 60", (user_id,))
    except Exception:
        logs = []
    pts = []
    dates = []
    for r in (logs or []):
        try:
            w = float(r.get("weight"))
        except Exception:
            continue
        v = r.get("logged_at")
        if hasattr(v, "strftime"):
            d = v.strftime("%m/%d")
            dt_obj = v
        else:
            d = str(v)[5:10] if v else ""
            try:
                dt_obj = datetime.fromisoformat(str(v)[:19])
            except Exception:
                dt_obj = None
        pts.append((d, w))
        dates.append(dt_obj)
    if not pts:
        return out
    out["has_data"] = True
    out["count"] = len(pts)
    out["start"] = round(pts[0][1], 1)
    out["current"] = round(pts[-1][1], 1)
    out["change"] = round(pts[-1][1] - pts[0][1], 1)

    # ── مدة المتابعة والمعدل الأسبوعي ──
    try:
        if dates[0] and dates[-1]:
            days = max((dates[-1] - dates[0]).days, 0)
            out["days_tracking"] = days
            if days >= 7 and out["change"] != 0:
                out["pace"] = round(out["change"] / (days / 7.0), 2)
    except Exception:
        pass

    # ── BMI الحالي وتصنيفه ──
    try:
        h = float((user or {}).get("height") or 0)
        if h > 0:
            bmi = pts[-1][1] / ((h / 100) ** 2)
            out["bmi"] = round(bmi, 1)
            if bmi < 18.5:
                out["bmi_label"], out["bmi_color"] = "نحافة", "#1d6fa5"
            elif bmi < 25:
                out["bmi_label"], out["bmi_color"] = "وزن صحي", "#1e4a3d"
            elif bmi < 30:
                out["bmi_label"], out["bmi_color"] = "زيادة وزن", "#b7791f"
            else:
                out["bmi_label"], out["bmi_color"] = "سمنة", "#dc2626"
    except Exception:
        pass

    # ── رسالة تحفيزية حسب هدف العميل واتجاه التغيّر ──
    goal = (user or {}).get("goal") or "weight_loss"
    ch = out["change"]
    if goal in ("muscle_gain", "bulking"):
        if ch > 0:
            out["message"], out["message_icon"] = f"زيادة {abs(ch)} كجم من البداية — عضلاتك بتتبني، كمّل تمرين وبروتين!", "🏋️"
        elif ch < 0:
            out["message"], out["message_icon"] = "الوزن نزل شوية — راجع سعراتك وزوّد البروتين، وكلّم الدكتور لو محتاج تعديل.", "📋"
        else:
            out["message"], out["message_icon"] = "الوزن ثابت — التضخيم محتاج فائض سعرات بسيط، التزم بالخطة.", "⚖️"
    elif goal == "maintain":
        if abs(ch) <= 1:
            out["message"], out["message_icon"] = "وزنك ثابت زي ما هو مطلوب — ده بالظبط هدف المحافظة، ممتاز!", "🎯"
        else:
            out["message"], out["message_icon"] = f"في تغيّر {abs(ch)} كجم — لو مش مقصود راجع التزامك بالخطة.", "📋"
    elif goal == "cutting":
        if ch < 0:
            out["message"], out["message_icon"] = f"نزلت {abs(ch)} كجم مع الحفاظ على عضلاتك — التنشيف ماشي مظبوط، ثبّت البروتين والتمرين!", "🔥"
        elif ch > 0:
            out["message"], out["message_icon"] = "الوزن زاد شوية — في التنشيف راجع سعراتك، وممكن يكون احتباس مياه مؤقت.", "📋"
        else:
            out["message"], out["message_icon"] = "الوزن ثابت — في التنشيف بنستهدف نزول 0.5-1% أسبوعياً، ظبط العجز مع الدكتور.", "⚖️"
    else:  # weight_loss
        if ch < 0:
            out["message"], out["message_icon"] = f"نزلت {abs(ch)} كجم من أول ما بدأت — شغل جامد، استمر!", "🔥"
        elif ch > 0:
            out["message"], out["message_icon"] = "الرحلة فيها طلوع ونزول وده طبيعي — ارجع للخطة من بكرة وهتشوف الفرق.", "🌱"
        else:
            out["message"], out["message_icon"] = "الوزن ثابت حالياً — الثبات مرحلة معروفة، التزم والنزول جاي.", "⏳"

    weights = [p[1] for p in pts]
    wmin, wmax = min(weights), max(weights)
    pad = max(1.0, (wmax - wmin) * 0.15)
    lo, hi = wmin - pad, wmax + pad
    if hi - lo < 1:
        hi = lo + 1
    W, H, PX, PY = 600.0, 200.0, 40.0, 24.0
    n = len(pts)
    def xc(i):
        return W / 2 if n == 1 else PX + (W - 2 * PX) * i / (n - 1)
    def yc(w):
        return PY + (H - 2 * PY) * (1 - (w - lo) / (hi - lo))
    coords = [(round(xc(i), 1), round(yc(w), 1)) for i, (d, w) in enumerate(pts)]
    out["points"] = " ".join(f"{x},{y}" for x, y in coords)
    out["dots"] = [{"x": coords[i][0], "y": coords[i][1], "w": round(pts[i][1], 1), "d": pts[i][0]} for i in range(n)]
    return out

ARABIC_DAYS = ["الاحد","الاثنين","الثلاثاء","الاربعاء","الخميس","الجمعة","السبت"]

# ═══════════════════════════════════════════════
# MEAL TRACKING (تتبع وجبات اليوم + نسبة الالتزام)
# ═══════════════════════════════════════════════



def _streak_from(pd, done_by_date, today, max_days=90):
    """‏حساب التتابع نفسه، من غير قاعدة بيانات. get_meal_streak و
    bulk_client_stats الاتنين بينادوه، فالرقم واحد في الصفحتين."""
    plan = pd.get("plan") or []
    if not plan:
        return 0, 0
    diet_type = (pd.get("data") or {}).get("diet_plan_type", "standard")
    meal_list = get_diet_plan_info(diet_type).get("meals", [])

    # الوجبات المتوقعة لكل يوم أسبوع (0=الأحد..6=السبت) حسب الخطة
    expected_by_weekday = {}
    for i in range(7):
        day = plan[min(i, len(plan) - 1)]
        expected_by_weekday[i] = [k for k in meal_list if day.get(k)]

    def is_complete(d):
        widx = (d.weekday() + 1) % 7
        expected = expected_by_weekday.get(widx, [])
        if not expected:
            return None  # يوم مفيهوش وجبات متوقعة أصلاً — نتجاهله
        done = done_by_date.get(d.strftime("%Y-%m-%d"), set())
        return all(k in done for k in expected)

    current, run, best, counting_current = 0, 0, 0, True
    for back in range(1, max_days + 1):
        complete = is_complete(today - timedelta(days=back))
        if complete is None:
            continue
        if complete:
            run += 1
            best = max(best, run)
            if counting_current:
                current = run
        else:
            run = 0
            counting_current = False

    if is_complete(today):
        current += 1
        best = max(best, current)
    return current, max(best, current)


def get_meal_streak(user_id, max_days=90):
    """بيحسب تتابع الالتزام الحالي (أيام متتالية بالتزام كامل بكل وجبات اليوم) وأطول تتابع، من بيانات meal_checks الموجودة."""
    out = {"current_streak": 0, "best_streak": 0, "badge": None}
    try:
        latest = db_row("""SELECT plan_data FROM plan_requests
                           WHERE client_id=? AND status='approved'
                           ORDER BY updated_at DESC LIMIT 1""", (user_id,))
        if not latest or not latest.get("plan_data"):
            return out
        pd = json.loads(latest["plan_data"])
        if not (pd.get("plan") or []):
            return out
        rows = db_rows("SELECT check_date, meal_key FROM meal_checks WHERE user_id=?", (user_id,))
        done_by_date = {}
        for r in (rows or []):
            d = str(r["check_date"])[:10]
            done_by_date.setdefault(d, set()).add(r["meal_key"])
        out["current_streak"], out["best_streak"] = _streak_from(
            pd, done_by_date, client_now(user_id).date(), max_days)
    except Exception as e:
        print(f"[streak] error: {e}")
        return out

    if out["current_streak"] >= 30:
        out["badge"] = {"emoji": "🏆", "label": "شهر كامل!"}
    elif out["current_streak"] >= 14:
        out["badge"] = {"emoji": "🥇", "label": "أسبوعين متتاليين"}
    elif out["current_streak"] >= 7:
        out["badge"] = {"emoji": "🔥", "label": "أسبوع كامل"}
    elif out["current_streak"] >= 3:
        out["badge"] = {"emoji": "⭐", "label": "بداية قوية"}
    return out


_TRACK_KEYS = ["breakfast", "snack1", "meal1", "pre_workout", "lunch", "post_workout",
               "iftar", "snack", "snack2", "suhoor", "meal2", "dinner"]


def bulk_client_stats(max_days=90):
    """‏التزام الأسبوع والتتابع لكل العملاء، في ٣ استعلامات.

    ‏لوحة الأدمن كانت بتنادي get_meal_tracking وget_meal_streak لكل عميل
    لوحده: ٦ استعلامات للعميل، يعني ٨٦٦ استعلام لـ١٢٠ عميل. على Neon كل
    استعلام رحلة شبكة، فاللوحة كانت بتاخد ثواني كتير. الحساب نفسه واحد:
    week_pct بنفس معادلة get_meal_tracking، والتتابع من _streak_from اللي
    get_meal_streak بيستخدمها (اختبار test_speed بيقارن الاتنين عميل عميل)."""
    import booking
    out = {}
    try:
        users = db_rows("SELECT id, name, email, timezone FROM users WHERE role='client' AND active=1")
        plans = db_rows("""SELECT p.client_id, p.plan_data FROM plan_requests p
                           WHERE p.status='approved' AND p.updated_at = (
                               SELECT MAX(q.updated_at) FROM plan_requests q
                               WHERE q.client_id = p.client_id AND q.status='approved')""")
        since = (booking.utcnow() - timedelta(days=max_days + 2)).date()
        checks = db_rows("SELECT user_id, check_date, meal_key FROM meal_checks WHERE check_date >= ?",
                         (since,))
    except Exception as e:
        print(f"[bulk stats] query error: {e}")
        return out
    plan_of = {}
    for r in plans or []:
        plan_of.setdefault(r["client_id"], r.get("plan_data"))
    done = {}
    for r in checks or []:
        done.setdefault(r["user_id"], {}).setdefault(str(r["check_date"])[:10], set()).add(r["meal_key"])
    utc_now = booking.utcnow()
    for u in users or []:
        uid = u["id"]
        row = {"id": uid, "name": u.get("name") or "-", "email": u.get("email") or "-",
               "has_plan": False, "week_pct": None, "current_streak": 0, "best_streak": 0}
        out[uid] = row
        raw = plan_of.get(uid)
        if not raw:
            continue
        try:
            pd = json.loads(raw)
        except Exception:
            continue
        plan = pd.get("plan") or []
        if not plan:
            continue
        now = booking.to_local(utc_now, booking.tz(u.get("timezone"))).replace(tzinfo=None)
        by_date = done.get(uid, {})
        # ‏نفس get_meal_tracking: وجبات النهارده × ٧، وعلامات من أسبوع لحد دلوقتي
        day = plan[min((now.weekday() + 1) % 7, len(plan) - 1)]
        meal_keys = [k for k in _TRACK_KEYS if day.get(k)]
        week_ago = (now - timedelta(days=6)).strftime("%Y-%m-%d")
        n_week = sum(len(keys) for d, keys in by_date.items() if d >= week_ago)
        row["has_plan"] = True
        row["week_pct"] = min(round(n_week / max(len(meal_keys) * 7, 1) * 100), 100)
        row["current_streak"], row["best_streak"] = _streak_from(pd, by_date, now.date(), max_days)
    return out


def get_at_risk_clients(threshold=40, limit=10, stats=None):
    """عملاء عندهم خطة معتمدة والتزامهم بالوجبات آخر 7 أيام أقل من حد معيّن — إشارة مبكرة إنهم محتاجين متابعة."""
    stats = bulk_client_stats() if stats is None else stats
    out = [{"id": r["id"], "name": r["name"], "email": r["email"], "week_pct": r["week_pct"]}
           for r in stats.values()
           if r["has_plan"] and r["week_pct"] is not None and r["week_pct"] < threshold]
    out.sort(key=lambda x: x["week_pct"])
    return out[:limit]


def send_meal_time_reminders():
    """يفحص وجبات النهاردة لكل عميل عنده خطة معتمدة، ويبعت تذكير لأي وجبة فات وقتها ومتسجلتش (مرة واحدة بس لكل وجبة/يوم)."""
    try:
        clients = db_rows("SELECT id, timezone FROM users WHERE role='client' AND active=1")
    except Exception as e:
        print(f"[meal reminders] users query error: {e}")
        return

    for c in (clients or []):
        uid = c["id"]
        # ‏ساعة العميل هو، مش السيرفر: الفطار الساعة ٨ يعني ٨ في القاهرة.
        now = client_now(c)
        today = now.strftime("%Y-%m-%d")
        try:
            latest = db_row("""SELECT plan_data FROM plan_requests
                               WHERE client_id=? AND status='approved'
                               ORDER BY updated_at DESC LIMIT 1""", (uid,))
            if not latest or not latest.get("plan_data"):
                continue
            pd = json.loads(latest["plan_data"])
            plan = pd.get("plan") or []
            if not plan:
                continue
            diet_type = (pd.get("data") or {}).get("diet_plan_type", "standard")
            plan_info = get_diet_plan_info(diet_type)
            meal_hours = plan_info.get("meal_hours", {})
            labels = plan_info.get("meal_labels", {})
            emojis = plan_info.get("meal_emojis", {})

            idx = (now.weekday() + 1) % 7
            idx = min(idx, len(plan) - 1)
            day = plan[idx]

            checked = {r["meal_key"] for r in (db_rows(
                "SELECT meal_key FROM meal_checks WHERE user_id=? AND check_date=?", (uid, today)) or [])}
            reminded = {r["meal_key"] for r in (db_rows(
                "SELECT meal_key FROM meal_reminders_sent WHERE user_id=? AND check_date=?", (uid, today)) or [])}

            for meal_key in plan_info.get("meals", []):
                if not day.get(meal_key) or meal_key in checked or meal_key in reminded:
                    continue
                hour = meal_hours.get(meal_key)
                if hour is None or now.hour < hour:
                    continue
                push_to_user(uid, f"{emojis.get(meal_key, '🍽️')} فاتك تسجّل {labels.get(meal_key, meal_key)}؟",
                            "متنساش تاخد وجبتك حسب خطتك — سجّلها من التطبيق.",
                            url="/my-plan")
                db_run("INSERT INTO meal_reminders_sent (user_id, check_date, meal_key) VALUES (?,?,?)",
                       (uid, today, meal_key))
        except Exception as e:
            print(f"[meal reminders] user {uid} error: {e}")


# ── تذكير مواعيد الوجبات: فحص دوري في الخلفية كل 30 دقيقة ──
def _meal_reminders_loop():
    import time
    while True:
        try:
            send_meal_time_reminders()
        except Exception as e:
            print(f"[meal reminders] loop error: {e}")
        # ‏تذكيرات المواعيد وانتهاء الطلبات بيركبوا على نفس اللفة بالقصد:
        # لفة تانية بتوقيتها هي كانت هتصحّي القاعدة في أوقات زيادة، وده
        # اللي بيصرف الحصة (README بند ١).
        try:
            import booking_notify
            booking_notify.tick()
        except Exception as e:
            print(f"[booking] tick error: {e}")
        time.sleep(30 * 60)

threading.Thread(target=_meal_reminders_loop, daemon=True).start()


def _weekly_weight_delta(user_id):
    """فرق الوزن بين أول وآخر تسجيل في آخر 7 أيام (None لو أقل من تسجيلين)."""
    try:
        week_ago = datetime.now() - timedelta(days=7)
        logs = db_rows("""SELECT weight, logged_at FROM weight_log
                          WHERE user_id=? AND logged_at >= ? ORDER BY logged_at ASC""",
                       (user_id, week_ago))
        if not logs or len(logs) < 2:
            return None
        return round(float(logs[-1]["weight"]) - float(logs[0]["weight"]), 1)
    except Exception:
        return None


def send_weekly_summaries():
    """يبعت ملخص أسبوعي (وزن + التزام + تتابع) لكل عميل نشط عنده خطة، مرة واحدة بس في الأسبوع لكل عميل."""
    now = datetime.now()
    year, week_num, _ = now.isocalendar()
    week_key = f"{year}-W{week_num:02d}"
    try:
        clients = db_rows("SELECT id FROM users WHERE role='client' AND active=1")
    except Exception as e:
        print(f"[weekly summary] users query error: {e}")
        return

    for c in (clients or []):
        uid = c["id"]
        try:
            if db_row("SELECT id FROM weekly_summary_sent WHERE user_id=? AND week_key=?", (uid, week_key)):
                continue

            tracking = get_meal_tracking(uid)
            if not tracking.get("has_plan"):
                continue

            streak = get_meal_streak(uid)
            delta = _weekly_weight_delta(uid)

            parts = []
            if delta is not None:
                if delta < 0:
                    parts.append(f"نزل وزنك {abs(delta)} كجم")
                elif delta > 0:
                    parts.append(f"زاد وزنك {delta} كجم")
                else:
                    parts.append("وزنك ثابت")
            if tracking.get("week_pct") is not None:
                parts.append(f"التزامك بالوجبات {tracking['week_pct']}%")
            if streak.get("current_streak", 0) > 0:
                parts.append(f"تتابع {streak['current_streak']} يوم 🔥")

            if not parts:
                continue

            push_to_user(uid, "📊 ملخص أسبوعك", "، ".join(parts) + ". كمّل كده!", url="/my-plan")
            db_run("INSERT INTO weekly_summary_sent (user_id, week_key) VALUES (?,?)", (uid, week_key))
        except Exception as e:
            print(f"[weekly summary] user {uid} error: {e}")


# ── ملخص أسبوعي تلقائي: فحص دوري في الخلفية كل 3 ساعات (بيتبعت مرة واحدة بس لكل عميل كل أسبوع) ──
def _weekly_summary_loop():
    import time
    while True:
        try:
            send_weekly_summaries()
        except Exception as e:
            print(f"[weekly summary] loop error: {e}")
        time.sleep(3 * 3600)

threading.Thread(target=_weekly_summary_loop, daemon=True).start()


@app.route("/track/meal", methods=["POST"])
@login_required
def track_meal():
    """العميل بيعلّم ✅ أو يشيل العلامة من وجبة النهارده"""
    meal_key = (request.form.get("meal_key") or "").strip()[:30]
    checked = 1 if request.form.get("checked") == "1" else 0
    day_date = client_now(session["uid"]).strftime("%Y-%m-%d")
    if not meal_key:
        return jsonify({"ok": False}), 400
    try:
        exists = db_row("SELECT id FROM meal_checks WHERE user_id=? AND check_date=? AND meal_key=?",
                        (session["uid"], day_date, meal_key))
        if checked and not exists:
            db_run("INSERT INTO meal_checks (user_id, check_date, meal_key) VALUES (?,?,?)",
                   (session["uid"], day_date, meal_key))
        elif not checked and exists:
            db_run("DELETE FROM meal_checks WHERE id=?", (exists["id"],))
        return jsonify({"ok": True, "checked": checked})
    except Exception as e:
        print(f"track meal error: {e}")
        return jsonify({"ok": False}), 500


@app.route("/my-plan")
@login_required
def my_plan():
    u = get_user_by_id(session["uid"])
    role = get_user_role(u)
    if role in ["admin", "nutritionist"]:
        return redirect("/dashboard")
    latest_plan = None
    pending_request = None
    try:
        latest_plan = db_row("SELECT * FROM plan_requests WHERE client_id=? AND status='approved' ORDER BY updated_at DESC LIMIT 1", (session["uid"],))
        pending_request = db_row("SELECT * FROM plan_requests WHERE client_id=? AND status='pending' ORDER BY created_at DESC LIMIT 1", (session["uid"],))
    except:
        pass
    can_request, days_left, hours_left, last_date = can_request_new_plan(session["uid"])

    tips = get_tips_for_user(u)
    today_tip = tips[datetime.now().day % len(tips)] if tips else None

    weight = build_weight_progress(session["uid"], u)
    tracking = get_meal_tracking(session["uid"])
    streak = get_meal_streak(session["uid"])
    return render_template("my_plan.html", user=u, lang=session.get("lang","ar"),
                           latest_plan=latest_plan, pending_request=pending_request,
                           can_request=can_request, days_left=days_left,
                           hours_left=hours_left, last_request_date=last_date,
                           today_tip=today_tip, weight=weight, tracking=tracking,
                           streak=streak, progress=client_app.today_progress(u),
                           weekly=client_app.week_progress(u))

def _plan_input_error(age, height, weight, lang="ar"):
    """None when age/height/weight are usable, otherwise a message to show.

    Ranges match the form's min/max so client and server agree.
    """
    checks = (
        (age, 10, 100, "العمر", "Age"),
        (height, 100, 230, "الطول", "Height"),
        (weight, 30, 300, "الوزن", "Weight"),
    )
    missing_ar, missing_en = [], []
    for raw, lo, hi, ar, en in checks:
        try:
            val = float(str(raw).strip())
        except (TypeError, ValueError):
            missing_ar.append(ar)
            missing_en.append(en)
            continue
        if not (lo <= val <= hi):
            missing_ar.append(f"{ar} ({lo}-{hi})")
            missing_en.append(f"{en} ({lo}-{hi})")
    if not missing_ar:
        return None
    if lang == "ar":
        return "محتاجين البيانات دي صح عشان نبني الخطة: " + "، ".join(missing_ar)
    return "We need these to build the plan: " + ", ".join(missing_en)


@app.route("/request-plan", methods=["GET","POST"])
@login_required
def request_plan():
    u = get_user_by_id(session["uid"])
    role = get_user_role(u)
    if role in ["admin", "nutritionist"]:
        return redirect("/dashboard")
    can_request, days_left, hours_left, last_date = can_request_new_plan(session["uid"])
    if not can_request:
        return render_template("request_plan_blocked.html", user=u, lang=session.get("lang","ar"),
                               days_left=days_left, hours_left=hours_left, last_request_date=last_date)
    if request.method == "POST":
        can_request_now, _, _, _ = can_request_new_plan(session["uid"])
        if not can_request_now:
            return redirect("/my-plan")
        symptoms = request.form.getlist("symptoms")
        allergies = request.form.getlist("allergies")

        # `request.form.get(k, default)` returns "" when the field is present but
        # blank, so the profile fallback never fired and empty requests were
        # stored with no age/height/weight. Use `or` so blanks fall through.
        _lang = session.get("lang", "ar")
        _height = request.form.get("height") or u.get("height") or ""
        _weight = request.form.get("weight") or u.get("weight") or ""
        _age = request.form.get("age") or u.get("age") or ""

        # the plan cannot be built without these, and the client-side `required`
        # is trivially bypassed, so check here too
        _bad = _plan_input_error(_age, _height, _weight, _lang)
        if _bad:
            return render_template("request_plan.html", user=u, lang=_lang,
                                   diet_plans=DIET_PLAN_TYPES, error=_bad)

        request_data = {
            "height": _height,
            "weight": _weight,
            "age": _age,
            "gender": request.form.get("gender") or u.get("gender") or "ذكر",
            "fat_pct": request.form.get("fat_pct", ""),
            "bmi": request.form.get("bmi", ""),
            "tdee": request.form.get("tdee", ""),
            "goal_cal": request.form.get("goal_cal", ""),
            "goal_type": request.form.get("goal_type", "weight_loss"),
            "culture": request.form.get("culture", "مصري"),
            "diet_plan_type": request.form.get("diet_plan_type", "standard"),
            "symptoms": symptoms,
            "allergies": allergies,
            "liked_foods": request.form.get("liked_foods", ""),
            "disliked_foods": request.form.get("disliked_foods", ""),
            "notes": request.form.get("notes", ""),
        }
        try:
            db_run("""INSERT INTO plan_requests (client_id, client_name, request_data, status) VALUES (?, ?, ?, 'pending')""",
                   (session["uid"], u.get("name","Client"), json.dumps(request_data)))
            if symptoms:
                db_run("UPDATE users SET conditions=? WHERE id=?", (json.dumps(symptoms), session["uid"]))
        except Exception as e:
            print(f"request_plan insert error: {e}")
            return render_template(
                "request_plan.html", user=u, lang=_lang,
                diet_plans=DIET_PLAN_TYPES,
                error=("حصلت مشكلة وإحنا بنسجل الطلب — حاول تاني." if _lang == "ar"
                       else "Something went wrong saving your request -- please try again.")), 500

        # ── إشعار للأدمن: طلب خطة جديد ──
        try:
            add_notification(
                db_run, "plan_request",
                f"طلب خطة جديد من: {u.get('name','عميل')}",
                f"العميل {u.get('name','')} طلب خطة غذائية جديدة. افتح صفحة الطلبات لمراجعتها.",
                link="/admin/requests",
                related_user_id=session["uid"]
            )
        except Exception as _e:
            print(f"notif plan_request error: {_e}")

        return redirect("/my-plan")
    return render_template("request_plan.html", user=u, lang=session.get("lang","ar"), diet_plans=DIET_PLAN_TYPES)














@app.route("/change-password", methods=["GET", "POST"])
@login_required
def change_password():
    """تغيير كلمة السر — لكل المستخدمين بما فيهم الأدمن"""
    u = get_user_by_id(session["uid"])
    error = ""
    success = False
    if request.method == "POST":
        current = request.form.get("current_password", "")
        new_pw = request.form.get("new_password", "")
        confirm = request.form.get("confirm_password", "")
        if not verify_password(u.get("password"), current):
            error = "كلمة السر الحالية غير صحيحة"
        elif len(new_pw) < 6:
            error = "كلمة السر الجديدة لازم تكون 6 أحرف على الأقل"
        elif new_pw != confirm:
            error = "تأكيد كلمة السر غير مطابق"
        elif new_pw == current:
            error = "كلمة السر الجديدة لازم تختلف عن الحالية"
        else:
            try:
                db_run("UPDATE users SET password=? WHERE id=?", (hp(new_pw), session["uid"]))
                success = True
            except Exception as e:
                print(f"change password error: {e}")
                error = "حصلت مشكلة أثناء الحفظ — حاول تاني"
    return render_template("change_password.html", user=u,
                           lang=session.get("lang", "ar"),
                           error=error, success=success)


@app.route("/settings", methods=["GET","POST"])
@login_required
def settings():
    u = get_user_by_id(session["uid"])
    saved = False
    if request.method == "POST":
        db_run("UPDATE users SET height=?, weight=?, age=?, gender=?, goal=?, activity=? WHERE id=?",
            (request.form.get("height"), request.form.get("weight"), request.form.get("age"),
             request.form.get("gender"), request.form.get("goal"), request.form.get("activity"), session["uid"]))
        u = get_user_by_id(session["uid"])
        saved = True
    return render_template("settings.html", user=u, lang=session.get("lang","ar"), saved=saved,
                           passkeys=passkeys.user_passkeys(session["uid"]))

@app.route("/privacy")
def privacy():
    return render_template("privacy.html", lang=session.get("lang", "ar"))


@app.route("/terms")
def terms():
    # pass PRICING so the plan list in the terms cannot drift from what we charge
    return render_template("terms.html", lang=session.get("lang", "ar"), pricing=PRICING)


@app.route("/analyzer")
@subscription_required
def analyzer():
    return render_template("analyzer.html", user=get_user_by_id(session["uid"]),
                           lang=session.get("lang", "ar"),
                           foods_json=json.dumps(food_data.FOODS, ensure_ascii=False))

def _lookup_barcode(code):
    """يجيب بيانات منتج معلّب بالباركود من Open Food Facts. بيرجّع (payload_dict, status_code).

    ‏النسخة الأولى كانت بترفض المنتج لو **أي** قيمة من الأربعة ناقصة.
    وقاعدة Open Food Facts بيملاها مستخدمين، فمنتجات كتير فيها سعرات
    وبروتين والكارب أو الدهون مش مكتوبة -- وكانت بتترفض كلها بسطر
    "البيانات الغذائية ناقصة".

    ‏والعكس (نحط صفر مكان الناقص) أسوأ: "دهون 0 جم" على كارت بيتقرا
    قدام مريض مرارة أو كبد دهني كدب. فالناقص بيترجّع None، والكارت
    بيكتب "غير مذكور" -- اللي مش معروف يفضل مش معروف.
    """
    clean_code = re.sub(r"\D", "", code or "")[:20]
    if not clean_code:
        return {"ok": False, "error": "باركود غير صالح"}, 400

    try:
        import barcode_scan
        p = barcode_scan.fetch_product(clean_code)
    except Exception as e:
        print(f"[barcode] fetch error: {e}")
        return {"ok": False, "error": "تعذر الاتصال بقاعدة بيانات الباركود"}, 502

    if not p:
        return {"ok": False, "error": "المنتج ده مش موجود في القاعدة"}, 404

    payload = _barcode_food(p, clean_code)
    if payload is None:
        return {"ok": False, "error": "البيانات الغذائية لهذا المنتج ناقصة"}, 404
    return {"ok": True, "food": payload}, 200


# ‏كام كيلوجول في الكيلوكالوري
_KJ_PER_KCAL = 4.184


def _barcode_num(nutriments, key):
    """‏الرقم ده مكتوب فعلاً؟ بترجّع float أو None -- مش صفر.

    ‏القيمة الفاضية والصفر الحقيقي حاجتين مختلفتين: منتج دهونه صفر
    (مياه، شاي) مكتوب فيه 0، ومنتج الشركة مامَلتش خانة دهونه مكتوب
    فيه ولا حاجة. خلطهم بيخلي الكارت يقول رقم مش موجود.
    """
    value = (nutriments or {}).get(key)
    if value is None or value == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number < 0:
        return None
    return number


def _off_name(value):
    """‏الاسم من Open Food Facts من غير علامات HTML.

    ‏الأسامي هناك بيكتبها أي حد، والكارت بيتبني بـinnerHTML وجوّه
    data-food='...'. والبحث بالاسم بيجيب عشر منتجات غريبة مرة واحدة
    بدل منتج واحد صوّرته بإيدك.
    """
    text = re.sub(r"[<>&\"'`\\]", " ", str(value or ""))
    return " ".join(text.split())[:120]


def _barcode_food(product, clean_code):
    """‏منتج Open Food Facts -> كارت المحلل، أو None لو مافيش سعرات."""
    nutr = product.get("nutriments") or {}

    cal = _barcode_num(nutr, "energy-kcal_100g")
    if cal is None:
        # ‏منتجات أوروبية كتير بتكتب الطاقة بالكيلوجول بس
        kj = _barcode_num(nutr, "energy-kj_100g")
        if kj is None:
            kj = _barcode_num(nutr, "energy_100g")
        if kj is not None:
            cal = kj / _KJ_PER_KCAL
    if cal is None:
        # ‏السعرات هي الحد الأدنى: من غيرها الكارت مالوش معنى
        return None

    protein = _barcode_num(nutr, "proteins_100g")
    carbs = _barcode_num(nutr, "carbohydrates_100g")
    fat = _barcode_num(nutr, "fat_100g")

    missing = [label for label, value in
               (("بروتين", protein), ("كارب", carbs), ("دهون", fat))
               if value is None]

    name_ar = _off_name(product.get("product_name_ar"))
    name_en = _off_name(product.get("product_name") or product.get("generic_name"))
    note = ("من قاعدة بيانات Open Food Facts (منتج معلّب) — "
            "تأكد من مطابقة الباركود للمنتج.")
    if missing:
        note += (" والشركة مش كاتبة %s على العبوة، فمكتوب \"غير مذكور\" — "
                 "مش صفر." % " ولا ".join(missing))
    return {
        "n": name_ar or name_en or "منتج بدون اسم",
        "en": name_en if name_ar and name_en != name_ar else "",
        "cat": "packaged",
        "cal": int(round(cal)),
        "p": round(protein, 1) if protein is not None else None,
        "c": round(carbs, 1) if carbs is not None else None,
        "f": round(fat, 1) if fat is not None else None,
        "missing": missing,
        "safe": [], "units": [],
        "note": note,
        "tip": "", "barcode": clean_code,
    }


@app.route("/api/food/barcode/<code>")
@subscription_required
def food_barcode_lookup(code):
    payload, status = _lookup_barcode(code)
    return jsonify(payload), status


def _search_foods(query):
    """‏اسم منتج -> كروت من Open Food Facts. بيرجّع (payload_dict, status_code).

    ‏نفس تحويل الباركود (_barcode_food): الناقص None مش صفر، واللي
    مالوش سعرات مالوش كارت.
    """
    import barcode_scan
    q = " ".join(str(query or "").split())[:60]
    if len(q) < 2:
        return {"ok": False, "error": "اكتب حرفين على الأقل"}, 400
    try:
        products = barcode_scan.search_products(q)
    except barcode_scan.SearchBusy:
        return {"ok": False, "error": "البحث في المنتجات المعلّبة عليه ضغط، جرّب تاني بعد دقيقة"}, 429
    except Exception as e:  # noqa: BLE001 -- شبكة أو رد بايظ: الرسالة تقول، والصفحة تكمّل
        print(f"[off-search] fetch error: {type(e).__name__}")
        return {"ok": False, "error": "تعذر الاتصال بقاعدة المنتجات المعلّبة"}, 502
    foods = []
    for p in products:
        food = _barcode_food(p, barcode_scan.clean_code(p.get("code")))
        if food is not None:
            foods.append(food)
    if not foods:
        return {"ok": False, "error": "مفيش منتج معلّب بالاسم ده في Open Food Facts"}, 404
    return {"ok": True, "foods": foods[:10]}, 200


@app.route("/api/food/search")
@subscription_required
def food_name_search():
    payload, status = _search_foods(request.args.get("q", ""))
    return jsonify(payload), status


# ═══════════════════════════════════════════════════════════════════
# DEVELOPER API PLATFORM — صفحات + endpoints للمطورين الخارجيين
# ═══════════════════════════════════════════════════════════════════

@app.route("/developers")
def developers_docs():
    """صفحة عامة: شرح الـ API + الأسعار — متاحة للجميع من غير تسجيل دخول."""
    u = get_user_by_id(session["uid"]) if "uid" in session else None
    user_currency = detect_currency(u.get("country")) if u else "USD"
    return render_template("api_docs.html", user=u, lang=session.get("lang", "ar"),
                           tiers=API_TIERS, user_currency=user_currency)


@app.route("/dashboard/api")
@login_required
def api_dashboard():
    u = get_user_by_id(session["uid"])
    usage = get_usage_info(session["uid"], db_row, db_run)
    user_currency = detect_currency(u.get("country")) if u else "USD"
    return render_template("api_dashboard.html", user=u, lang=session.get("lang", "ar"),
                           usage=usage, tiers=API_TIERS, user_currency=user_currency,
                           api_base=request.url_root.rstrip("/"))


@app.route("/dashboard/api/regenerate", methods=["POST"])
@login_required
def api_regenerate_key():
    regenerate_api_key(session["uid"], db_row, db_run)
    return redirect("/dashboard/api")


@app.route("/dashboard/api/checkout/<tier_key>")
@login_required
def api_checkout(tier_key):
    u = get_user_by_id(session["uid"])
    if tier_key not in API_TIERS or not API_TIERS[tier_key]["prices"]:
        return redirect("/dashboard/api")
    currency = request.args.get("currency", "").upper()
    if currency not in get_supported_currencies():
        currency = detect_currency(u.get("country"))
    try:
        checkout_session = create_api_checkout_session(u, tier_key, currency)
        return redirect(checkout_session.url, code=303)
    except Exception as e:
        import traceback; traceback.print_exc()
        return render_template("payment_cancel.html", user=u, lang=session.get("lang", "ar"),
                               error=f"خطأ في إنشاء جلسة الدفع: {str(e)}"), 500


@app.route("/api/v1/health")
def api_v1_health():
    return jsonify({"ok": True, "service": "nutrax-api", "time": datetime.now().isoformat()})


@app.route("/api/v1/meal-plan", methods=["POST"])
@csrf.exempt
@require_api_key
def api_v1_meal_plan():
    """بيولّد خطة وجبات أسبوعية كاملة — نفس محرك توليد الخطط بتاع الموقع، متاح كـ API لمطورين تانيين."""
    body = request.get_json(silent=True) or {}
    data = {
        "goal_type": body.get("goal_type", "weight_loss"),
        "culture": body.get("culture", "مصري"),
        "diet_plan_type": body.get("diet_plan_type", "standard"),
        "activity_level": body.get("activity_level", "regular"),
        "symptoms": body.get("conditions") or body.get("symptoms") or [],
        "allergies": body.get("allergies") or [],
        "disliked_foods": body.get("disliked_foods", ""),
        "notes": body.get("notes", ""),
        "user_id": 0,
    }
    if data["culture"] not in ["مصري", "خليجي", "شامي", "مغربي", "عالمي"]:
        return jsonify({"ok": False, "error": "invalid_culture",
                         "message": "culture لازم يكون واحد من: مصري, خليجي, شامي, مغربي, عالمي"}), 400
    try:
        plan = generate_weekly_plan(data)
    except Exception as e:
        print(f"[api/v1/meal-plan] error: {e}")
        return jsonify({"ok": False, "error": "generation_failed"}), 500
    return jsonify({"ok": True, "plan": plan, "meta": {
        "goal_type": data["goal_type"], "culture": data["culture"],
        "diet_plan_type": data["diet_plan_type"], "days": len(plan),
    }})


@app.route("/api/v1/food/barcode/<code>")
@require_api_key
def api_v1_barcode(code):
    payload, status = _lookup_barcode(code)
    return jsonify(payload), status


@app.route("/planner")
@staff_required
def planner():
    return redirect("/generate")

@app.route("/clinical")
@staff_required
def clinical():
    return render_template("clinical.html", user=get_user_by_id(session["uid"]), lang=session.get("lang","ar"))

@app.route("/history")
@login_required
def history():
    u = get_user_by_id(session["uid"])
    logs = db_rows("SELECT * FROM weight_log WHERE user_id=? ORDER BY logged_at DESC LIMIT 30", (session["uid"],))
    can_log, days_left, hours_left = can_log_weight(session["uid"])
    return render_template("history.html", user=u, lang=session.get("lang","ar"),
                           logs=logs, can_log_weight=can_log, days_left=days_left, hours_left=hours_left)

@app.route("/log_weight", methods=["POST"])
@login_required
def log_weight():
    can_log, _, _ = can_log_weight(session["uid"])
    if not can_log: return redirect("/history")
    w = request.form.get("weight")
    if w:
        try:
            w_float = float(w)
            if 20 < w_float < 300:
                db_run("INSERT INTO weight_log (user_id,weight) VALUES (?,?)", (session["uid"], w_float))
        except: pass
    return redirect("/history")

@app.route("/knowledge")
@login_required
def knowledge():
    u = get_user_by_id(session["uid"])
    return render_template("knowledge_hub.html", user=u, lang=session.get("lang","ar"))

@app.route("/daily-tips")
@login_required
def daily_tips():
    u = get_user_by_id(session["uid"])
    tips = get_tips_for_user(u)
    return render_template("daily_tips.html", user=u, lang=session.get("lang","ar"),
                           tips=tips, today_index=datetime.now().day % len(tips) if tips else 0)


# ═══════════════════════════════════════════════════
# CHAT/MESSAGING SYSTEM
# ═══════════════════════════════════════════════════

@app.route("/messages")
@login_required
def messages():
    """View all conversations - safe if table missing"""
    # Check subscription for clients
    user = get_user_by_id(session["uid"])
    role = get_user_role(user)
    if role == "client" and not has_active_access(session["uid"], db_row):
        return redirect("/subscription-required?reason=chat")

    try:
        if DATABASE_URL:
            db_run("""CREATE TABLE IF NOT EXISTS messages (id SERIAL PRIMARY KEY, sender_id INTEGER, receiver_id INTEGER, message TEXT, is_read INTEGER DEFAULT 0, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
        else:
            db_run("""CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY AUTOINCREMENT, sender_id INTEGER, receiver_id INTEGER, message TEXT, is_read INTEGER DEFAULT 0, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
    except: pass

    user = get_user_by_id(session["uid"])
    role = get_user_role(user)

    if role in ['admin', 'nutritionist']:
        return render_template("messages_list.html", conversations=_staff_conversations(user),
                               user=user, lang=session.get("lang","ar"))
    else:
        admin = db_row("SELECT * FROM users WHERE role='admin' OR is_admin=1 ORDER BY id LIMIT 1")
        if not admin: return redirect("/dashboard")
        return redirect(f"/messages/{admin['id']}")


def _staff_conversations(user):
    """قايمة محادثات الدكتور: طلبين للقاعدة بدل اتنين لكل عميل (messages_view)."""
    import messages_view
    clients = db_rows("SELECT * FROM users WHERE role='client' OR role IS NULL ORDER BY name")
    rows = db_rows("SELECT sender_id, receiver_id, message, is_read, created_at FROM messages "
                   "WHERE sender_id=? OR receiver_id=?", (user["id"], user["id"]))
    return messages_view.conversations(user["id"], rows, clients,
                                       user.get("timezone") or "Africa/Cairo",
                                       session.get("lang", "ar"))


@app.route("/messages/<int:other_id>", methods=["GET","POST"])
@login_required
def chat(other_id):
    user = get_user_by_id(session["uid"])
    # Subscription gate for clients
    role = get_user_role(user)
    if role == "client" and not has_active_access(session["uid"], db_row):
        return redirect("/subscription-required?reason=chat")

    other = get_user_by_id(other_id)
    if not other: return redirect("/messages")

    # عميل يقدر يكلم الستاف (الأدمن/الأخصائي) بس، مش أي مستخدم تاني
    if role == "client":
        other_role = get_user_role(other)
        if other_role not in ("admin", "nutritionist"):
            return redirect("/messages")

    if request.method == "POST":
        msg = request.form.get("message", "").strip()
        if msg:
            db_run("INSERT INTO messages (sender_id, receiver_id, message) VALUES (?,?,?)",
                   (user["id"], other_id, msg))
            # ── إشعار للأدمن لو الراسل عميل ──
            try:
                if role == "client":
                    preview_txt = (msg[:120] + "…") if len(msg) > 120 else msg
                    add_notification(
                        db_run, "new_message",
                        f"رسالة جديدة من: {user.get('name','عميل')}",
                        preview_txt,
                        link=f"/messages/{user['id']}",
                        related_user_id=user["id"]
                    )
            except Exception as _e:
                print(f"notif new_message error: {_e}")
            # ── إشعار موبايل للعميل لو الراسل ستاف (أدمن/أخصائي) ──
            try:
                if role in ("admin", "nutritionist"):
                    preview_txt = (msg[:120] + "…") if len(msg) > 120 else msg
                    push_to_user(other_id, "رسالة جديدة من د. محمد",
                                 preview_txt, url="/messages")
            except Exception as _e:
                print(f"push to client (msg) error: {_e}")
        return redirect(f"/messages/{other_id}")

    db_run("UPDATE messages SET is_read=1 WHERE sender_id=? AND receiver_id=?", (other_id, user["id"]))

    msgs = db_rows("""SELECT * FROM messages 
                    WHERE (sender_id=? AND receiver_id=?) OR (sender_id=? AND receiver_id=?)
                    ORDER BY created_at ASC""",
                  (user["id"], other_id, other_id, user["id"]))

    import messages_view
    staff = role in ("admin", "nutritionist")
    items = messages_view.thread(msgs, user["id"], user.get("timezone") or "Africa/Cairo",
                                 session.get("lang", "ar"))
    return render_template("chat.html", messages=msgs, items=items, user=user, other=other,
                           other_role=get_user_role(other), is_staff=staff,
                           conversations=_staff_conversations(user) if staff else None,
                           lang=session.get("lang","ar"))


# ═══════════════════════════════════════════════════
# NOTIFICATIONS (إشعارات الأدمن)
# ═══════════════════════════════════════════════════







@app.route("/track/whatsapp-click", methods=["POST"])
def track_whatsapp_click():
    """بيتنادى من زرار واتساب (JS) عشان نسجّل إشعار إن العميل ضغط للدفع"""
    try:
        data = request.get_json(silent=True) or {}
        plan = (data.get("plan") or "خطة").strip()
        price = (data.get("price") or "").strip()
        source = (data.get("source") or "").strip()
        uid = session.get("uid")
        who = "زائر"
        if uid:
            u = get_user_by_id(uid)
            if u:
                who = u.get("name") or u.get("email") or "عميل"
        title = f"ضغط دفع واتساب: {who}"
        msg = f"العميل ضغط زرار واتساب للاشتراك في «{plan}»"
        if price:
            msg += f" بسعر {price}"
        if source:
            msg += f" (من {source})"
        add_notification(db_run, "payment_click", title, msg,
                         link="/admin/payments", related_user_id=uid)
    except Exception as _e:
        print(f"notif whatsapp click error: {_e}")
    return jsonify({"ok": True})


# ═══════════════════════════════════════════════════
# REJECT PLAN REQUEST
# ═══════════════════════════════════════════════════



# ═══════════════════════════════════════════════════
# BLOCK / UNBLOCK USERS  
# ═══════════════════════════════════════════════════









@app.route("/regenerate_plan", methods=["POST"])
@staff_required
def regenerate_plan():
    data = draft_store.draft_data()
    if not data: return redirect("/generate")
    draft_store.set_draft(plan=generate_weekly_plan(data))
    return redirect("/preview")

@app.route("/download_pdf")
@login_required
def download_pdf():
    data = draft_store.draft_data()
    plan = draft_store.draft_plan()
    u = get_user_by_id(session["uid"])
    role = get_user_role(u)
    if role == "client":
        try:
            latest = db_row("SELECT * FROM plan_requests WHERE client_id=? AND status='approved' ORDER BY updated_at DESC LIMIT 1", (session["uid"],))
            if latest and latest.get("plan_data"):
                pd = json.loads(latest["plan_data"])
                data = pd.get("data")
                plan = pd.get("plan")
        except: pass
    if not data: return redirect("/dashboard")
    # تحميل الـPDF معناه إن الدكتور خلص الجدول -- ده وقت الحفظ
    if role != "client":
        try:
            from routes_plans import commit_plan
            commit_plan(data, plan)
        except Exception as _e:
            log_error("commit on download", _e)
    try:
        # ‏clean=1: ورقة من غير اسم العيادة ولا اسم المُعِد ولا رقم الملف.
        # الدكتور بيشتغل في أكتر من عيادة، ومايسلّمش عميل هناك ورقة عليها
        # اسم مكان تاني. الكلام الطبي كله زي ما هو.
        clean = request.args.get("clean") in ("1", "true", "yes")
        pdf_bytes = build_pdf(data, plan, clean=clean)
        buf = io.BytesIO(pdf_bytes); buf.seek(0)
        name = data.get("name","plan").replace(" ","_")
        fname = (f"{name}.pdf" if clean else f"NutraX_{name}.pdf")
        return send_file(buf, as_attachment=True, download_name=fname, mimetype="application/pdf")
    except Exception as e:
        import traceback; traceback.print_exc()
        return f"خطأ: {str(e)}", 500


@app.route("/patients")
@staff_required
def patients():
    u = get_user_by_id(session["uid"])
    search = request.args.get("q","")
    status_filter = request.args.get("status","")
    sql = "SELECT * FROM patients WHERE user_id=?"
    params = [session["uid"]]
    if search: sql += " AND name LIKE ?"; params.append(f"%{search}%")
    if status_filter: sql += " AND status=?"; params.append(status_filter)
    sql += " ORDER BY created_at DESC"
    try: pts = db_rows(sql, tuple(params))
    except: pts = []
    return render_template("patients.html", user=u, lang=session.get("lang","ar"),
                           patients=pts, search=search, status=status_filter)

@app.route("/patients/new", methods=["GET","POST"])
@staff_required
def new_patient():
    u = get_user_by_id(session["uid"])
    if request.method == "POST":
        db_run("""INSERT INTO patients (user_id,name,age,gender,height,weight,fat_pct,bmi,tdee,goal_cal,conditions,notes) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (session["uid"], request.form.get("name",""), request.form.get("age",0),
             request.form.get("gender","ذكر"), request.form.get("height",0),
             request.form.get("weight",0), request.form.get("fat_pct",0),
             request.form.get("bmi",0), request.form.get("tdee",0),
             request.form.get("goal_cal",1400),
             json.dumps(request.form.getlist("conditions")),
             request.form.get("notes","")))
        return redirect("/patients")
    return render_template("new_patient.html", user=u, lang=session.get("lang","ar"))

@app.route("/patients/<int:pid>")
@staff_required
def view_patient(pid):
    u = get_user_by_id(session["uid"])
    pt = db_row("SELECT * FROM patients WHERE id=? AND user_id=?", (pid, session["uid"]))
    if not pt: return redirect("/patients")
    plans = db_rows("SELECT * FROM saved_plans WHERE user_id=? ORDER BY created_at DESC LIMIT 10", (session["uid"],))
    return render_template("view_patient.html", user=u, lang=session.get("lang","ar"), patient=pt, plans=plans)

@app.route("/patients/<int:pid>/generate")
@staff_required
def patient_generate(pid):
    pt = db_row("SELECT * FROM patients WHERE id=? AND user_id=?", (pid, session["uid"]))
    if not pt: return redirect("/patients")
    data = {
        "name": pt["name"], "age": pt["age"], "gender": pt["gender"],
        "height": pt["height"], "weight": pt["weight"], "fat_pct": pt["fat_pct"],
        "bmi": pt["bmi"], "tdee": pt["tdee"], "goal_cal": pt["goal_cal"],
        "goal_type": "weight_loss", "culture": "مصري", "diet_plan_type": "standard",
        "symptoms": json.loads(pt["conditions"] or "[]"), "notes": pt["notes"] or "",
    }
    draft_store.set_draft(data=data, plan=generate_weekly_plan(data))
    return redirect("/preview")

@app.route("/patients/<int:pid>/status/<s>")
@staff_required
def update_patient_status(pid, s):
    if s in ["draft","published"]:
        db_run("UPDATE patients SET status=? WHERE id=? AND user_id=?", (s, pid, session["uid"]))
    return redirect(f"/patients/{pid}")

@app.route("/patients/<int:pid>/delete", methods=["POST"])
@staff_required
def delete_patient(pid):
    db_run("DELETE FROM patients WHERE id=? AND user_id=?", (pid, session["uid"]))
    return redirect("/patients")


# ═══════════════════════════════════════════════════════════════════
# ADMIN USER PROFILE - صفحة العميل الشاملة
# ═══════════════════════════════════════════════════════════════════



















# ═══════════════════════════════════════════════════════════════════
# ONBOARDING WIZARD - استبيان العملاء الجداد
# ═══════════════════════════════════════════════════════════════════

ONBOARDING_EXEMPT = {
    "login", "logout", "set_lang", "onboarding", "static", "health", "assetlinks",
    "stripe_webhook", "check_access_endpoint", "register",
    "track_whatsapp_click", "pricing", "payment_cancel",
    "developers_docs", "api_v1_health", "api_v1_meal_plan", "api_v1_barcode",
}

@app.before_request
def check_onboarding_status():
    """Middleware: العملاء الجداد بيتحولوا للاستبيان تلقائياً"""
    if not request.endpoint or request.endpoint in ONBOARDING_EXEMPT:
        return None
    if request.path.startswith("/static") or request.path.startswith("/webhook") or request.path.startswith("/track") or request.path.startswith("/push"):
        return None
    if "uid" not in session:
        return None
    try:
        user = get_user_by_id(session["uid"])
        if not user:
            return None
        if user.get("is_admin") or user.get("role") in ("admin", "nutritionist"):
            return None
        if user.get("onboarded_at"):
            return None
        if request.path != "/onboarding":
            return redirect("/onboarding")
    except Exception as e:
        print(f"Onboarding middleware error: {e}")
    return None


# ═══════════════════════════════════════════════════════════════════
# UNIFIED REGISTER (Sign-up + Onboarding في صفحة واحدة)
# ═══════════════════════════════════════════════════════════════════

@app.route("/register", methods=["GET", "POST"])
def register_wizard():
    """صفحة التسجيل الموحدة - sign-up + onboarding مدمجين"""
    if "uid" in session:
        return redirect("/dashboard")

    if request.method == "POST":
        try:
            name = request.form.get("name", "").strip()
            email = normalize_email(request.form.get("email", ""))
            password = request.form.get("password", "")
            phone = request.form.get("phone", "").strip()

            country = request.form.get("country", "").strip()
            age = request.form.get("age", "").strip()
            gender = request.form.get("gender", "").strip()
            height = request.form.get("height", "").strip()
            weight = request.form.get("weight", "").strip()

            goal = request.form.get("goal", "weight_loss").strip()
            activity = request.form.get("activity", "1.55").strip()

            liked_foods = request.form.get("liked_foods", "[]")
            disliked_foods = request.form.get("disliked_foods", "[]")
            allergies = request.form.get("allergies", "[]")
            conditions = request.form.get("conditions", "[]")

            sleep_hours = request.form.get("sleep_hours", "").strip()
            water_cups = request.form.get("water_cups", "").strip()
            stress_level = request.form.get("stress_level", "").strip()
            caffeine = request.form.get("caffeine", "").strip()
            smoking = request.form.get("smoking", "").strip()

            medications = request.form.get("medications", "").strip()
            past_surgeries = request.form.get("past_surgeries", "").strip()
            family_diseases = request.form.get("family_diseases", "[]")
            supplements = request.form.get("supplements", "[]")

            try:
                lifestyle_data = json.dumps({
                    "sleep_hours": int(sleep_hours) if sleep_hours else None,
                    "water_cups": int(water_cups) if water_cups else None,
                    "stress_level": int(stress_level) if stress_level else None,
                    "caffeine": caffeine,
                    "smoking": smoking,
                    "medications": medications,
                    "past_surgeries": past_surgeries,
                    "family_diseases": json.loads(family_diseases) if family_diseases else [],
                    "supplements": json.loads(supplements) if supplements else [],
                }, ensure_ascii=False)
            except:
                lifestyle_data = "{}"

            if not all([name, email, password, phone, country, age, gender, height, weight]):
                return render_template("register.html",
                                       lang=session.get("lang", "ar"),
                                       error="من فضلك املأ كل الحقول المطلوبة")

            if len(password) < 6:
                return render_template("register.html",
                                       lang=session.get("lang", "ar"),
                                       error="كلمة السر لازم 6 حروف على الأقل")

            if is_email_blocked(email):
                return render_template("register.html",
                                       lang=session.get("lang", "ar"),
                                       error="هذا الإيميل محظور")

            existing = db_row("SELECT id FROM users WHERE email=?", (email,))
            if existing:
                return render_template("register.html",
                                       lang=session.get("lang", "ar"),
                                       error="الإيميل ده مستخدم قبل كده - سجل دخول")

            try: age_v = int(age)
            except: age_v = None
            try: height_v = float(height)
            except: height_v = None
            try: weight_v = float(weight)
            except: weight_v = None
            try: activity_v = float(activity)
            except: activity_v = 1.55

            db_run("""INSERT INTO users 
                      (name, email, password, country, age, gender, height, weight, 
                       goal, activity, phone, role, active, email_verified,
                       liked_foods, disliked_foods, allergies, conditions, onboarded_at, lifestyle_data)
                      VALUES (?,?,?,?,?,?,?,?,?,?,?,'client',1,0,?,?,?,?,?,?)""",
                   (name, email, hp(password), country, age_v, gender,
                    height_v, weight_v, goal, activity_v, phone,
                    liked_foods, disliked_foods, allergies, conditions, datetime.now(),
                    lifestyle_data))

            new_user = get_user(email, password)
            if new_user:
                session.permanent = True
                session["uid"] = new_user["id"]
                session["lang"] = "ar"
                session["role"] = "client"

                try:
                    if weight_v:
                        db_run("INSERT INTO weight_log (user_id, weight) VALUES (?, ?)",
                               (new_user["id"], weight_v))
                except: pass

                # ── إشعار للأدمن: عميل جديد سجّل ──
                try:
                    add_notification(
                        db_run, "new_client",
                        f"عميل جديد سجّل: {name}",
                        f"الاسم: {name}\nالبلد: {country}\nالتليفون: {phone}\nالإيميل: {email}",
                        link="/admin/users",
                        related_user_id=new_user["id"]
                    )
                except Exception as _e:
                    print(f"notif new_client error: {_e}")

                # ‏زائر اختار موعد وبعدين عمل حساب: يرجع لموعده.
                nxt = session.pop("after_login", None) or "/my-plan?welcome=1"
                if email_codes.needs_verification(new_user):
                    for k in ("uid", "role"):
                        session.pop(k, None)
                    return email_codes.start_verification(new_user, nxt)
                return redirect(nxt)
            else:
                return render_template("register.html",
                                       lang=session.get("lang", "ar"),
                                       error="حصلت مشكلة - حاول تاني")

        except Exception as e:
            import traceback; traceback.print_exc()
            return render_template("register.html",
                                   lang=session.get("lang", "ar"),
                                   error=f"خطأ: {str(e)}")

    return render_template("register.html", lang=session.get("lang", "ar"))


@app.route("/onboarding", methods=["GET", "POST"])
@login_required
def onboarding():
    """صفحة الاستبيان المبدئي للعميل الجديد"""
    user = get_user_by_id(session["uid"])
    if not user:
        return redirect("/")

    if user.get("is_admin") or user.get("role") in ("admin", "nutritionist"):
        return redirect("/dashboard")

    if request.method == "POST":
        try:
            age = request.form.get("age", "").strip()
            gender = request.form.get("gender", "").strip()
            height = request.form.get("height", "").strip()
            weight = request.form.get("weight", "").strip()
            goal = request.form.get("goal", "weight_loss").strip()
            activity = request.form.get("activity", "1.55").strip()

            liked_foods = request.form.get("liked_foods", "[]")
            disliked_foods = request.form.get("disliked_foods", "[]")
            conditions = request.form.get("conditions", "[]")
            allergies = request.form.get("allergies", "[]")

            _lang = session.get("lang", "ar")
            if not (age and gender and height and weight):
                return render_template("onboarding.html",
                                       user=user, lang=_lang,
                                       error="من فضلك املأ كل الحقول المطلوبة" if _lang == "ar"
                                       else "Please fill in all required fields")

            db_run("""UPDATE users SET 
                      age=?, gender=?, height=?, weight=?, goal=?, activity=?,
                      liked_foods=?, disliked_foods=?, conditions=?, allergies=?,
                      onboarded_at=?
                      WHERE id=?""",
                   (int(age) if age else None, gender,
                    float(height) if height else None,
                    float(weight) if weight else None,
                    goal, float(activity) if activity else 1.55,
                    liked_foods, disliked_foods, conditions, allergies,
                    datetime.now(), session["uid"]))

            try:
                db_run("INSERT INTO weight_log (user_id, weight) VALUES (?, ?)",
                       (session["uid"], float(weight)))
            except: pass

            return redirect(session.pop("after_login", None)
                            or "/dashboard?welcome=1")
        except Exception as e:
            import traceback; traceback.print_exc()
            _lang = session.get("lang", "ar")
            return render_template("onboarding.html",
                                   user=user, lang=_lang,
                                   error=(f"خطأ في الحفظ: {e}" if _lang == "ar"
                                          else f"Could not save: {e}"))

    return render_template("onboarding.html",
                           user=user, lang=session.get("lang", "ar"))


# ═══════════════════════════════════════════════════════════════════
# MY PLANS HISTORY - العميل يشوف خططه السابقة
# ═══════════════════════════════════════════════════════════════════

@app.route("/my-plans-history")
@login_required
def my_plans_history():
    """قائمة كل خطط العميل السابقة"""
    user = get_user_by_id(session["uid"])
    if not user:
        return redirect("/")
    if user.get("is_admin") or user.get("role") in ("admin", "nutritionist"):
        return redirect("/admin/requests")

    plans_processed = []
    active_count = 0
    archived_count = 0
    days_following = 0

    try:
        rows = db_rows("""SELECT * FROM plan_requests 
                          WHERE client_id=? AND status='approved' 
                          ORDER BY created_at DESC""", (session["uid"],))

        latest_active_id = rows[0]["id"] if rows else None

        for r in rows:
            p = dict(r)
            try:
                rd = json.loads(p.get("request_data") or "{}")
            except: rd = {}

            p["goal_type"] = rd.get("goal_type") or "weight_loss"
            p["culture"] = rd.get("culture") or "مصري"
            p["weight"] = rd.get("weight") or "-"
            p["goal_cal"] = rd.get("goal_cal") or "-"
            p["conditions_count"] = len(rd.get("symptoms", []) or [])
            p["is_currently_active"] = (p["id"] == latest_active_id)

            v = p.get("created_at")
            if v:
                p["created_date"] = v.strftime("%Y-%m-%d") if hasattr(v, "strftime") else str(v)[:10]
            else:
                p["created_date"] = "-"

            plans_processed.append(p)

        active_count = sum(1 for p in plans_processed if p["is_currently_active"])
        archived_count = len(plans_processed) - active_count

        if rows:
            first_date = rows[-1].get("created_at")
            if first_date and hasattr(first_date, "date"):
                days_following = max(0, (datetime.now().date() - first_date.date()).days)
            elif first_date:
                try:
                    fd = datetime.fromisoformat(str(first_date)[:19])
                    days_following = max(0, (datetime.now() - fd).days)
                except: pass
    except Exception as e:
        print(f"my_plans_history error: {e}")

    return render_template("my_plans_history.html",
                           user=user, lang=session.get("lang", "ar"),
                           plans=plans_processed,
                           active_count=active_count,
                           archived_count=archived_count,
                           days_following=days_following)


@app.route("/my-plans-history/<int:plan_id>")
@login_required
def my_plans_history_view(plan_id):
    """عرض خطة قديمة كاملة"""
    user = get_user_by_id(session["uid"])
    if not user:
        return redirect("/")

    plan_req = db_row("SELECT * FROM plan_requests WHERE id=? AND client_id=?",
                      (plan_id, session["uid"]))
    if not plan_req:
        return redirect("/my-plans-history")

    try:
        request_data = json.loads(plan_req.get("request_data") or "{}")
    except: request_data = {}

    plan_data = {}
    plan_days = []
    if plan_req.get("plan_data"):
        try:
            pd = json.loads(plan_req["plan_data"])
            plan_data = pd.get("data", request_data)
            plan_days = pd.get("plan", [])
        except: pass

    if not plan_data:
        plan_data = request_data

    diet_type = plan_data.get("diet_plan_type", "standard")
    plan_info = get_diet_plan_info(diet_type)

    created_str = "-"
    v = plan_req.get("created_at")
    if v:
        created_str = v.strftime("%Y-%m-%d") if hasattr(v, "strftime") else str(v)[:10]

    return render_template("view_old_plan.html",
                           user=user, lang=session.get("lang", "ar"),
                           plan_req=plan_req, plan_data=plan_data,
                           plan_days=plan_days, plan_info=plan_info,
                           created_date=created_str,
                           request_data=request_data)


@app.route("/my-plans-history/<int:plan_id>/pdf")
@login_required
def my_plans_history_pdf(plan_id):
    """تحميل PDF لخطة قديمة"""
    plan_req = db_row("SELECT * FROM plan_requests WHERE id=? AND client_id=?",
                      (plan_id, session["uid"]))
    if not plan_req:
        return redirect("/my-plans-history")

    try:
        request_data = json.loads(plan_req.get("request_data") or "{}")
    except: request_data = {}

    plan_data = request_data
    plan_days = []
    if plan_req.get("plan_data"):
        try:
            pd = json.loads(plan_req["plan_data"])
            plan_data = pd.get("data", request_data)
            plan_days = pd.get("plan", [])
        except: pass

    user = get_user_by_id(session["uid"])
    plan_data["name"] = user.get("name", "")

    try:
        pdf_bytes = build_pdf(plan_data, plan_days if plan_days else None)
        buf = io.BytesIO(pdf_bytes); buf.seek(0)
        name = (plan_data.get("name", "plan") or "plan").replace(" ", "_")
        return send_file(buf, as_attachment=True,
                         download_name=f"NutraX_{name}_{plan_id}.pdf",
                         mimetype="application/pdf")
    except Exception as e:
        return f"خطأ في توليد PDF: {e}", 500


@app.route("/my-plans-history/<int:plan_id>/reactivate", methods=["POST"])
@subscription_required
def my_plans_history_reactivate(plan_id):
    """إعادة تفعيل خطة قديمة كخطة حالية (بإنشاء request_id جديد بنفس البيانات)"""
    plan_req = db_row("SELECT * FROM plan_requests WHERE id=? AND client_id=?",
                      (plan_id, session["uid"]))
    if not plan_req:
        return redirect("/my-plans-history")

    try:
        db_run("""INSERT INTO plan_requests 
                  (client_id, client_name, request_data, plan_data, status, notes)
                  VALUES (?, ?, ?, ?, 'approved', ?)""",
               (session["uid"],
                plan_req.get("client_name", ""),
                plan_req.get("request_data", "{}"),
                plan_req.get("plan_data", "{}"),
                "إعادة تفعيل خطة سابقة #" + str(plan_id)))
    except Exception as e:
        print(f"Reactivate error: {e}")

    return redirect("/my-plans-history")


@app.route("/my-plans-history/<int:plan_id>/edit")
@subscription_required
def my_plans_history_edit(plan_id):
    """تعديل خطة قديمة (يفتح request-plan بالبيانات القديمة)"""
    plan_req = db_row("SELECT * FROM plan_requests WHERE id=? AND client_id=?",
                      (plan_id, session["uid"]))
    if not plan_req:
        return redirect("/my-plans-history")

    try:
        session["prefill_data"] = json.loads(plan_req.get("request_data") or "{}")
    except: pass

    return redirect("/request-plan?edit=" + str(plan_id))


# ── صفحة "مالقيناش الصفحة دي" ──────────────────────────────────────────────
# ‏404.html موجودة من الأول، بس مكانش فيه errorhandler مسجّل — يعني Flask
# مكانش بيستخدمها أبداً إلا لما راوت يرندرها بإيده (صفحة الصنف بتعمل كده).
# فأي زائر بيغلط في اللينك كان بيشوف صفحة Werkzeug الإنجليزي الفاضية.
@app.errorhandler(404)
def page_not_found(_e):
    return render_template("404.html", lang=session.get("lang", "ar")), 404


# ── صفحة "في حاجة وقعت" ────────────────────────────────────────────────────
#
# ‏مكانش فيه errorhandler لـ500، فأي غلطة كانت بتطلّع صفحة Werkzeug: سطر
# "Internal Server Error" على ورقة بيضاء. الصفحة دي مابتقولش للزائر يعمل
# إيه، ومابتقولش لينا وقع فين -- الاتنين محتاجين حل.
#
# التفاصيل بتروح للّوج بس، مش للصفحة: الصفحة عامة وبيشوفها أي حد. اللي
# بيظهر رقم مرجعي قصير، والدكتور يقوله لينا فنلاقي السطر في اللوج.
@app.errorhandler(500)
@app.errorhandler(Exception)
def something_broke(e):
    import traceback
    import uuid
    from werkzeug.exceptions import HTTPException

    # ‏الأخطاء اللي ليها كود (404، 403، 413...) تكمّل طريقها الطبيعي
    if isinstance(e, HTTPException):
        return e

    ref = uuid.uuid4().hex[:8]
    detail = traceback.format_exc()
    print(f"[NUTRAX-500 {ref}] {request.method} {request.path}\n{detail}",
          flush=True)
    import monitoring
    monitoring.report(e, ref)

    # ‏غلطة قاعدة البيانات هي الحالة اللي ليها إجراء مختلف تماماً، فبتتفصل
    db_hint = any(word in detail.lower() for word in
                  ("psycopg2", "operationalerror", "could not connect",
                   "sqlite3", "database"))
    try:
        return render_template("500.html", lang=session.get("lang", "ar"),
                               ref=ref, db_hint=db_hint), 500
    except Exception:
        # ‏لو القالب نفسه هو اللي واقع، الرد لازم يفضل مفهوم
        return (f"<h1>في حاجة وقعت</h1><p>الرقم المرجعي: {ref}</p>", 500)


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")








