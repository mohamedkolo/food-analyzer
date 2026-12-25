# -*- coding: utf-8 -*-
"""The client's day-to-day: water, meal notes, recommendations, ratings.

These are the pieces of the client app that sit around the meal plan --
what the client records between sessions, and what the nutritionist leaves
for them to read. The bottom bar and the (+) sheet in base.html are the way
in; this file is what they post to.

Each thing a client writes here is theirs alone: every query carries
`user_id = session uid`, taken from the session and never from the form.
The nutritionist reads it from the client's profile, and writes the
recommendations and the water goal there.
"""

import json
from datetime import datetime, timedelta

from flask import (Blueprint, jsonify, redirect, render_template, request,
                   session)

import booking as B
from meal_database import account_conditions
from core import (
    cur_lang, db_row, db_rows, db_run, get_user_by_id, login_required,
    staff_required,
)

bp = Blueprint("clientapp", __name__)

WATER_MIN_ML, WATER_MAX_ML = 50, 2000
WATER_GOAL_MIN, WATER_GOAL_MAX, WATER_GOAL_DEFAULT = 500, 6000, 2000
REC_KINDS = ("goal", "avoid", "note")
_MEAL_KEY_MAX = 30


def _today_bounds(user):
    """Today, on the client's own clock, as a UTC range.

    A glass of water at 00:30 in Cairo belongs to the new day in Cairo. On
    the server's clock (UTC) it would still be yesterday.
    """
    zone = B.tz((user or {}).get("timezone"))
    return B.local_day_bounds(B.to_local(B.utcnow(), zone).date(), zone)


def _meal_day(user):
    """The date meal_checks files today's meals under, on the client's clock.

    The same call /track/meal makes: a note has to land on the same day as
    the tick it belongs to, or the two disagree around midnight.
    """
    from core import client_now
    return client_now(user).strftime("%Y-%m-%d")


def _goal(user):
    try:
        goal = int((user or {}).get("water_goal_ml") or WATER_GOAL_DEFAULT)
    except (TypeError, ValueError):
        goal = WATER_GOAL_DEFAULT
    return goal if WATER_GOAL_MIN <= goal <= WATER_GOAL_MAX else WATER_GOAL_DEFAULT


# ── المياه ──────────────────────────────────────────────────────────

def water_state(user):
    start, end = _today_bounds(user)
    row = db_row("SELECT COALESCE(SUM(amount_ml), 0) AS total FROM water_log "
                 "WHERE user_id=? AND logged_at >= ? AND logged_at < ?",
                 (user["id"], B.to_db(start), B.to_db(end)))
    total = int((row or {}).get("total") or 0)
    goal = _goal(user)
    return {"total": total, "goal": goal,
            "pct": min(100, round(total * 100 / goal))}


@bp.app_template_global("water_today")
def water_today(user):
    try:
        return water_state(user) if user else None
    except Exception as exc:                      # noqa: BLE001
        print("[client] water_today failed: %s" % exc)
        return None


def _wants_json():
    return request.headers.get("X-Requested-With") == "fetch"


@bp.route("/water", methods=["POST"])
@login_required
def water_add():
    user = get_user_by_id(session["uid"])
    try:
        amount = int(request.form.get("amount_ml", ""))
    except ValueError:
        amount = 0
    ok = WATER_MIN_ML <= amount <= WATER_MAX_ML
    if ok:
        db_run("INSERT INTO water_log (user_id, amount_ml, logged_at) "
               "VALUES (?,?,?)", (user["id"], amount, B.to_db(B.utcnow())))
    if _wants_json():
        return jsonify(dict(water_state(user), ok=ok)), (200 if ok else 400)
    return redirect("/my-plan#water")


@bp.route("/water/undo", methods=["POST"])
@login_required
def water_undo():
    """Take back the last glass logged today -- a mis-tap, not an edit tool."""
    user = get_user_by_id(session["uid"])
    start, end = _today_bounds(user)
    last = db_row("SELECT id FROM water_log WHERE user_id=? AND logged_at >= ? "
                  "AND logged_at < ? ORDER BY id DESC LIMIT 1",
                  (user["id"], B.to_db(start), B.to_db(end)))
    if last:
        db_run("DELETE FROM water_log WHERE id=? AND user_id=?",
               (last["id"], user["id"]))
    if _wants_json():
        return jsonify(dict(water_state(user), ok=bool(last)))
    return redirect("/my-plan#water")


