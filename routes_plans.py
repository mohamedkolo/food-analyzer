# -*- coding: utf-8 -*-
"""Building and editing a plan: the staff side.

Generating a week, previewing it, swapping a meal, picking one from a list,
editing the text by hand, and saving or downloading the result.

Everything here is staff-only. The logic these routes call lives in
plan_engine; this module is the request handling around it.

The meals sent back to the browser carry both forms: `meal` is the stored
Arabic, which is what gets saved and what the safety filtering matches
against, and `display` is what the reader sees. Never save `display`.
"""

import io
import json
import random
import re
from datetime import datetime

from flask import (Blueprint, jsonify, redirect, render_template, request,
                   send_file, session)

import meal_extra
import draft_store
from core import (
    all_visits,
    visits_by_phone,
    search_clients,
    DIET_PLAN_TYPES, ENGLISH_CONDITIONS, bump_plan_link, create_plan_link, cur_lang, db_row,
    db_rows, db_run, filter_by_conditions, get_meal_pool, get_plan_link,
    get_user_by_id, last_visit, last_visit_id, log_error, record_visit,
    recent_clients, site_origin, staff_required, translate_meal, update_visit,
    visits_for,
)
import followup
import plan_tools
import portion_scale
from core import meal_items as _items_for_page
from plan_engine import (
    build_pdf, filter_carbs, filter_meals_by_exclusions,
    generate_weekly_plan, keto_meals, low_carb_meals, parse_user_exclusions,
)
from zigzag import ZIGZAG_MODES, zigzag_from_data

bp = Blueprint("plans", __name__)

_L_VISIT_AR = "متابعة"

@bp.route("/saved")
@staff_required
def saved():
    u = get_user_by_id(session["uid"])
    plans = db_rows("SELECT * FROM saved_plans WHERE user_id=? ORDER BY created_at DESC", (session["uid"],))
    templates = db_rows("SELECT id, name, diet_type, goal_cal, created_at FROM plan_templates "
                        "WHERE user_id=? ORDER BY id DESC", (session["uid"],))
    return render_template("saved.html", user=u, lang=session.get("lang","ar"), plans=plans,
                           templates=templates)

@bp.route("/save_plan", methods=["POST"])
@staff_required
def save_plan():
    n = request.form.get("plan_name", "خطتي")
    pt = request.form.get("plan_type", "personal")
    db_run("INSERT INTO saved_plans (user_id,name,plan_data,plan_type) VALUES (?,?,?,?)",
           (session["uid"], n, json.dumps(dict(request.form)), pt))
    return redirect("/saved")

@bp.route("/delete_plan/<int:pid>", methods=["POST"])
@staff_required
def delete_plan(pid):
    db_run("DELETE FROM saved_plans WHERE id=? AND user_id=?", (pid, session["uid"]))
    return redirect("/saved")

@bp.route("/saved/<int:pid>/open")
@staff_required
def open_saved_plan(pid):
    """فتح خطة محفوظة في صفحة المعاينة"""
    row = db_row("SELECT * FROM saved_plans WHERE id=? AND user_id=?", (pid, session["uid"]))
    if not row:
        return redirect("/saved")
    try:
        pd = json.loads(row.get("plan_data") or "{}")
        data = pd.get("data")
        plan = pd.get("plan")
        if data and plan:
            draft_store.set_draft(data=data, plan=plan)
            session.pop("current_request_id", None)
            return redirect("/preview")
    except Exception as _e:
        print(f"open saved plan error: {_e}")
    return redirect("/saved")

@bp.route("/saved/<int:pid>/pdf")
@staff_required
def saved_plan_pdf(pid):
    """تحميل PDF لخطة محفوظة"""
    row = db_row("SELECT * FROM saved_plans WHERE id=? AND user_id=?", (pid, session["uid"]))
    if not row:
        return redirect("/saved")
    try:
        pd = json.loads(row.get("plan_data") or "{}")
        data = pd.get("data")
        plan = pd.get("plan")
        if not data:
            return redirect("/saved")
        pdf_bytes = build_pdf(data, plan)
        buf = io.BytesIO(pdf_bytes); buf.seek(0)
        name = (data.get("name", "plan") or "plan").replace(" ", "_")
        return send_file(buf, as_attachment=True, download_name=f"NutraX_{name}.pdf", mimetype="application/pdf")
    except Exception as e:
        return f"خطأ في توليد PDF: {e}", 500

@bp.route("/generate", methods=["GET","POST"])
@staff_required
def generate():
    u = get_user_by_id(session["uid"])
    if request.method == "POST":
        data = {
            "name": request.form.get("name",""), "age": request.form.get("age",""),
            "gender": request.form.get("gender",""), "height": request.form.get("height",""),
            "weight": request.form.get("weight",""), "fat_pct": request.form.get("fat_pct",""),
            "bmi": request.form.get("bmi",""), "tdee": request.form.get("tdee",""),
            "goal_cal": request.form.get("goal_cal","1400"),
            "activity_level": _activity_level(request.form.get("activity_mult")),
            "protein_per_kg": request.form.get("protein_per_kg","1.6"),
            "fat_pct_cal": request.form.get("fat_pct_cal","30"),
            "goal_type": request.form.get("goal_type","weight_loss"),
            "culture": request.form.get("culture","مصري"),
            "diet_plan_type": request.form.get("diet_plan_type","standard"),
            # ‏الرياضي: فاضية لأغلب العملاء، ولو اتملت الأهداف بتتحسب
            # من بيانات منشورة بدل الرقم العام (sports_nutrition.py).
            # ‏التعليمات تحت الجدول: اختيارية، والورقة الافتراضية من غيرها
            "print_rules": request.form.get("print_rules",""),
            # ‏عنوان فوق الجدول (Low Carb / Moderate Carb / Low Fat) -- كتابة بس
            "sheet_title": request.form.get("sheet_title",""),
            "sport": request.form.get("sport",""),
            "training_load": request.form.get("training_load","moderate"),
            "training_days": request.form.get("training_days",""),
            "training_hours": request.form.get("training_hours",""),
            "symptoms": request.form.getlist("symptoms"),
            "allergies": request.form.getlist("allergies"),
            "liked_foods": request.form.get("liked_foods",""),
            "disliked_foods": request.form.get("disliked_foods",""),
            "notes": request.form.get("notes",""),
            "insulin_tdd": request.form.get("insulin_tdd",""),
            # ‏بروتوكول التكميم مالوش معنى من غير الرقم ده
            "sleeve_weeks": request.form.get("sleeve_weeks",""),
            "zigzag_mode": request.form.get("zigzag_mode","off"),
            "phone": request.form.get("phone",""),
            "visit_notes": request.form.get("visit_notes",""),
            "activity": request.form.get("activity_mult","1.55"),
        }

        # ── المتابعة ── لو الشخص ده جه قبل كده، الزيارة دي مبنية على اللي فات
        data["client_key"] = followup.client_key(data["name"], data["phone"])
        # ‏كل زيارات العميل مش آخر واحدة بس: الجدول الجديد بيتبني على التاريخ
        # كله (كل فترة، وتكرار الثبات)، ومابيكررش أكل آخر ٣ خطط.
        history_rows = visits_for(session["uid"], data["client_key"], limit=6)
        prev = dict(history_rows[0]) if history_rows else None
        progress = followup.assess(prev, data, cur_lang()) if prev else None
        if progress:
            progress["history"] = followup.analyse_history(
                history_rows, data, cur_lang(),
                total_visits=int(prev.get("visit_no") or len(history_rows)))
            data["followup"] = progress
            data["visit_no"] = int(prev.get("visit_no") or 1) + 1
            data["avoid_meals"] = followup.meals_across_plans(history_rows, 3)
            data["avoid_plans"] = min(3, len(history_rows))

        plan = generate_weekly_plan(data)
        draft_store.set_draft(data=data, plan=plan)
        # مفيش حفظ هنا. الدكتور بيولّد ويرجع يظبط ويولّد تاني، والحفظ التلقائي
        # كان بيعمل خطة محفوظة وزيارة متابعة في كل مرة -- تلات تظبيطات كانوا
        # بيبانوا تلات زيارات في نفس اليوم ويبوّظوا حساب التقدّم.
        # الحفظ بيحصل لما يطلبه: زرار حفظ، أو لينك، أو تحميل PDF.
        return redirect("/preview")

    # ‏الفورم بيفتح **فاضي**، إلا لو راجع من المعاينة يعدّل (?edit=1).
    #
    # كان بيتملى من session["pdf_data"] دايماً -- وهي بيانات آخر خطة اتولّدت
    # وبتفضل في الجلسة. النتيجة إن فتح "توليد جدول" من القايمة كان بيجيب
    # بيانات آخر عميل: اسمه ووزنه وحالاته المرضية. ولو الدكتور غيّر الاسم بس،
    # الحالات بتفضل من القديم في خطوة ماشافهاش -- فالخطة تطلع على شخص وبحالات
    # شخص تاني. ده أخطر شكل للباگ: مفيش رسالة غلط، الخطة تطلع وتتبعت.
    editing = request.args.get("edit") in ("1", "true", "yes")
    # ‏قراءة الصور مفعّلة ولا لأ: الصفحة عارفة قبل ما الدكتور يصوّر. غير كده
    # كان لازم يصوّر ويرفع عشان يشوف رسالة "مش مفعّلة" -- صورة ورفع ودقيقة
    # مقابل معلومة السيرفر عارفها قبل ما الصفحة تتحمّل.
    #
    # ‏القراءة بقت في المتصفح نفسه، فالشرط الوحيد هو إن ملفات المحرّك
    # موجودة في النشر. مافيش مفتاح ولا تركيب ولا إعداد على الاستضافة --
    # الميزة فضلت مقفولة مرتين بسببهم.
    can_read_reports = report_engine_ready()
    return render_template("generate.html", user=u, lang=session.get("lang","ar"),
                           diet_plans=DIET_PLAN_TYPES, zigzag_modes=ZIGZAG_MODES,
                           zigzag_json=json.dumps(ZIGZAG_MODES, ensure_ascii=False),
                           can_read_reports=can_read_reports,
                           prev=(draft_store.draft_data() or {}) if editing else {})