# ── ملاحظات الوجبات: تخطّي وتعليق ───────────────────────────────────

@bp.app_template_global("meal_notes_today")
def meal_notes_today(user):
    """{meal_key: {skipped, comment}} for the client's today."""
    try:
        if not user:
            return {}
        rows = db_rows("SELECT meal_key, skipped, comment FROM meal_notes "
                       "WHERE user_id=? AND check_date=?",
                       (user["id"], _meal_day(user)))
        return {r["meal_key"]: r for r in rows}
    except Exception as exc:                      # noqa: BLE001
        print("[client] meal_notes_today failed: %s" % exc)
        return {}


def today_progress(user):
    """‏دواير الماكروز ونصايح النهارده (day_progress)، أو None من غير خطة."""
    import day_progress
    from core import client_now, cur_lang, get_meal_tracking
    if not user:
        return None
    tracking = get_meal_tracking(user["id"])
    if not tracking.get("has_plan") or not tracking.get("day"):
        return None
    checked = {m["key"] for m in tracking["today_meals"] if m["checked"]}
    skipped = {k for k, r in meal_notes_today(user).items() if r.get("skipped")}
    import food_log
    today = _meal_day(user)
    extra = food_log.by_day(db_rows, user["id"], today).get(str(today)[:10])
    return day_progress.build(tracking["day"], tracking["meal_keys"], checked, skipped,
                              tracking["labels"], is_ar=cur_lang() == "ar",
                              hour=client_now(user).hour, extra=extra)


_TRACK_KEYS = ["breakfast", "snack1", "meal1", "pre_workout", "lunch", "post_workout",
               "iftar", "snack", "snack2", "suhoor", "meal2", "dinner"]


def week_progress(user):
    """‏"أسبوعك": آخر ١٤ يوم بنفس حساب الدواير، في ٣ استعلامات."""
    import day_progress
    from core import client_now
    if not user:
        return None
    try:
        row = db_row("SELECT plan_data, updated_at FROM plan_requests WHERE client_id=? AND status='approved'"
                     " ORDER BY updated_at DESC LIMIT 1", (user["id"],))
        if not row or not row.get("plan_data"):
            return None
        plan = (json.loads(row["plan_data"]) or {}).get("plan") or []
        if not plan:
            return None
        today = client_now(user).date()
        since = today - timedelta(days=13)
        checks, skips = {}, {}
        for r in db_rows("SELECT check_date, meal_key FROM meal_checks WHERE user_id=? AND check_date>=?",
                         (user["id"], since)) or []:
            checks.setdefault(str(r["check_date"])[:10], set()).add(r["meal_key"])
        for r in db_rows("SELECT check_date, meal_key FROM meal_notes WHERE user_id=? AND check_date>=? AND skipped=1",
                         (user["id"], since)) or []:
            skips.setdefault(str(r["check_date"])[:10], set()).add(r["meal_key"])
        start = row.get("updated_at")
        start = start.date() if hasattr(start, "date") else datetime.fromisoformat(str(start)[:10]).date() if start else None
        import food_log
        extras = food_log.by_day(db_rows, user["id"], since)
        return day_progress.week(plan, _TRACK_KEYS, {}, checks, skips, today, start=start, extras=extras)
    except Exception as exc:                      # noqa: BLE001
        print("[client] week_progress failed: %s" % exc)
        return None


@bp.route("/api/food/search")
@login_required
def food_search():
    import food_log
    return jsonify(food_log.search(request.args.get("q", "")))


@bp.route("/food-log/add", methods=["POST"])
@login_required
def food_log_add():
    """‏الأرقام من الجدول × الجرامات. أي رقم جاي من المتصفح بيتجاهل."""
    import food_log
    user = get_user_by_id(session["uid"])
    row = food_log.entry(request.form.get("slug"), request.form.get("grams"))
    if not user or not row:
        return jsonify({"ok": False}), 400
    db_run("INSERT INTO food_log (user_id, log_date, slug, food_name, grams, cal, p, c, f)"
           " VALUES (?,?,?,?,?,?,?,?,?)",
           (user["id"], _meal_day(user), row["slug"], row["food_name"], row["grams"],
            row["cal"], row["p"], row["c"], row["f"]))
    return jsonify({"ok": True, "entry": row})


@bp.route("/food-log/<int:fid>/delete", methods=["POST"])
@login_required
def food_log_delete(fid):
    row = db_row("SELECT id FROM food_log WHERE id=? AND user_id=?", (fid, session["uid"]))
    if not row:
        return jsonify({"ok": False}), 404
    db_run("DELETE FROM food_log WHERE id=?", (fid,))
    return jsonify({"ok": True})


@bp.app_template_global()
def food_log_days(user_id, days=7):
    """‏أكل برّه الخطة آخر كام يوم، للعميل في خطتي وللدكتور في ملفه."""
    import food_log
    since = (datetime.now() - timedelta(days=days - 1)).date()
    return food_log.by_day(db_rows, user_id, since)


@bp.route("/my-plan/progress")
@login_required
def my_plan_progress():
    """‏نفس الدواير بعد كل علامة، من غير إعادة تحميل الصفحة."""
    from core import get_user_by_id
    return jsonify(today_progress(get_user_by_id(session["uid"])) or {})


@bp.route("/track/meal-note", methods=["POST"])
@login_required
def track_meal_note():
    """Mark today's meal as skipped, and/or leave a line about it."""
    user = get_user_by_id(session["uid"])
    key = (request.form.get("meal_key") or "").strip()[:_MEAL_KEY_MAX]
    if not key:
        return jsonify({"ok": False}), 400
    skipped = 1 if request.form.get("skipped") == "1" else 0
    comment = " ".join((request.form.get("comment") or "").split())[:300]
    day = _meal_day(user)
    db_run("DELETE FROM meal_notes WHERE user_id=? AND check_date=? "
           "AND meal_key=?", (user["id"], day, key))
    if skipped or comment:
        db_run("INSERT INTO meal_notes (user_id, check_date, meal_key, "
               "skipped, comment) VALUES (?,?,?,?,?)",
               (user["id"], day, key, skipped, comment or None))
    if skipped:
        # ‏وجبة متخطّية مش وجبة اتاكلت: العلامتين مايتجمعوش.
        db_run("DELETE FROM meal_checks WHERE user_id=? AND check_date=? "
               "AND meal_key=?", (user["id"], day, key))
    return jsonify({"ok": True, "skipped": skipped, "comment": comment})


# ── التوصيات ────────────────────────────────────────────────────────

def recs_for(client_id):
    out = {k: [] for k in REC_KINDS}
    for r in db_rows("SELECT * FROM recommendations WHERE client_id=? "
                     "ORDER BY id", (client_id,)):
        if r["kind"] in out:
            out[r["kind"]].append(r)
    return out


@bp.app_template_global("client_recs")
def client_recs(client_id):
    try:
        return recs_for(client_id)
    except Exception as exc:                      # noqa: BLE001
        print("[client] client_recs failed: %s" % exc)
        return {k: [] for k in REC_KINDS}


@bp.route("/recommendations")
@login_required
def recommendations():
    user = get_user_by_id(session["uid"])
    return render_template("recommendations.html", user=user, lang=cur_lang(),
                           recs=recs_for(user["id"]), water_goal=_goal(user))