# ‏خانة النشاط بقت واحدة: بتبعت معامل الـTDEE، ومستوى البروتين بيتستنتج
# منه هنا -- في السيرفر مش في الجافاسكريبت. لو كان الاستنتاج في الـJS بس،
# متصفح الـJS فيه مقفول (أو غلطة في السكريبت) كان بيبعت البروتين الافتراضي
# وخلاص، والدكتور مش هيعرف. ونفس الخريطة في القالب لعرض الرقم فوراً.
ACT_TO_LEVEL = {
    "1.2": "sedentary",
    "1.375": "light",
    "1.55": "regular",
    "1.725": "athlete",
    "1.9": "athlete",
}


def _activity_level(mult):
    """‏مستوى البروتين من معامل النشاط. الافتراضي regular لو الرقم غريب."""
    return ACT_TO_LEVEL.get(str(mult or "").strip(), "regular")


def commit_plan(data=None, plan=None):
    """يحفظ الجدول ويسجّل الزيارة — مرة واحدة لكل جدول، مش كل ضغطة.

    بيتنادى من زرار الحفظ، ومن عمل اللينك، ومن تحميل الـPDF: التلاتة دول
    معناهم "خلصت". لو اتنادى تاني على نفس العميل، بيحدّث نفس السطر بدل ما
    يعمل خطة وزيارة جديدة.

    بيرجّع رقم الخطة المحفوظة، أو None."""
    data = data or draft_store.draft_data()
    plan = plan or draft_store.draft_plan()
    if not data or not plan:
        return None

    key = data.get("client_key") or followup.client_key(data.get("name"), data.get("phone"))
    same_client = session.get("committed_key") == key and key
    saved_id = session.get("committed_plan_id") if same_client else None
    visit_id = session.get("committed_visit_id") if same_client else None

    label = (f" - {_L_VISIT_AR if cur_lang() == 'ar' else 'visit'} "
             f"{data['visit_no']}") if data.get("visit_no") else ""
    nm = ((data.get("name") or "خطة") + label + " - "
          + datetime.now().strftime("%Y-%m-%d %H:%M"))
    payload = json.dumps({"plan": plan, "data": data}, ensure_ascii=False)

    try:
        if saved_id:
            db_run("UPDATE saved_plans SET name=?, plan_data=?, plan_type=? WHERE id=? AND user_id=?",
                   (nm, payload, data.get("diet_plan_type", "standard"), saved_id, session["uid"]))
        else:
            db_run("INSERT INTO saved_plans (user_id,name,plan_data,plan_type) VALUES (?,?,?,?)",
                   (session["uid"], nm, payload, data.get("diet_plan_type", "standard")))
            row = db_row("SELECT id FROM saved_plans WHERE user_id=? ORDER BY id DESC LIMIT 1",
                         (session["uid"],))
            saved_id = row["id"] if row else None
    except Exception as e:
        log_error("commit_plan save", e)

    if visit_id:
        update_visit(visit_id, data, plan, saved_id)
    else:
        record_visit(session["uid"], data, plan, saved_id)
        visit_id = last_visit_id(session["uid"], key)

    session["committed_key"] = key
    session["committed_plan_id"] = saved_id
    session["committed_visit_id"] = visit_id
    return saved_id


@bp.route("/api/save-plan", methods=["POST"])
@staff_required
def save_current_plan():
    saved_id = commit_plan()
    if not saved_id:
        return jsonify({"ok": False}), 400
    return jsonify({"ok": True, "id": saved_id})


@bp.route("/api/plan-link", methods=["POST"])
@staff_required
def make_plan_link():
    """يعمل رابط للخطة اللي في المعاينة دلوقتي."""
    data = draft_store.draft_data()
    plan = draft_store.draft_plan()
    if not data or not plan:
        return jsonify({"ok": False}), 400
    commit_plan(data, plan)          # عمل لينك معناه إن الجدول خلص
    token = create_plan_link(session["uid"], data, plan)
    if not token:
        return jsonify({"ok": False}), 500
    return jsonify({"ok": True, "url": f"{site_origin()}/p/{token}",
                    "name": (data.get("name") or "").strip()})


@bp.route("/p/<token>")
def public_plan(token):
    """الجدول للعميل: من غير حساب، من غير تسجيل دخول، من غير تطبيق.

    ده أضمن طريق لتوصيل الجدول: مشاركة رابط شغالة على كل متصفح، على عكس
    مشاركة الملفات اللي بتختفي على أجهزة كتير."""
    row = get_plan_link(token)
    if not row:
        return render_template("plan_link_gone.html",
                               lang=session.get("lang", "ar")), 404
    bump_plan_link(token)
    try:
        plan = json.loads(row.get("plan_json") or "[]")
        data = json.loads(row.get("data_json") or "{}")
    except (ValueError, TypeError):
        return render_template("plan_link_gone.html",
                               lang=session.get("lang", "ar")), 404
    return render_template("public_plan.html", lang=session.get("lang", "ar"),
                           plan=plan, data=data, token=token,
                           client_name=row.get("client_name"))


# ── لينك عيّنة ── ورقة شغالة من غير قاعدة بيانات
#
# ‏الدكتور طلب إن كل شغل يخلص يبقى معاه لينك يفتحه ويشوف الناتج. لينك
# /p/<token> العادي مابينفعش للغرض ده: التوكن صف في قاعدة البيانات،
# والقاعدة اللي الشغل بيتعمل عليها مش قاعدة الموقع -- فأي توكن بيتعمل
# بره السيرفر بيطلع 404 عند الدكتور.
#
# ‏فده لينك عيّنة بيتبني من التوكن نفسه: مافيش صف ولا كتابة في القاعدة،
# واللينك شغال على طول على أي نسخة منشورة.
#
# ‏وبيانات العيّنة **مخترعة بالكامل**. الورقة دي رابط عام من غير تسجيل
# دخول، فلو بنت نفسها من عميل حقيقي يبقى ده تسريب ملف مريض لأي حد عنده
# اللينك. الاسم نفسه بيقول إنها عيّنة عشان ما تتخلطش بورقة حقيقية.
_DEMO_PROFILES = [
    # (العمر، النوع، الطول، الوزن، النشاط، الهدف، المطبخ، الحالات)
    (34, "انثى", 162, 88, 1.375, "weight_loss", "مصري", ["سكري النوع الثاني"]),
    (41, "ذكر", 176, 104, 1.2, "weight_loss", "مصري", ["ضغط الدم المرتفع"]),
    (28, "انثى", 168, 59, 1.55, "muscle_gain", "خليجي", []),
    (52, "ذكر", 171, 95, 1.375, "weight_loss", "خليجي", ["كبد دهني"]),
    (9, "انثى", 134, 38, 1.55, "weight_loss", "مصري", []),
    (37, "انثى", 159, 76, 1.2, "weight_loss", "مصري", ["تكيس المبايض"]),
]


def _demo_data(token):
    """‏عميل عيّنة مبني من التوكن. نفس اللينك = نفس الورقة كل مرة."""
    import followup as _fu
    import zlib
    # ‏zlib.crc32 مش hash(): hash للنصوص بيتملّح لكل عملية بايثون،
    # وgunicorn بيشغّل أكتر من worker -- فنفس اللينك كان هيدّي عميل
    # مختلف حسب الـworker اللي ردّ على الطلب.
    age, gender, height, weight, act, goal, culture, symptoms = (
        _DEMO_PROFILES[zlib.crc32(str(token).encode("utf-8"))
                       % len(_DEMO_PROFILES)])
    tdee = int(round(_fu.bmr_mifflin(weight, height, age, gender) * act))
    goal_cal = max(1200 if gender == "انثى" else 1500,
                   tdee - (500 if goal == "weight_loss" else -300))
    return {
        "name": "عميل عيّنة" if cur_lang() == "ar" else "Sample client",
        "age": str(age), "gender": gender, "height": str(height),
        "weight": str(weight), "activity_level": "light",
        "tdee": str(tdee), "goal_cal": str(goal_cal), "goal_type": goal,
        "culture": culture, "diet_plan_type": "standard",
        "protein_per_kg": "1.6", "fat_pct_cal": "30",
        "symptoms": symptoms, "allergies": [], "zigzag_mode": "classic",
    }


@bp.route("/demo/<token>")
def demo_plan(token):
    """‏ورقة عيّنة على نفس قالب ورقة العميل، من غير قاعدة بيانات.

    التوكن بيتستخدم بذرة عشوائية عشان نفس اللينك يدّي نفس الورقة -- لينك
    بيتغيّر كل مرة تفتحه مش مرجع، ومينفعش يتقال عليه "شوف ده".
    """
    data = _demo_data(token)
    data["zigzag"] = zigzag_from_data(data)
    plan = generate_weekly_plan(data, seed="demo:" + str(token))
    return render_template("public_plan.html", lang=session.get("lang", "ar"),
                           plan=plan, data=data, token=token,
                           pdf_url="/demo/%s/pdf" % token, demo=True,
                           client_name=data["name"])


@bp.route("/demo/<token>/pdf")
def demo_plan_pdf(token):
    data = _demo_data(token)
    data["zigzag"] = zigzag_from_data(data)
    plan = generate_weekly_plan(data, seed="demo:" + str(token))
    buf = io.BytesIO(build_pdf(data, plan)); buf.seek(0)
    return send_file(buf, as_attachment=True,
                     download_name="NutraX_sample.pdf",
                     mimetype="application/pdf")


@bp.route("/p/<token>/pdf")
def public_plan_pdf(token):
    row = get_plan_link(token)
    if not row:
        return redirect(f"/p/{token}")
    try:
        plan = json.loads(row.get("plan_json") or "[]")
        data = json.loads(row.get("data_json") or "{}")
        buf = io.BytesIO(build_pdf(data, plan)); buf.seek(0)
        name = (data.get("name", "plan") or "plan").replace(" ", "_")
        return send_file(buf, as_attachment=True,
                         download_name=f"NutraX_{name}.pdf",
                         mimetype="application/pdf")
    except Exception as e:
        log_error("public_plan_pdf", e)
        return redirect(f"/p/{token}")


@bp.route("/api/clients/search")
@staff_required
def clients_search():
    """‏اقتراحات وانت بتكتب -- زي بحث جوجل: قايمة تدوس منها.

    لوحدها مش بتملّي حاجة. الدكتور يدوس على اقتراح، والواجهة تنادي
    /api/followup/lookup بالـkey بتاعه، واللي هو بيملّي فعلاً.
    """
    rows = search_clients(session["uid"], request.args.get("q") or "", limit=8)
    return jsonify({"clients": rows})


# ‏ملفات محرّك القراءة اللي بيشتغل في المتصفح. لو واحد منهم ناقص من
# النشر، الزرار مايظهرش -- أحسن من إنه يظهر ويفضل بيلف.
_ENGINE_FILES = ("tesseract.min.js.gz", "worker.min.js.gz",
                 "tesseract-core-simd-lstm.wasm.js.gz",
                 "tesseract-core-lstm.wasm.js.gz", "eng.traineddata.gz")


def report_engine_ready():
    import os
    base = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "static", "ocr")
    return all(os.path.exists(os.path.join(base, name))
               for name in _ENGINE_FILES)


@bp.route("/followups/<path:key>/rename", methods=["POST"])
@staff_required
def rename_followup(key):
    """‏يصلّح اسم أو موبايل عميل في ملف المتابعة كله.

    ‏ليه محتاج كود ومش مجرد UPDATE: مفتاح العميل نفسه **مبني** على الاسم
    والموبايل (followup.client_key). فتغيير الاسم لازم يغيّر المفتاح في كل
    الزيارات، وإلا الملف يتقسم نصين: الزيارات القديمة على مفتاح والجديدة
    على مفتاح تاني، والتقدّم يتحسب غلط.
    """
    from followup import client_key as _key
    rows = visits_for(session["uid"], key, limit=1)
    if not rows:
        return redirect("/followups")

    new_name = (request.form.get("name") or "").strip()
    new_phone = (request.form.get("phone") or "").strip()
    if not new_name:
        return redirect("/followups/%s?err=name" % key)

    new_key = _key(new_name, new_phone)
    if not new_key:
        return redirect("/followups/%s?err=name" % key)

    # ‏لو المفتاح الجديد لملف موجود بالفعل، الدمج بياخد قرار مش قرارنا:
    # زيارات اتنين يبقوا واحد وترقيمهم يتغيّر، ومفيش رجوع. فبنوقف ونقول.
    if new_key != key and visits_for(session["uid"], new_key, limit=1):
        return redirect("/followups/%s?err=exists" % key)

    try:
        db_run("""UPDATE plan_visits SET client_name=?, phone=?, client_key=?
                  WHERE user_id=? AND client_key=?""",
               (new_name, new_phone, new_key, session["uid"], key))
    except Exception as e:
        log_error("rename_followup", e)
        return redirect("/followups/%s?err=save" % key)
    return redirect("/followups/%s?ok=1" % new_key)


def _renumber(doctor_uid, key):
    """‏يرقّم زيارات الملف من ١ بترتيب تاريخها.

    ‏لازم بعد أي مسح أو دمج: ترقيم الزيارات بيتحسب وقت الحفظ (آخر رقم + ١)،
    فلو زيارة اتشالت من الوسط الترقيم بيبقى فيه فجوة، ولو ملفين اتدمجوا
    بيبقى فيه أرقام مكررة -- والدكتور بيقرا "زيارة ٣" مرتين.
    """
    rows = db_rows("""SELECT id FROM plan_visits WHERE user_id=? AND client_key=?
                      ORDER BY created_at ASC, id ASC""", (doctor_uid, key)) or []
    for number, row in enumerate(rows, start=1):
        db_run("UPDATE plan_visits SET visit_no=? WHERE id=? AND user_id=?",
               (number, row["id"], doctor_uid))
    return len(rows)


def _own_visit(doctor_uid, key, visit_id):
    """‏الزيارة دي بتاعة الدكتور ده وفي الملف ده؟ غير كده مالوش دعوة بيها."""
    return db_row("""SELECT * FROM plan_visits
                     WHERE id=? AND user_id=? AND client_key=?""",
                  (visit_id, doctor_uid, key))


@bp.route("/followups/<path:key>/visit/<int:visit_id>/edit", methods=["POST"])
@staff_required
def edit_visit(key, visit_id):
    """‏يصلّح أرقام زيارة اتدخّلت غلط.

    ‏حساب التقدّم بيتحسب وقت العرض من الزيارات نفسها، فتصليح رقم هنا
    بيصلّح التقدّم كله لوحده -- مش محتاج نلمسه.
    """
    if not _own_visit(session["uid"], key, visit_id):
        return redirect("/followups")

    def _num(name, cast=float):
        raw = (request.form.get(name) or "").strip()
        if raw == "":
            return None
        try:
            value = cast(raw.replace(",", "."))
        except (TypeError, ValueError):
            return "bad"
        return value if value > 0 else "bad"

    weight = _num("weight")
    height = _num("height")
    fat_pct = _num("fat_pct")
    age = _num("age", lambda v: int(float(v)))
    if "bad" in (weight, height, fat_pct, age):
        return redirect("/followups/%s?err=number" % key)
    # ‏الوزن هو اللي التقدّم كله محسوب عليه، فمايبقاش فاضي
    if weight is None:
        return redirect("/followups/%s?err=weight" % key)

    notes = (request.form.get("visit_notes") or "").strip()[:500]
    # ‏الـBMI بيتحسب من الوزن والطول، مابيتكتبش بالإيد -- عشان مايبقاش
    # فيه تلات أرقام بيقولوا حاجتين مختلفتين في نفس السطر.
    bmi = None
    if weight and height and height > 0:
        bmi = round(weight / ((height / 100.0) ** 2), 1)

    try:
        db_run("""UPDATE plan_visits SET weight=?, height=?, fat_pct=?, age=?,
                         bmi=?, visit_notes=? WHERE id=? AND user_id=?""",
               (weight, height, fat_pct, age, bmi, notes, visit_id, session["uid"]))
    except Exception as e:
        log_error("edit_visit", e)
        return redirect("/followups/%s?err=save" % key)
    return redirect("/followups/%s?ok=visit" % key)