@bp.route("/admin/users/<int:uid>/recommendations", methods=["POST"])
@staff_required
def admin_recommendations(uid):
    action = request.form.get("action", "")
    client = db_row("SELECT id FROM users WHERE id=? AND role='client'", (uid,))
    if client and action == "add":
        kind = request.form.get("kind", "")
        body = " ".join((request.form.get("body") or "").split())[:300]
        if kind in REC_KINDS and body:
            db_run("INSERT INTO recommendations (client_id, kind, body) "
                   "VALUES (?,?,?)", (uid, kind, body))
    elif client and action == "delete":
        # ‏client_id في الشرط: رقم توصية بتاعة عميل تاني مايتمسحش من هنا.
        db_run("DELETE FROM recommendations WHERE id=? AND client_id=?",
               (request.form.get("id", type=int), uid))
    elif client and action == "swaps":
        db_run("UPDATE users SET allow_swaps=? WHERE id=?",
               (1 if request.form.get("allow") == "1" else 0, uid))
    elif client and action == "water_goal":
        goal = request.form.get("water_goal_ml", type=int)
        if goal and WATER_GOAL_MIN <= goal <= WATER_GOAL_MAX:
            db_run("UPDATE users SET water_goal_ml=? WHERE id=?", (goal, uid))
    return redirect("/admin/users/%d#recs" % uid)


@bp.app_template_global("client_day")
def client_day(client_id):
    """What the nutritionist sees of a client's today, on their profile."""
    try:
        client = get_user_by_id(client_id)
        if not client:
            return None
        return {"water": water_state(client),
                "notes": list(meal_notes_today(client).values())}
    except Exception as exc:                      # noqa: BLE001
        print("[client] client_day failed: %s" % exc)
        return None


# ── تقييم الاستشارة ─────────────────────────────────────────────────

RATE_WINDOW_DAYS = 14


def rateable(appt, user, now=None):
    """Only the client, only a session that took place, only once."""
    now = now or B.utcnow()
    if (not appt or not user or appt["client_id"] != user["id"]
            or appt["status"] != "completed"):
        return False
    if B.from_db(appt["end_at"]) < now - timedelta(days=RATE_WINDOW_DAYS):
        return False
    return not db_row("SELECT id FROM appointment_ratings "
                      "WHERE appointment_id=?", (appt["id"],))


@bp.app_template_global("pending_rating")
def pending_rating(user):
    """The most recent finished session the client has not rated yet."""
    try:
        if not user or user.get("is_admin") \
                or user.get("role") in ("admin", "nutritionist"):
            return None
        cutoff = B.utcnow() - timedelta(days=RATE_WINDOW_DAYS)
        return db_row(
            "SELECT a.id, s.name AS service_name FROM appointments a "
            "LEFT JOIN services s ON s.id = a.service_id "
            "WHERE a.client_id=? AND a.status='completed' AND a.end_at >= ? "
            "AND NOT EXISTS (SELECT 1 FROM appointment_ratings r "
            "WHERE r.appointment_id = a.id) ORDER BY a.end_at DESC LIMIT 1",
            (user["id"], B.to_db(cutoff)))
    except Exception as exc:                      # noqa: BLE001
        print("[client] pending_rating failed: %s" % exc)
        return None


@bp.route("/book/<int:appt_id>/rate", methods=["POST"])
@login_required
def book_rate(appt_id):
    user = get_user_by_id(session["uid"])
    appt = db_row("SELECT * FROM appointments WHERE id=?", (appt_id,))
    if not appt or appt["client_id"] != user["id"]:
        return render_template("404.html", user=user, lang=cur_lang()), 404
    score = request.form.get("score", type=int)
    if not rateable(appt, user) or not score or not 1 <= score <= 10:
        return redirect("/book/%d" % appt_id)
    try:
        db_run("INSERT INTO appointment_ratings (appointment_id, score, "
               "comment, anonymous) VALUES (?,?,?,?)",
               (appt_id, score,
                " ".join((request.form.get("comment") or "").split())[:500]
                or None, 1 if request.form.get("anonymous") else 0))
    except Exception:                             # noqa: BLE001
        pass                # ‏UNIQUE: ضغطتين على "إرسال" = تقييم واحد
    return redirect("/book/%d?msg=rated" % appt_id)