@bp.route("/followups/<path:key>/visit/<int:visit_id>/delete", methods=["POST"])
@staff_required
def delete_visit(key, visit_id):
    """‏يمسح زيارة اتسجلت بالغلط، ويرقّم اللي فاضل تاني."""
    if not _own_visit(session["uid"], key, visit_id):
        return redirect("/followups")
    try:
        db_run("DELETE FROM plan_visits WHERE id=? AND user_id=? AND client_key=?",
               (visit_id, session["uid"], key))
        left = _renumber(session["uid"], key)
    except Exception as e:
        log_error("delete_visit", e)
        return redirect("/followups/%s?err=save" % key)
    # ‏آخر زيارة اتمسحت = الملف خلص
    if not left:
        return redirect("/followups")
    return redirect("/followups/%s?ok=deleted" % key)


@bp.route("/followups/<path:key>/merge", methods=["POST"])
@staff_required
def merge_followups(key):
    """‏يدمج ملف في ملف تاني لنفس العميل.

    ‏بيحصل لما الاسم يتكتب بشكلين (أو مرة بموبايل ومرة بدونه)، فالعميل
    يبقى له ملفين وكل واحد بيحسب تقدّمه لوحده -- يعني نزول ٦ كيلو على
    ٣ زيارات بيتقسم ملفين ومحدش شايف الصورة كاملة.

    ‏الدمج مالوش رجوع، فالزر عليه تأكيد، والملف اللي بيروح لازم يكون
    الدكتور اختاره بنفسه من قايمة ملفاته.
    """
    target = (request.form.get("into") or "").strip()
    if not target or target == key:
        return redirect("/followups/%s?err=merge" % key)

    mine = visits_for(session["uid"], key, limit=1)
    theirs = visits_for(session["uid"], target, limit=1)
    if not mine or not theirs:
        return redirect("/followups/%s?err=merge" % key)

    keep = dict(theirs[0])
    try:
        db_run("""UPDATE plan_visits SET client_key=?, client_name=?, phone=?
                  WHERE user_id=? AND client_key=?""",
               (target, keep.get("client_name") or "", keep.get("phone") or "",
                session["uid"], key))
        _renumber(session["uid"], target)
    except Exception as e:
        log_error("merge_followups", e)
        return redirect("/followups/%s?err=save" % key)
    return redirect("/followups/%s?ok=merged" % target)


@bp.route("/api/read-report", methods=["POST"])
@staff_required
def read_report_image():
    """‏صورة ورقة تحليل الجسم -> أرقام جاهزة للفورم.

    الدكتور بيكتب نفس الأرقام اللي مطبوعة قدامه. دي بتقراها من الصورة
    وبترجّعها، والدكتور يشوف ويعدّل. **أي رقم مش مقروء بيرجع فاضي** --
    الخانة الفاضية بتبان، والرقم المخمّن بيمشي في الخطة لحد ما يوصل للعميل.

    الرد بيفصل تلات حاجات عشان الواجهة تعرضها للدكتور:
      filled      اللي اتقرا وهيتحط في الفورم
      unreadable  خانات على الورقة والقراية مش واثقة منها
      dropped     أرقام اتقرت وطلعت برّه المعقول فاتشالت
    """
    import lab_report

    # ‏الطريق العادي: المتصفح قرا الصورة وبعت الكلام. الصورة نفسها
    # مابتخرجش من موبايل الدكتور -- ولا السيرفر ولا أي خدمة بتشوفها.
    payload = request.get_json(silent=True) if request.is_json else None
    upload = request.files.get("image")
    if payload is None and not upload:
        return jsonify({"ok": False, "error": "مافيش قراءة ولا صورة"}), 400
    try:
        if payload is not None:
            data = lab_report.read_browser(payload.get("passes"))
        else:
            # ‏الطريق التاني: الصورة نفسها تتقرا على السيرفر. سايبينه
            # لأنه بيقرا العربي وخط اليد لو الدكتور فعّل مفتاح API.
            data = lab_report.read_report(upload.read(), upload.mimetype)
    except lab_report.ReportError as e:
        # ‏غلطة المفروض الدكتور يقراها ويعرف يعمل إيه، فبترجع زي ما هي
        return jsonify({"ok": False, "error": str(e)}), 400
    except Exception as e:
        log_error("read_report", e)
        return jsonify({"ok": False, "error": "في حاجة وقعت وإحنا بنقرا الصورة"}), 500

    fields = {k: data.get(k) for k in
              ("name", "gender", "age", "height", "weight", "fat_pct", "bmi")
              if data.get(k) is not None}
    # ‏الموبايل المطبوع على الورقة، ومعاه: هو ده عميل جه قبل كده؟
    #
    # ‏ده اللي الدكتور طلبه: «لو الرقم اللي مكتوب في الورقة شوفها من
    # المتابعين ولا لا». فبنرجّع الرقم ومعاه العميل لو لقيناه، والصفحة
    # تملّي الاسم -- وساعتها الشرح بيبقى مقارنة بآخر زيارة لوحده، لأن
    # /api/explain-report بيختار السيناريو من الاسم والتاريخ.
    known = None
    if data.get("phone"):
        fields["phone"] = data["phone"]
        matches = search_clients(session["uid"], data["phone"], limit=2)
        # ‏واحد بالظبط. اتنين معناه إن الرقم مشترك بين ملفين، واختيار
        # واحد منهم غلط أسوأ من إن الدكتور يختار هو.
        if len(matches) == 1:
            known = matches[0]
    # ‏الـBMR مش الـTDEE: الفورم عنده خانة TDEE، وضربها في معامل النشاط شغل
    # الصفحة مش شغلنا -- فبنرجّعه باسمه ونسيب الحساب للفورم.
    if data.get("bmr") is not None:
        fields["bmr"] = data["bmr"]
    # ‏الأرقام اللي مالهاش خانة في الفورم بس الورقة فيها: كتلة العضل،
    # الدهون الحشوية، الماء. كانت بتتقرا وتتضيّع. دلوقتي بترجع عشان
    # شرح الورقة للعميل يستعملها -- دي أهم أرقام في الشرح أصلاً.
    for key in ("muscle_mass", "visceral_fat", "body_water"):
        if data.get(key) is not None:
            fields[key] = data[key]
    # ‏الخانات اللي القراية مارجعتهاش، بأسمائها البرمجية. الواجهة بتفلترها
    # تاني على اللي **لسه فاضي** بعد الملء: الـBMI مثلاً الصفحة بتحسبه من
    # الطول والوزن، فمايصحّش نقول "مقدرتش أقراه، اكتبه إنت" وهو مكتوب
    # قدام الدكتور -- ورقة بتقول حاجة والشاشة بتقول عكسها.
    missing = [k for k in ("name", "gender", "age", "height", "weight",
                           "fat_pct", "bmi") if data.get(k) is None]
    return jsonify({"ok": True, "fields": fields, "missing": missing,
                    "extras": data.get("extras") or [],
                    "unreadable": data.get("unreadable") or [],
                    "dropped": data.get("dropped") or [],
                    # ‏الموبايل اللي على الورقة، وهو ده عميل متابع ولا لأ
                    "phone": data.get("phone"),
                    "known": known,
                    # ‏السطور اللي المحرّك قراها. لما القراية ماتملّيش
                    # حاجة، ده الفرق بين "الورقة مش واضحة" و"العناوين
                    # شكلها مختلف" -- والدكتور يقدر يبعتها ويتصلّح.
                    "seen": (data.get("seen") or [])[:25],
                    # ‏الخانات اللي اتأكّدت بالمعادلة بدل سطرها (الـBMI
                    # من الوزن والطول مثلاً). الدكتور لازم يعرف الرقم
                    # ده جاي منين -- مش كل الأرقام اتقرت من سطرها.
                    "confirmed": data.get("confirmed") or {}})


@bp.route("/api/explain-report", methods=["POST"])
@staff_required
def explain_report():
    """‏أرقام الفحص -> شرح للعميل: يعني إيه، وتشرحها إزاي، وتركّز على إيه.

    ليه على السيرفر مش في الجافاسكربت: النطاقات الطبية والحساب لازم يبقوا
    في مكان واحد عليه اختبارات. ومافيش نداء لأي خدمة برّه -- كله حساب من
    الأرقام اللي دخلت، فمافيش رقم جاي من مكان مانعرفهوش.
    """
    import body_read

    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict):
        return jsonify({"ok": False, "error": "شكل الطلب مش متوقع"}), 400

    numbers = {key: payload.get(key) for key in
               ("gender", "weight", "height", "age", "fat_pct", "bmi", "bmr",
                "tdee", "muscle_mass", "visceral_fat", "body_water")}
    # ‏الحالات: من غيرها سؤال "السمنة عامل خطر ولا مرض قائم؟"
    # مايتجاوبش -- وده أهم سطر في القراءة لعميل BMI بتاعه فوق ٣٠.
    _conds = payload.get("symptoms")
    numbers["symptoms"] = [str(c)[:120] for c in _conds[:40]] \
        if isinstance(_conds, list) else []
    numbers["activity"] = payload.get("activity") or payload.get("tdee")
    numbers["goal_type"] = payload.get("goal_type") or "weight_loss"
    numbers["goal_cal"] = payload.get("goal_cal")
    # ‏الوزن والطول هما الحد الأدنى: من غيرهم مافيش تقسيم ولا BMI ولا هدف.
    if not (body_read._num(numbers.get("weight"))
            and body_read._num(numbers.get("height"))):
        return jsonify({"ok": False,
                        "error": "اكتب الوزن والطول الأول، وبعد كده اضغط اشرح."}), 400

    # ═══ أنهي سيناريو؟ السيرفر بيعرف لوحده، مش الصفحة ═══
    #
    # ‏الهدف من الكلام مختلف في كل حالة، فالكلام نفسه لازم يختلف:
    #
    #   مافيش اسم ولا رقم  ->  فحص سريع. العميل ماعندوش خطة، والكلام
    #                          بيوضّح الفرق بين الميزان والتركيب وبيدعوه
    #                          يبدأ -- وده اللي الدكتور طلبه بالنص.
    #   اسم وله تاريخ      ->  متابعة. الكلام كله على اللي اتغيّر: إيه
    #                          اللي نزل، وليه، وإيه اللي نكمّل عليه.
    #   اسم وملوش تاريخ    ->  أول زيارة بخطة: الأرقام دي نقطة البداية.
    name = (payload.get("name") or "").strip()
    phone = (payload.get("phone") or "").strip()
    mode, progress, visit_no = "free", None, None
    if name:
        mode = "first"
        key = followup.client_key(name, phone)
        previous = last_visit(session["uid"], key) if key else None
        if previous:
            # ‏المقارنة بتتعمل بنفس الكود اللي المتابعات ماشية بيه، مش
            # بحساب تاني -- عشان مايبقاش فيه رقمين بيقولوا نفس الحاجة.
            progress = followup.assess(previous, numbers, cur_lang())
            if progress:
                mode = "followup"
                visit_no = int(previous.get("visit_no") or 1) + 1

    is_ar = session.get("lang", "ar") != "en"
    try:
        result = body_read.explain(numbers, is_ar=is_ar, mode=mode,
                                   progress=progress, visit_no=visit_no)
    except Exception as e:
        log_error("explain_report", e)
        return jsonify({"ok": False, "error": "في حاجة وقعت وإحنا بنجهّز الشرح"}), 500

    result["ok"] = True
    result["text"] = body_read.as_text(result, is_ar=is_ar)
    return jsonify(result)


@bp.route("/api/followup/lookup")
@staff_required
def followup_lookup():
    """الفورم بينادي دي وانت بتكتب الاسم: هو ده عميل جه قبل كده؟

    بترجّع بيانات آخر زيارة عشان الفورم يملّي اللي مش بيتغيّر (الطول، السن،
    الحالات، الحساسية) ويعرض القراءة، من غير ما يقفل على الدكتور أي قرار."""
    name = (request.args.get("name") or "").strip()
    phone = (request.args.get("phone") or "").strip()
    key_arg = (request.args.get("key") or "").strip()

    # ‏لو الدكتور دوس على اقتراح، إحنا عارفين العميل بالظبط -- مفيش تخمين
    # بالاسم ولا بالرقم، ومفيش احتمال إننا نجيب حد تاني بنفس الاسم.
    if key_arg:
        rows = visits_for(session["uid"], key_arg, limit=12)
        matched_by = "pick" if rows else None
        if not rows:
            return jsonify({"found": False})
    else:
        # ‏الرقم أولاً: الدكتور بيكتب الموبايل قبل الاسم عادة، وclient_key مبني
        # على الاسم فمابيلاقيش حاجة من غيره. فبندوّر بالرقم لوحده، وبنرجع للاسم
        # بس لو الرقم مالقاش (أو مكتوب ناقص).
        rows = visits_by_phone(session["uid"], phone, limit=12)
        matched_by = "phone" if rows else None

    if not rows:
        key = followup.client_key(name, phone)
        if not key or len(followup.fold_name(name)) < 3:
            return jsonify({"found": False})
        rows = visits_for(session["uid"], key, limit=12)
        matched_by = "name"
    if not rows:
        return jsonify({"found": False})

    key = dict(rows[0]).get("client_key") or followup.client_key(name, phone)

    prev = dict(rows[0])
    history = [{
        "no": r["visit_no"], "weight": r["weight"], "fat_pct": r["fat_pct"],
        "goal_cal": r["goal_cal"],
        "date": str(r["created_at"])[:10],
    } for r in reversed([dict(x) for x in rows])]

    try:
        conditions = json.loads(prev.get("conditions") or "[]")
    except (ValueError, TypeError):
        conditions = []

    return jsonify({
        "found": True,
        "key": key,
        "matched_by": matched_by,
        "name": prev.get("client_name"),
        "next_visit_no": int(prev.get("visit_no") or 1) + 1,
        "days_since": followup._days_between(prev.get("created_at")),
        "last": {
            "weight": prev.get("weight"), "height": prev.get("height"),
            "age": prev.get("age"), "gender": prev.get("gender"),
            "fat_pct": prev.get("fat_pct"), "tdee": prev.get("tdee"),
            "bmi": prev.get("bmi"),
            "goal_cal": prev.get("goal_cal"), "activity": prev.get("activity"),
            "goal_type": prev.get("goal_type"),
            "diet_plan_type": prev.get("diet_plan_type"),
            "date": str(prev.get("created_at"))[:10],
        },
        "conditions": conditions,
        "history": history,
        "summary": followup.summarise_history([dict(r) for r in rows]),
    })


@bp.route("/followups")
@staff_required
def followups():
    """‏لوحة المتابعة: كل العملاء، ومين محتاج تدخّل.

    كانت بتعرض الاسم وعدد الزيارات والتاريخ وبس -- ولا واحدة فيهم بتقول
    إيه اللي حصل. عشان يعرف مين واقف كان لازم يفتح كل ملف لوحده.
    """
    u = get_user_by_id(session["uid"])
    data = followup.board(all_visits(session["uid"]), cur_lang())
    return render_template("followups.html", user=u, lang=session.get("lang", "ar"),
                           clients=data["rows"], counts=data["counts"],
                           state=request.args.get("state") or "")


@bp.route("/followups/<path:key>")
@staff_required
def followup_detail(key):
    u = get_user_by_id(session["uid"])
    rows = [dict(r) for r in visits_for(session["uid"], key, limit=50)]
    if not rows:
        return redirect("/followups")

    # كل زيارة مقارنة باللي قبلها، عشان الجدول يعرض التغيّر مش الأرقام بس
    steps = []
    for i, v in enumerate(rows):
        prev = rows[i + 1] if i + 1 < len(rows) else None
        steps.append({"visit": v, "progress": followup.assess(prev, v, cur_lang())})

    return render_template("followup_detail.html", user=u, lang=session.get("lang", "ar"),
                           client_name=rows[0].get("client_name"), client_key=key,
                           client_phone=rows[0].get("phone") or "",
                           err=request.args.get("err"), saved=request.args.get("ok"),
                           others=[c for c in recent_clients(session["uid"])
                                   if c.get("client_key") != key],
                           steps=steps, summary=followup.summarise_history(rows))