def ratings_overview(limit=30):
    """For the calendar page: the scores, with the name hidden when asked.

    An anonymous rating must not be traceable from the page that shows it,
    so it carries no name, no appointment link and no exact time.
    """
    rows = db_rows(
        "SELECT r.score, r.comment, r.anonymous, r.created_at, "
        "u.name AS client_name, s.name AS service_name "
        "FROM appointment_ratings r "
        "JOIN appointments a ON a.id = r.appointment_id "
        "LEFT JOIN users u ON u.id = a.client_id "
        "LEFT JOIN services s ON s.id = a.service_id "
        "ORDER BY r.id DESC LIMIT ?", (limit,))
    out = []
    for r in rows:
        out.append({"score": r["score"], "comment": r["comment"],
                    "service_name": r["service_name"],
                    "client_name": None if r["anonymous"] else r["client_name"]})
    avg = round(sum(r["score"] for r in out) / len(out), 1) if out else None
    return {"rows": out, "average": avg}


# ── بدائل الأصناف ───────────────────────────────────────────────────

def _json_list(value):
    if isinstance(value, list):
        return value
    try:
        got = json.loads(value or "[]")
        return got if isinstance(got, list) else []
    except (TypeError, ValueError):
        return []


def swap_profile(user):
    """Everything known about what this client must not eat.

    Two places hold it and they are filled in at different times: the data
    the current plan was built from, and the client's own account (the
    onboarding answers). A condition recorded in either one counts -- the
    union, never one or the other. Missing a condition here is the one
    mistake this feature cannot afford.
    """
    import equivalents
    data = {}
    latest = db_row("SELECT plan_data FROM plan_requests WHERE client_id=? AND "
                    "status='approved' ORDER BY updated_at DESC LIMIT 1",
                    (user["id"],))
    if latest and latest.get("plan_data"):
        try:
            data = dict((json.loads(latest["plan_data"]) or {}).get("data") or {})
        except (TypeError, ValueError):
            data = {}
    merged = dict(data)
    merged["symptoms"] = list(dict.fromkeys(
        list(data.get("symptoms") or [])
        + account_conditions(_json_list(user.get("conditions")))))
    merged["allergies"] = list(dict.fromkeys(
        (data.get("allergies") if isinstance(data.get("allergies"), list) else [])
        + _json_list(user.get("allergies"))))
    merged["disliked_foods"] = ",".join(
        x for x in (data.get("disliked_foods") or "",
                    ",".join(_json_list(user.get("disliked_foods")))
                    if str(user.get("disliked_foods") or "").startswith("[")
                    else (user.get("disliked_foods") or "")) if x)
    return equivalents.profile_from(merged)


@bp.route("/api/alternatives")
@login_required
def api_alternatives():
    """Swaps for one item on the client's plan, checked against the client.

    The item comes from the page, so it could be anything -- that is fine.
    What comes back is built only from the food table and filtered by the
    asker's own conditions; there is nothing here to read about anyone else.
    """
    import equivalents
    user = get_user_by_id(session["uid"])
    if user.get("is_admin") or user.get("role") in ("admin", "nutritionist"):
        return jsonify({"ok": False, "reason": "staff"}), 403
    if not int(user.get("allow_swaps") if user.get("allow_swaps") is not None else 1):
        return jsonify({"ok": False, "reason": "off"})
    item = (request.args.get("item") or "").strip()[:120]
    if not item:
        return jsonify({"ok": False, "reason": "empty"}), 400
    try:
        found = equivalents.alternatives(item, swap_profile(user),
                                         ar=cur_lang() == "ar")
    except Exception as exc:                      # noqa: BLE001
        # ‏أي غلطة هنا = مفيش بدائل. مش "بدائل من غير فحص".
        print("[client] alternatives failed: %s" % exc)
        return jsonify({"ok": False, "reason": "error"}), 500
    if found is None:
        return jsonify({"ok": True, "readable": False, "options": []})
    return jsonify({"ok": True, "readable": True,
                    "original": found["original"], "options": found["options"]})


@bp.route("/plan")
@login_required
def current_plan():
    """The bottom bar's "Plan" tab: straight to the plan in force."""
    latest = db_row("SELECT id FROM plan_requests WHERE client_id=? AND "
                    "status='approved' ORDER BY updated_at DESC LIMIT 1",
                    (session["uid"],))
    return redirect("/my-plans-history/%d" % latest["id"] if latest
                    else "/my-plan")