@bp.route("/preview")
@staff_required
def preview():
    u = get_user_by_id(session["uid"])
    data = draft_store.draft_data()
    plan = draft_store.draft_plan()
    if not data or not plan: return redirect("/generate")
    current_request_id = session.get("current_request_id")
    # ‏ورقة العميل بقت جدول وممنوع/مسموح وبس. التحذيرات الإكلينيكية
    # بتتجمّع وهي بتتبني، وبتتعرض هنا -- الأخصائي بيقراها قبل التسليم.
    sheet_notes = []
    try:
        import plan_engine
        plan_engine.plan_html(data, plan)   # بتملا data["sheet_notes"]
        sheet_notes = data.get("sheet_notes") or []
    except Exception as e:
        log_error("preview_notes", e)
    # ‏وجبات بتتصادم مع حالة العميل أو مع اللي طلب يبعد عنه. المولّد
    # مابيطلّعهاش، بس التعديل بالإيد والقالب المستورد ممكن يدخّلوها.
    problems = {}
    try:
        problems = {"%d:%s" % k: _problem_text(v)
                    for k, v in plan_tools.plan_problems(data, plan).items()}
    except Exception as e:
        log_error("preview_problems", e, critical=True)
    calc_warns = {}
    try:
        for _i, _day in enumerate(plan or []):
            for _k in plan_tools.MEAL_KEYS:
                if _day.get(_k):
                    _w = _calc_warning(_day[_k])
                    if _w:
                        calc_warns["%d:%s" % (_i, _k)] = _w
    except Exception as e:
        log_error("preview_calc_warning", e)
    templates = db_rows("SELECT id, name, diet_type, goal_cal FROM plan_templates "
                        "WHERE user_id=? ORDER BY id DESC", (session["uid"],))
    return render_template("preview.html", user=u, lang=session.get("lang","ar"),
                           data=data, plan=plan, current_request_id=current_request_id,
                           sheet_notes=sheet_notes, diet_plans=DIET_PLAN_TYPES,
                           problems=problems, calc_warns=calc_warns, templates=templates,
                           gap_alert=plan_tools.GAP_ALERT_KCAL,
                           tpl_msg=request.args.get("tpl", ""),
                           tpl_replaced=request.args.get("replaced", type=int) or 0,
                           tpl_kept=request.args.get("kept", type=int) or 0)


# ── القوالب: أسبوع وجبات يتحفظ ويتحط لعميل تاني ─────────────────────

@bp.route("/templates/save", methods=["POST"])
@staff_required
def template_save():
    data = draft_store.draft_data()
    plan = draft_store.draft_plan()
    name = " ".join((request.form.get("name") or "").split())[:80]
    if not data or not plan or not name:
        return redirect("/preview?tpl=bad_name")
    db_run("INSERT INTO plan_templates (user_id, name, diet_type, goal_cal, "
           "plan_json) VALUES (?,?,?,?,?)",
           (session["uid"], name, data.get("diet_plan_type", "standard"),
            _int_or_none(data.get("goal_cal")),
            json.dumps(plan_tools.template_from(plan), ensure_ascii=False)))
    return redirect("/preview?tpl=saved")


@bp.route("/templates/<int:tid>/apply", methods=["POST"])
@staff_required
def template_apply(tid):
    data = draft_store.draft_data()
    plan = draft_store.draft_plan()
    row = db_row("SELECT * FROM plan_templates WHERE id=? AND user_id=?",
                 (tid, session["uid"]))
    if not data or not plan or not row:
        return redirect("/preview?tpl=missing")
    try:
        template = json.loads(row["plan_json"] or "[]")
    except ValueError:
        template = []
    if not plan_tools.template_fits(plan, template):
        return redirect("/preview?tpl=misfit")
    done = plan_tools.apply_template(
        data, plan, template, lambda key: _filtered_meals(data, _pool_key(key)))
    draft_store.set_draft(plan=plan)
    return redirect("/preview?tpl=applied&replaced=%d&kept=%d"
                    % (len(done["replaced"]), len(done["kept"])))


@bp.route("/templates/<int:tid>/delete", methods=["POST"])
@staff_required
def template_delete(tid):
    db_run("DELETE FROM plan_templates WHERE id=? AND user_id=?",
           (tid, session["uid"]))
    return redirect(request.form.get("back") if request.form.get("back")
                    in ("/saved", "/preview") else "/saved")


def _int_or_none(value):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _pool_key(meal_type):
    """Which meal pool feeds a slot -- the mapping swap_meal already uses."""
    if meal_type in ("meal1", "iftar", "post_workout"):
        return "lunch"
    if meal_type in ("meal2", "suhoor"):
        return "dinner"
    if meal_type in ("snack1", "snack2", "pre_workout"):
        return "breakfast"
    return meal_type

@bp.route("/shopping")
@staff_required
def shopping():
    """‏قايمة مشتريات الأسبوع، مجموعة من جرامات الجدول.

    ‏العميل بيمسك الورقة ويروح السوق ويقف: محتاج يشتري كام؟ الجمع ده
    شغل على ٢٨ خانة، فبيشتري بالتخمين -- أكتر فيبوظ، أو أقل فالجدول
    يقف نص الأسبوع. والمعلومة موجودة في الورقة أصلاً.
    """
    import shopping_list
    u = get_user_by_id(session["uid"])
    data = draft_store.draft_data()
    plan = draft_store.draft_plan()
    if not data or not plan:
        return redirect("/generate")
    try:
        items = shopping_list.build(plan, cur_lang())
    except Exception as e:
        log_error("shopping", e)
        items = {"groups": [], "loose": [], "unknown": []}
    return render_template("shopping.html", user=u,
                           lang=session.get("lang", "ar"),
                           data=data, items=items)


def _filtered_meals(data, pool_key, culture=None):
    """بيرجّع وجبات pool_key بعد تطبيق: الحالة المرضية + الحساسية + المرفوض + الكيتو/لو-كارب."""
    goal = data.get("goal_type", "weight_loss")
    if goal == "cutting": goal = "weight_loss"  # التنشيف = وجبات عجز سعرات + بروتين عالي
    culture = culture or data.get("culture", "مصري")
    diet_type = data.get("diet_plan_type", "standard")
    symptoms = data.get("symptoms", []) or []
    notes = data.get("notes", "")
    disliked = data.get("disliked_foods", "")
    allergies = data.get("allergies", []) if isinstance(data.get("allergies"), list) else []
    exclusions = parse_user_exclusions(notes, disliked, allergies)
    pool = get_meal_pool(goal, culture)
    meals = list(pool.get(pool_key, []))
    if diet_type == "keto" and pool_key in ("breakfast", "lunch", "dinner"):
        # ‏نفس اختيار المولّد، عشان التبديل مايجيبش وجبة المولّد كان هيرفضها.
        return filter_carbs(keto_meals(pool_key, meals, symptoms, exclusions), True)
    try:
        # pool_key هو اسم الخانة نفسه ("breakfast"/"lunch"/...)، فالبديل
        # لما الطابور يفضى بيتجاب من بدايل الخانة دي.
        meals = filter_by_conditions(meals, symptoms, pool_key) or meals
    except Exception as e:
        # Falling through here hands a patient with medical conditions the
        # unfiltered list -- exactly the food the ban exists to prevent. It
        # must never pass unnoticed.
        log_error(f"safety filtering failed for symptoms={symptoms!r}", e, critical=True)
    meals = filter_meals_by_exclusions(
        meals, exclusions, pool_key if pool_key in ("breakfast", "lunch", "dinner") else None, symptoms)
    if diet_type == "keto":
        meals = filter_carbs(meals, True) or meals
    elif diet_type == "low_carb":
        meals = (low_carb_meals(pool_key, meals, symptoms, exclusions, data.get("age"))
                 if pool_key in ("breakfast", "lunch", "dinner") else filter_carbs(meals, False))
    return meals

SNACK_SLOTS = ("snack", "snack1", "snack2")


def _meal_incomplete(text):
    """True when the item-by-item calculation of this meal is incomplete.
    The cal/p shown beside it is the library's WRITTEN total, not computed
    from the items, and the picker marks that. It does not verify the total."""
    import meal_macros
    try:
        return not meal_macros.macros(text)["exact"]
    except Exception:  # noqa: BLE001
        return True


def _snack_options(data):
    """أسناك العميل للتبديل، بنفس شكل وجبات الطابور ({"meal", "cal", "p"}).

    ‏من نفس الطابور اللي المولّد بيوزّع منه (plan_engine.snack_queue)،
    مفلتر على الحالة والمرفوضات. snack1/snack2 كانوا بيتقروا هنا كخانة
    فطار، فالتبديل كان هيحط "فول + بيض + خبز" مكان تفاحة.
    """
    import meal_macros
    import plan_engine
    out = []
    for m in plan_engine.snack_queue(data):
        if isinstance(m, dict):
            out.append(m)
            continue
        # ‏الأسناك نصوص من غير ماكروز مخزّنة: السعرات المكتوبة جنبها هي
        # المرجع، والبروتين بيتحسب من أصنافها -- من غير كده القايمة كانت
        # بتكتب "٠ بروتين" جنب زبادي يوناني.
        kcal = re.search(r"(\d+)\s*kcal", m)
        mm = meal_macros.macros(m)
        # an incomplete calculation is a partial sum: not a number to show
        # as the snack's calories/protein (a written kcal label still is).
        out.append({"meal": m,
                    "cal": int(kcal.group(1)) if kcal else (mm["cal"] if mm["exact"] else None),
                    "p": mm["p"] if mm["exact"] else None,
                    "incomplete": not mm["exact"]})
    return out


def _problem_text(problems):
    """What the page says about a meal that clashes with this client."""
    if not problems:
        return ""
    ar = cur_lang() == "ar"
    parts = []
    for p in problems:
        if p["kind"] == "condition":
            name = p["what"] if ar else ENGLISH_CONDITIONS.get(p["what"], p["what"])
            parts.append(("ممنوع مع: %s" if ar else "Not allowed with: %s") % name)
        else:
            parts.append(("العميل طلب يبعد عن: %s" if ar
                          else "The client asked to avoid: %s") % p["what"])
    return " · ".join(dict.fromkeys(parts))


def _calc_warning(text):
    """Plain words for each item the calculator did NOT count, so the day total is never silently short.
    Only items the user typed with a quantity or a USDA key are named (bare descriptive words are not)."""
    if not text or not isinstance(text, str):
        return ""
    import meal_macros
    from food_suggest import hide_ref, _ref_names
    ar = cur_lang() == "ar"
    try:
        rows = meal_macros.macros(text)["items"]
    except Exception:
        return ""
    known = [full for full, _clean in _ref_names()]
    out = []
    for r in rows:
        why = r.get("unresolved")
        raw = r.get("text") or ""
        if not why and r.get("food") and (r.get("grams") or 0) > 0:
            continue
        has_ref = bool(re.search(r"\(USDA\s*\d+\)", raw))
        if not why and not (has_ref or re.search(r"\d", raw)):
            continue
        name = hide_ref(raw)
        if has_ref and not any(full in raw for full in known):
            msg = "رقم USDA غير معروف، مش محسوب: %s" if ar else "Unknown USDA number, not counted: %s"
            name = raw
        elif why in ("composite", "dish"):
            msg = "وجبة مركبة، مش محسوبة: %s" if ar else "Mixed dish, not counted: %s"
        elif why and why.startswith("size"):
            msg = "حجم البيضة مش محدد، اكتب الوزن بالجرام أو كبيرة، مش محسوب: %s" if ar else "Egg size not stated (write grams or large), not counted: %s"
        elif why and why.startswith("basis"):
            msg = "مفيش مصدر مطبوخ مؤكد للصنف، مش محسوب: %s" if ar else "No confirmed cooked source for this food, not counted: %s"
        else:
            msg = "صنف مش معروف، مش محسوب: %s" if ar else "Unrecognised food, not counted: %s"
        out.append(msg % name)
    return " · ".join(dict.fromkeys(out))


def _join_warn(a, b):
    return " · ".join(x for x in (a, b) if x)


def _change_meal(data, plan, day_idx, meal_type, new_text):
    """Write one meal into the draft and report what that did to the day.

    Every route that changes a meal goes through here, so none of them can
    forget the check: the day's new total, its gap from the target, and
    whether the new text clashes with this client's conditions.
    """
    day = plan[day_idx]
    check = plan_tools.apply_change(data, day, day.get(meal_type, ""), new_text)
    day[meal_type] = new_text
    draft_store.set_draft(plan=plan)
    check["warning"] = _join_warn(_problem_text(check.pop("problems")), _calc_warning(new_text))
    return check


def _meal_display(text):
    """The meal as the current user should read it -- stored Arabic, or English."""
    from food_suggest import hide_ref, name_bare, no_emoji
    if cur_lang() == "ar":
        return no_emoji(hide_ref(text))
    return no_emoji(hide_ref(translate_meal(name_bare(text))))


@bp.route("/swap_meal", methods=["POST"])
@staff_required
def swap_meal():
    data = draft_store.draft_data()
    plan = draft_store.draft_plan()
    if not data or not plan: return jsonify({"ok": False}), 400
    day_idx = int(request.form.get("day_idx", 0))
    meal_type = request.form.get("meal_type", "breakfast")
    pool_key = meal_type
    if meal_type in ["meal1", "meal2", "iftar", "suhoor", "snack1", "snack2", "pre_workout", "post_workout"]:
        if meal_type in ["meal1", "iftar"]: pool_key = "lunch"
        elif meal_type in ["meal2", "suhoor"]: pool_key = "dinner"
        elif meal_type in ["snack1", "snack2"]: pool_key = "breakfast"
        elif meal_type == "pre_workout": pool_key = "breakfast"
        elif meal_type == "post_workout": pool_key = "lunch"
    meals = (_snack_options(data) if meal_type in SNACK_SLOTS
             else _filtered_meals(data, pool_key))
    if meals:
        current = plan[day_idx].get(meal_type, "")
        options = [m for m in meals if m["meal"] != current]
        if options:
            new_meal = random.choice(options)
            check = _change_meal(data, plan, day_idx, meal_type, new_meal["meal"])
            return jsonify({"ok": True, "new_meal": new_meal["meal"],
                            "display": _meal_display(new_meal["meal"]),
                            "items": _items_for_page(new_meal["meal"]),
                            "check": check})
    return jsonify({"ok": False}), 400

@bp.route("/get_meal_options", methods=["POST"])
@staff_required
def get_meal_options():
    data = draft_store.draft_data()
    if not data: return jsonify({"ok": False, "options": []}), 400
    meal_type = request.form.get("meal_type", "breakfast")
    culture = data.get("culture", "مصري")
    diet_type = data.get("diet_plan_type", "standard")
    pool_key = meal_type
    if meal_type in ["meal1", "meal2", "iftar", "suhoor", "snack1", "snack2", "pre_workout", "post_workout"]:
        if meal_type in ["meal1", "iftar"]: pool_key = "lunch"
        elif meal_type in ["meal2", "suhoor"]: pool_key = "dinner"
        elif meal_type in ["snack1", "snack2"]: pool_key = "breakfast"
        elif meal_type == "pre_workout": pool_key = "breakfast"
        elif meal_type == "post_workout": pool_key = "lunch"
    all_options = []
    if meal_type in SNACK_SLOTS:
        # ‏السناك من طابور الأسناك بس: مطابخ تانية هنا معناها أطباق كاملة
        for m in _snack_options(data):
            all_options.append({"meal": m["meal"], "display": _meal_display(m["meal"]),
                                "cal": m.get("cal", 0), "p": m.get("p", 0), "source": culture,
                                "incomplete": bool(m.get("incomplete"))})
        return jsonify({"ok": True, "options": all_options})
    for m in _filtered_meals(data, pool_key):
        all_options.append({"meal": m["meal"], "display": _meal_display(m["meal"]),
                            "cal": m.get("cal", 0), "p": m.get("p", 0), "source": culture,
                            "incomplete": _meal_incomplete(m["meal"])})
    # مطابخ تانية (مفلترة برضو) - مش للكيتو/لو-كارب عشان النشويات
    if diet_type not in ("keto", "low_carb"):
        for oc in ["مصري", "خليجي", "شامي", "مغربي", "عالمي"]:
            if oc == culture:
                continue
            for m in _filtered_meals(data, pool_key, culture=oc)[:5]:
                all_options.append({"meal": m["meal"], "display": _meal_display(m["meal"]),
                                    "cal": m.get("cal", 0), "p": m.get("p", 0), "source": oc,
                                    "incomplete": _meal_incomplete(m["meal"])})
    return jsonify({"ok": True, "options": all_options})

@bp.route("/replace_meal", methods=["POST"])
@staff_required
def replace_meal():
    plan = draft_store.draft_plan()
    if not plan: return jsonify({"ok": False, "error": "no plan"}), 400
    try:
        day_idx = int(request.form.get("day_idx", 0))
        meal_type = request.form.get("meal_type", "")
        new_meal = request.form.get("new_meal", "").strip()
        if not new_meal or not meal_type: return jsonify({"ok": False, "error": "missing data"}), 400
        if day_idx < 0 or day_idx >= len(plan): return jsonify({"ok": False, "error": "invalid day"}), 400
        check = _change_meal(draft_store.draft_data() or {}, plan, day_idx,
                             meal_type, new_meal)
        return jsonify({"ok": True, "new_meal": new_meal,
                        "display": _meal_display(new_meal),
                        "items": _items_for_page(new_meal), "check": check})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500

@bp.route("/move_meal", methods=["POST"])
@staff_required
def move_meal():
    """يبدّل وجبة باللي فوقها أو تحتها في نفس اليوم.

    مش كل الناس بتاكل بنفس الترتيب: فيه اللي بياكل الغدا بدري والفطار متأخر.
    ده بيسيب الدكتور يرتّب اليوم زي ما العميل فعلاً بيأكل، من غير ما يعيد
    كتابة الوجبتين بإيده."""
    plan = draft_store.draft_plan()
    if not plan:
        return jsonify({"ok": False, "error": "no plan"}), 400
    try:
        day_idx = int(request.form.get("day_idx", 0))
        a = request.form.get("meal_type", "")
        b = request.form.get("other_type", "")
        if not a or not b:
            return jsonify({"ok": False, "error": "missing data"}), 400
        if day_idx < 0 or day_idx >= len(plan):
            return jsonify({"ok": False, "error": "invalid day"}), 400
        day = plan[day_idx]
        if a not in day or b not in day:
            return jsonify({"ok": False, "error": "unknown meal"}), 400
        day[a], day[b] = day[b], day[a]
        draft_store.set_draft(plan=plan)
        return jsonify({"ok": True, "a": day[a], "b": day[b]})
    except Exception as e:
        log_error("move_meal", e)
        return jsonify({"ok": False, "error": "failed"}), 500


@bp.route("/nudge_item", methods=["POST"])
@staff_required
def nudge_item():
    """زوّد أو نقّص كمية صنف واحد في الوجبة خطوة واحدة.

    ‏بيعدّي على _change_meal زي أي تعديل تاني: مجموع اليوم بيتحدّث، والتحذير
    الطبي بيرجع لو الوجبة فيها حاجة ممنوعة على العميل. الزرار ده باب تاني
    لتغيير الوجبة، والباب اللي مابيتفحصش هو بالظبط اللي plan_tools اتعمل
    عشان يقفله.
    """
    plan = draft_store.draft_plan()
    if not plan:
        return jsonify({"ok": False, "error": "no plan"}), 400
    try:
        day_idx = int(request.form.get("day_idx", -1))
        item = int(request.form.get("item", -1))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "missing data"}), 400
    direction = {"+1": 1, "-1": -1}.get(request.form.get("dir", ""))
    meal_type = request.form.get("meal_type", "")
    if not direction or not (0 <= day_idx < len(plan)) or not plan[day_idx].get(meal_type):
        return jsonify({"ok": False, "error": "missing data"}), 400
    new_text = portion_scale.nudge_item(plan[day_idx][meal_type], item, direction)
    if not new_text:
        return jsonify({"ok": False, "error": "limit"}), 400
    check = _change_meal(draft_store.draft_data() or {}, plan, day_idx,
                         meal_type, new_text)
    return jsonify({"ok": True, "new_meal": new_text,
                    "display": _meal_display(new_text),
                    "items": _items_for_page(new_text), "check": check})


def _slot_from_form(plan):
    """(رقم اليوم، الخانة) من الفورم، أو None لو مش خانة موجودة في اليوم ده.

    ‏الخانة الفاضية بتتقبل: وجبة اتشالت كل أصنافها بتفضل مكان يتضاف فيه.
    """
    try:
        day_idx = int(request.form.get("day_idx", -1))
    except (TypeError, ValueError):
        return None
    meal_type = request.form.get("meal_type", "")
    if not (0 <= day_idx < len(plan)) or meal_type not in plan[day_idx]:
        return None
    if meal_type not in plan_tools.MEAL_KEYS:
        return None
    return day_idx, meal_type


def _item_change(plan, day_idx, meal_type, new_text):
    check = _change_meal(draft_store.draft_data() or {}, plan, day_idx,
                         meal_type, new_text)
    return jsonify({"ok": True, "new_meal": new_text,
                    "display": _meal_display(new_text) if new_text else "",
                    "items": _items_for_page(new_text), "check": check})


@bp.route("/remove_item", methods=["POST"])
@staff_required
def remove_item():
    """شيل صنف من الوجبة -- بعد ما الدكتور أكّد في الصفحة.

    ‏بيعدّي على _change_meal زي أي تغيير: المجموع بيتحدّث والفحص الطبي
    بيشتغل على اللي فاضل.
    """
    plan = draft_store.draft_plan()
    slot = _slot_from_form(plan) if plan else None
    if not slot:
        return jsonify({"ok": False, "error": "missing data"}), 400
    try:
        item = int(request.form.get("item", -1))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "missing data"}), 400
    new_text = portion_scale.remove_item(plan[slot[0]].get(slot[1]) or "", item)
    if new_text is None:
        return jsonify({"ok": False, "error": "no such item"}), 400
    return _item_change(plan, slot[0], slot[1], new_text)


@bp.route("/set_item_qty", methods=["POST"])
@staff_required
def set_item_qty():
    """الكمية زي ما الدكتور كتبها في الخانة، بدل ما يضغط ناقص وزايد كذا مرة."""
    plan = draft_store.draft_plan()
    slot = _slot_from_form(plan) if plan else None
    if not slot:
        return jsonify({"ok": False, "error": "missing data"}), 400
    try:
        item = int(request.form.get("item", -1))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "missing data"}), 400
    raw = (request.form.get("qty") or "").strip().replace(",", ".")
    # ‏الأرقام العربي (٨٥) زي الإنجليزي: الكيبورد العربي على الموبايل بيكتبها
    raw = raw.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩٫", "0123456789."))
    new_text = portion_scale.set_item_qty(plan[slot[0]].get(slot[1]) or "", item, raw)
    if new_text is None:
        return jsonify({"ok": False, "error": "bad quantity"}), 400
    return _item_change(plan, slot[0], slot[1], new_text)


@bp.route("/add_item", methods=["POST"])
@staff_required
def add_item():
    """ضيف صنف في آخر الوجبة من خانة الإضافة.

    ‏المكتوب بالإيد هو بالظبط اللي plan_tools اتعمل عشانه: بيتحفظ، بس
    التحذير بيرجع لو فيه حاجة ممنوعة على العميل.
    """
    plan = draft_store.draft_plan()
    slot = _slot_from_form(plan) if plan else None
    if not slot:
        return jsonify({"ok": False, "error": "missing data"}), 400
    # ‏صنف من غير كمية بيتكتب بحصة واحدة (صاحب المشروع، ٢٨ ديسمبر)، والدكتور
    # بيغيّر الرقم من الشريحة لو عايز.
    from food_suggest import with_serving
    new_text = portion_scale.add_item(plan[slot[0]].get(slot[1]) or "",
                                      with_serving(request.form.get("text", "")))
    if new_text is None:
        return jsonify({"ok": False, "error": "empty"}), 400
    return _item_change(plan, slot[0], slot[1], new_text)


@bp.route("/api/food_suggest")
@staff_required
def food_suggest_api():
    """Food names offered while the doctor types (see food_suggest.py). Read-only."""
    import food_suggest
    return jsonify({"ok": True, "q": food_suggest.split_query(request.args.get("q", "")),
                    "items": food_suggest.suggest(request.args.get("q", "")),
                    "total": food_suggest.total(request.args.get("q", ""))})


@bp.route("/edit_meal", methods=["POST"])
@staff_required
def edit_meal():
    plan = draft_store.draft_plan()
    if not plan: return jsonify({"ok": False, "error": "no plan"}), 400
    try:
        day_idx = int(request.form.get("day_idx", 0))
        meal_type = request.form.get("meal_type", "")
        new_text = request.form.get("new_text", "").strip()
        if not new_text or not meal_type: return jsonify({"ok": False, "error": "missing data"}), 400
        if day_idx < 0 or day_idx >= len(plan): return jsonify({"ok": False, "error": "invalid day"}), 400
        check = _change_meal(draft_store.draft_data() or {}, plan, day_idx,
                             meal_type, new_text)
        return jsonify({"ok": True, "saved_text": new_text, "new_meal": new_text,
                        "display": _meal_display(new_text),
                        "items": _items_for_page(new_text), "check": check})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500

