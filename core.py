# -*- coding: utf-8 -*-
"""The pieces every part of NutraX needs: the app object, configuration,
security headers, the database layer, authentication, and the shared template
helpers.

Split out of app.py, which had grown to 4,700 lines holding routes,
permissions, the database, PDF generation, plan logic and notifications all at
once. Route modules import from here; nothing here imports a route module, so
there is no cycle.

`app` still lives here, so `gunicorn app:app` keeps working -- app.py imports
it back out.
"""

from flask import Flask, render_template, request, redirect, session, send_file, jsonify, Response
import hashlib, os, json, io, random, re, threading
from datetime import timedelta, datetime

app = Flask(__name__)

# ‏Sentry: إيميل لما صفحة تضرب (لو SENTRY_DSN متحط) -- monitoring.py
import monitoring as _monitoring
_monitoring.init()

# ═══ حماية CSRF ═══
from flask_wtf import CSRFProtect
csrf = CSRFProtect(app)
# ‏التوكن كان عمره ساعة (افتراضي Flask-WTF). الدكتور بيفتح المعاينة ويشتغل
# عليها بعدين، وبعد ساعة كل زرار فيها (حذف، زايد، ناقص، كتابة الجرامات)
# كان بيرجع 400 والصفحة ساكتة -- "الزراير دي مش شغالة" (١٣ ديسمبر).
# التوكن لسه مربوط بالجلسة، فعمره بقى عمر الجلسة.
app.config["WTF_CSRF_TIME_LIMIT"] = None
# ‏كان هنا pdf_generator.py: قالب جاهز بتلت مسارات عيّنة من غير دخول
# (/meal-plan/preview و pdf و patient/<id>.pdf). اتنين كانوا بيرجّعوا 500
# لأي زائر، والتالت كان بيشغّل WeasyPrint لأي حد يطلب على سيرفر Render
# المجاني. اتشالوا؛ الورق الحقيقي من plan_engine. (tests/test_pdf_sample_routes.py)
# SECRET_KEY لازم يجي من متغير بيئة — لو مش موجود نولّد واحد عشوائي (الجلسات هتتقطع مع كل restart لحد ما تضيفه)
import secrets as _secrets
app.secret_key = os.environ.get("SECRET_KEY") or _secrets.token_hex(32)
if not os.environ.get("SECRET_KEY"):
    print("WARNING: SECRET_KEY env var not set — using a random key. Sessions will reset on every restart. Set SECRET_KEY in Render environment settings.")
app.permanent_session_lifetime = timedelta(days=30)

# ═══ هل ده سيرفر بيخدم ناس حقيقيين؟ ═══
# Render بيحط RENDER=true في كل السيرفسات، وممكن كمان تحط ENV=production بنفسك.
# محلياً الاتنين مش موجودين، فالإعدادات الصارمة مابتتفعّلش وبتقدر تشتغل على http.
IS_PRODUCTION = (os.environ.get("ENV", "").lower() == "production"
                 or os.environ.get("RENDER", "").lower() == "true")

# ═══ حد حجم الرفع ═══
try:
    app.config["MAX_CONTENT_LENGTH"] = int(os.environ.get("MAX_UPLOAD_MB", "20")) * 1024 * 1024
except ValueError:
    app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024

# ═══ كوكي الجلسة ═══
# الجلسة عايشة 30 يوم على أجهزة فيها بيانات صحية، فلازم تتقفل:
#   Secure   — ماتتبعتش أبداً على http عادي (على البرودكشن بس، عشان التطوير المحلي)
#   SameSite — الكوكي ماتتبعتش مع طلبات جاية من مواقع تانية
#   HttpOnly — جافاسكريبت مش بتشوفها (متفعّلة أصلاً بشكل افتراضي في Flask)
app.config.update(
    SESSION_COOKIE_SECURE=IS_PRODUCTION,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_HTTPONLY=True,
)

# ═══ تسريع الموقع ═══
import gzip as _gzip

@app.route("/.well-known/assetlinks.json")
def assetlinks():
    """ملف Digital Asset Links — بيربط تطبيق Google Play بالموقع (TWA).
    البصمة SHA256 بتتحط في متغير بيئة PLAY_SHA256 في Render لما تيجي من Play Console."""
    sha = os.environ.get("PLAY_SHA256", "").strip()
    package = os.environ.get("PLAY_PACKAGE", "com.nutrax.app").strip()
    if not sha:
        return jsonify([]), 200
    fingerprints = [f.strip().upper() for f in sha.split(",") if f.strip()]
    return jsonify([{
        "relation": ["delegate_permission/common.handle_all_urls"],
        "target": {"namespace": "android_app", "package_name": package,
                   "sha256_cert_fingerprints": fingerprints}
    }]), 200


# ═══ ملفات محرّك القراءة اللي بيشتغل في المتصفح ═══
#
# ‏القراءة بتحصل في متصفح الدكتور نفسه، مش على السيرفر. ليه:
#
#   ١. الميزة شغالة من غير أي تركيب ولا مفتاح ولا إعداد على الاستضافة --
#      وده اللي الدكتور طلبه بالنص بعد ما الميزة فضلت مقفولة مرتين.
#   ٢. الصورة مابتخرجش من الموبايل خالص. مافيش سيرفر ولا خدمة بتشوف
#      ورقة تحليل العميل.
#   ٣. الاستضافة عندها ٥١٢ ميجا رام والتطبيق ماشي فيهم. محرّك القراءة
#      بياخد ~٢٨٠ -- كان أول صورة تقدر تنيّم الموقع كله.
#
# ‏الملفات مضغوطة .gz في المخزن (٥.٧ ميجا بدل ١١)، وبتتبعت بـContent-Encoding
# فالمتصفح بيفكّها بنفسه: الدكتور بينزّل ~١.٥ ميجا مرة واحدة وبعدها من الكاش.
_OCR_ASSETS = {
    # ‏اسم الطلب: (الملف في المخزن, النوع, مبعوت مضغوط؟)
    "tesseract.min.js":      ("tesseract.min.js.gz", "text/javascript", True),
    "worker.min.js":         ("worker.min.js.gz", "text/javascript", True),
    "tesseract-core-simd-lstm.wasm.js":
        ("tesseract-core-simd-lstm.wasm.js.gz", "text/javascript", True),
    "tesseract-core-lstm.wasm.js":
        ("tesseract-core-lstm.wasm.js.gz", "text/javascript", True),
    # ‏دي بتتبعت مضغوطة **كما هي**: المكتبة بتفكّها بنفسها وبتدوّر على
    # بصمة الـgzip جوّه الملف. لو بعتناها بـContent-Encoding المتصفح كان
    # هيفكّها والمكتبة تدوّر على البصمة ماتلاقيهاش.
    "eng.traineddata.gz":    ("eng.traineddata.gz", "application/octet-stream", False),
}


@app.route("/ocr/<path:name>")
def ocr_asset(name):
    """‏ملفات محرّك القراءة. قايمة مقفولة بالاسم -- مافيش مسار جاي من بره."""
    entry = _OCR_ASSETS.get(name)
    if not entry:
        return ("", 404)
    filename, content_type, encoded = entry
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "static", "ocr", filename)
    try:
        with open(path, "rb") as fh:
            blob = fh.read()
    except OSError:
        return ("", 404)
    resp = Response(blob, mimetype=content_type, direct_passthrough=True)
    if encoded:
        resp.headers["Content-Encoding"] = "gzip"
    resp.headers["Content-Length"] = str(len(blob))
    # ‏الملفات دي مربوطة بنسخة المكتبة ومابتتغيّرش، فكاش سنة. ده اللي
    # بيخلّي أول قراءة بس هي اللي بتنزّل.
    resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    resp.headers["Vary"] = "Accept-Encoding"
    return resp


# ‏نسخة الكود اللي شغالة فعلاً. Render بيحط الكوميت في RENDER_GIT_COMMIT،
# ولو مش موجود بنقراه من .git محلياً. السبب إن مافيش طريقة تعرف بيها إن
# النشر خلص غير إنك تفتح صفحة وتشوف الرقم -- وده بيوفّر تخمين "هو نشر ولا لأ".
def running_commit():
    sha = (os.environ.get("RENDER_GIT_COMMIT")
           or os.environ.get("GIT_COMMIT") or "").strip()
    if not sha:
        try:
            head = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                ".git", "HEAD")
            with open(head, encoding="utf-8") as fh:
                ref = fh.read().strip()
            if ref.startswith("ref: "):
                with open(os.path.join(os.path.dirname(head), ref[5:]),
                          encoding="utf-8") as fh:
                    sha = fh.read().strip()
            else:
                sha = ref
        except Exception:
            sha = ""
    return sha[:7] or "unknown"


@app.route("/health")
def health():
    """نقطة خفيفة لخدمات الـ ping — بتمنع Render من تنييم الموقع.

    ‏**مابتلمسش قاعدة البيانات**، وده مش تفصيلة -- ده اللي وقّع الموقع
    مرة. الحكاية:

    ‏الصفحة دي اتعملت للـping: حاجة خارجية بتضربها كل ١٠ دقايق عشان
    Render مايناماش (التفاصيل في docs/keep-awake.md، ومكتوب فيه بالنص
    إنها "مش بتفتح الداتابيز"). وبعدين اتضاف لها فحص للقاعدة عشان
    تفرّق بين "التطبيق واقع" و"القاعدة واقعة" -- فكرة سليمة، في المكان
    الغلط.

    ‏النتيجة: القاعدة على Neon بتنيّم نفسها بعد ٥ دقايق سكون، والـping
    بيصحّيها كل ١٠ دقايق. يعني فضلت صاحية نص الوقت ليل ونهار، وخلّصت
    حصة الحساب الشهرية (١١٠ CU-hrs في عشرين يوم) والمشروع **اتوقف**.
    الموقع رد "مش قادر يوصل لقاعدة البيانات" والسبب كان الـping بتاعنا.

    ‏ففحص القاعدة بقى تحت الطلب: /health?db=1 -- الدكتور بيفتحه لما
    يحتاج، والـping بيعدّي من غير ما يلمس حاجة.
    """
    want_db = str(request.args.get("db", "")).strip().lower() in ("1", "true", "yes")
    out = {"ok": True,
           "commit": running_commit(),
           "branch": (os.environ.get("RENDER_GIT_BRANCH") or "").strip() or None,
           "time": datetime.now().isoformat(timespec="seconds")}
    if want_db:
        # ‏جوه try: الصفحة دي لازم ترد حتى لو القاعدة واقعة -- دي الحاجة
        # الوحيدة اللي تفرّق لك بين "التطبيق واقع" و"القاعدة واقعة".
        try:
            # ‏استعلامين ورا بعض: الأول فيه صحيان Neon (بينام بعد ٥ دقايق)
            # وفتح الاتصال، والتاني رحلة واحدة بين السيرفر والقاعدة. لوحة
            # التحكم ٢٦ استعلام ورا بعض، فالرقم التاني × ٢٦ = استنى الصفحة.
            # من غيرهم مكانش فيه طريقة تعرف الوقت بيروح فين على الموقع الحقيقي.
            from time import perf_counter as _perf
            ms = {}
            for key in ("first", "second"):
                t0 = _perf()
                db_row("SELECT 1 AS ok")
                ms[key] = round((_perf() - t0) * 1000, 1)
            out["db"] = "ok"
            out["db_ms"] = ms
        except Exception as e:
            out["db"] = "down: %s" % type(e).__name__
            out["ok"] = False
    else:
        out["db"] = "not checked (open /health?db=1)"
    resp = jsonify(out)
    # ‏الصفحة دي بيتفتح عشان **الحالة دلوقتي**: نزل النشر؟ القاعدة رجعت؟
    # من غير السطر ده المتصفح بيعرض نسخة مخزّنة، فالدكتور بيبص على وقت
    # وcommit قديمين ويفتكرهم الحاليين -- وده أسوأ من إنها ماتفتحش.
    resp.headers["Cache-Control"] = "no-store"
    return resp, 200

_STATIC_GZ = {}


@app.after_request
def speed_headers(resp):
    """① كاش طويل للملفات الثابتة  ② ضغط gzip للصفحات (بيوفر ~80% من الحجم)"""
    try:
        # كاش الملفات الثابتة أسبوع — ما عدا service worker لازم يفضل طازة
        if request.path.startswith("/static"):
            if request.path.endswith("sw.js"):
                resp.headers["Cache-Control"] = "no-cache"
            else:
                resp.headers["Cache-Control"] = "public, max-age=604800"
        # ‏الملفات الثابتة (JS/CSS) كانت بتعدّي من غير ضغط: send_file بيبعتها
        # direct_passthrough، والشرط اللي تحت كان بيرجّعها زي ما هي -- فمكتبة
        # الـ3D في الصفحة الرئيسية كانت بتنزل ١.٢٧ ميجا كاملة على الموبايل.
        # المضغوط بيتحفظ في الذاكرة لحد ما الملف يتغيّر (ETag).
        if (resp.direct_passthrough and resp.status_code == 200
                and request.path.startswith("/static/")
                and request.path.endswith((".js", ".css", ".svg", ".json"))
                and "gzip" in (request.headers.get("Accept-Encoding") or "").lower()
                and "Content-Encoding" not in resp.headers):
            key = (request.path, resp.headers.get("ETag"))
            gz = _STATIC_GZ.get(key)
            if gz is None:
                resp.direct_passthrough = False
                gz = _gzip.compress(resp.get_data(), 6)
                if len(_STATIC_GZ) > 64:
                    _STATIC_GZ.clear()
                _STATIC_GZ[key] = gz
            resp.direct_passthrough = False
            resp.set_data(gz)
            resp.headers["Content-Encoding"] = "gzip"
            resp.headers["Content-Length"] = str(len(gz))
            resp.headers["Vary"] = "Accept-Encoding"
            return resp
        # ضغط gzip للردود النصية
        if (resp.direct_passthrough
                or not (200 <= resp.status_code < 300)
                or "gzip" not in (request.headers.get("Accept-Encoding") or "").lower()
                or "Content-Encoding" in resp.headers):
            return resp
        ct = resp.content_type or ""
        if not any(t in ct for t in ("text/html", "text/css", "text/plain",
                                     "application/json", "application/javascript", "text/javascript", "image/svg")):
            return resp
        data = resp.get_data()
        if len(data) < 500:
            return resp
        gz = _gzip.compress(data, 6)
        if len(gz) < len(data):
            resp.set_data(gz)
            resp.headers["Content-Encoding"] = "gzip"
            resp.headers["Content-Length"] = str(len(gz))
            resp.headers["Vary"] = "Accept-Encoding"
    except Exception as _e:
        print(f"speed headers error: {_e}")
    return resp


# ═══════════════════════════════════════════════
# SECURITY HEADERS
# ═══════════════════════════════════════════════
# The allowlist below is derived from what the templates actually load. If you
# add a CDN, a font host or an image source, add it here or the browser will
# block it.
#
# 'unsafe-inline' is present for script-src because the pages are built around
# inline <script> blocks and onclick handlers; removing it means refactoring
# every template first. It is still worth shipping: the other directives close
# off framing, plugin embedding, base-tag hijacking and form exfiltration, and
# they narrow which hosts can serve script at all.
CSP = "; ".join([
    "default-src 'self'",
    # cdnjs -> Font Awesome, jsdelivr -> Chart.js
    # ‏'wasm-unsafe-eval' لمحرّك قراءة الورقة: المتصفح بيرفض يشغّل WebAssembly
    # من غيرها. بتسمح بترجمة wasm بس -- مش eval للجافاسكربت.
    "script-src 'self' 'unsafe-inline' 'wasm-unsafe-eval' https://cdnjs.cloudflare.com https://cdn.jsdelivr.net",
    "worker-src 'self' blob:",      # ‏محرّك القراءة بيشتغل في worker
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://cdnjs.cloudflare.com",
    "font-src 'self' https://fonts.gstatic.com https://cdnjs.cloudflare.com data:",
    # unsplash -> knowledge-hub article images
    "img-src 'self' data: blob: https://images.unsplash.com",
    # openfoodfacts -> the analyzer's barcode lookup
    "connect-src 'self' https://world.openfoodfacts.org",
    "frame-src https://www.youtube.com https://www.youtube-nocookie.com",
    "frame-ancestors 'none'",       # nobody may frame us -- clickjacking
    "base-uri 'self'",              # no injected <base> to hijack relative URLs
    "form-action 'self'",           # forms cannot post to another origin
    "object-src 'none'",            # no plugins
])


@app.after_request
def security_headers(resp):
    try:
        resp.headers.setdefault("Content-Security-Policy", CSP)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        resp.headers.setdefault(
            "Permissions-Policy",
            "geolocation=(), microphone=(), camera=(), payment=()")
        # only meaningful over TLS, and Render terminates TLS for us
        if request.is_secure or request.headers.get("X-Forwarded-Proto") == "https":
            resp.headers.setdefault(
                "Strict-Transport-Security",
                "max-age=31536000; includeSubDomains")
    except Exception as _e:
        print(f"security headers error: {_e}")
    return resp


from meal_database import (
    get_meal_pool, get_snacks_for_goal, filter_by_conditions,
    get_diet_plan_info, DIET_PLAN_TYPES,
    WEIGHT_LOSS, MUSCLE_GAIN, BULKING, MAINTENANCE,
    get_nutrient_boost_notes, translate_boost_note
)
from meal_i18n import translate_meal, translate_guidance
import food_data

# دمج الوجبات الإضافية (ملف meal_extra) لو موجود — بيزوّد التنوّع من غير ما يلمس meal_database
try:
    import meal_extra
    meal_extra.apply()
except Exception as _e:
    print(f"meal_extra apply error: {_e}")

# ‏الأسماء العامة في المكتبة بأسماء جدول الأكل، وأرقام الوجبة من أكلها
# (meal_canon.py). بعد meal_extra عشان الوجبات الإضافية تتكتب هي كمان.
import meal_canon
meal_canon.apply()

# ═══════════════════════════════════════════════
# INGREDIENTS DATABASE (Food Analyzer)
# ═══════════════════════════════════════════════
try:
    from ingredients_db import INGREDIENTS, CATEGORIES, TOTAL_INGREDIENTS, get_categories
    INGREDIENTS_AVAILABLE = True
except ImportError:
    INGREDIENTS_AVAILABLE = False
    INGREDIENTS = {}
    CATEGORIES = {}
    TOTAL_INGREDIENTS = 0
    def get_categories(): return []

# ═══════════════════════════════════════════════
# PAYMENTS MODULE (Stripe Integration)
# ═══════════════════════════════════════════════
from payments import (
    PRICING, create_checkout_session, verify_webhook,
    handle_checkout_completed, handle_invoice_paid,
    handle_subscription_updated, handle_subscription_canceled,
    has_active_access, get_user_access_info,
    cancel_user_subscription, detect_currency,
    get_supported_currencies, STRIPE_PUBLIC_KEY,
    send_renewal_reminders, build_admin_analytics
)

# ═══════════════════════════════════════════════
# DEVELOPER API PLATFORM (منتج SaaS منفصل - اشتراك شهري لمطورين تانيين)
# ═══════════════════════════════════════════════
from api_platform import (
    ensure_api_table, API_TIERS, make_require_api_key,
    get_or_create_api_key, regenerate_api_key, get_usage_info,
    create_api_checkout_session, handle_api_checkout_completed,
    handle_api_invoice_paid, handle_api_subscription_updated,
    handle_api_subscription_canceled,
)

# ═══════════════════════════════════════════════
# NOTIFICATIONS MODULE (إشعارات الأدمن)
# ═══════════════════════════════════════════════
from notifications import (
    add_notification, get_unread_count, get_all_notifications,
    mark_all_read, mark_read, get_type_meta,
    ensure_table as ensure_notif_table,
    send_plan_pdf_email
)

# ═══════════════════════════════════════════════
# PUSH NOTIFICATIONS (إشعارات الموبايل - Web Push)
# ═══════════════════════════════════════════════
from push import push_bp, push_to_staff, push_to_user
app.register_blueprint(push_bp)

# نلفّ add_notification عشان كل إشعار يتبعت كمان كـ Push للموبايل
_base_add_notification = add_notification
def add_notification(db_run, type_, title, message, link=None, related_user_id=None):
    _base_add_notification(db_run, type_, title, message, link=link, related_user_id=related_user_id)
    try:
        push_to_staff(title, message, link or "/admin/notifications")
    except Exception as _e:
        print(f"push send error: {_e}")

DATABASE_URL = os.environ.get("DATABASE_URL")

# ═══ من غير DATABASE_URL بنقع على SQLite في /tmp ═══
# على Render، /tmp بيتمسح مع كل restart. يعني الموقع يفضل "شغال"، يقبل عملاء
# جدد وخطط جديدة، وكل ده يروح مع أول إعادة تشغيل من غير ولا رسالة خطأ.
# فشل واضح وصريح أحسن ألف مرة من ضياع صامت للبيانات.
if IS_PRODUCTION and not DATABASE_URL:
    raise RuntimeError(
        "DATABASE_URL is not set while running in production. Refusing to start: "
        "the app would fall back to SQLite in /tmp, which Render wipes on every "
        "restart, and every client and plan written would be lost without a trace. "
        "Set DATABASE_URL in the service's environment settings and redeploy."
    )

if DATABASE_URL:
    import psycopg2, psycopg2.extras, psycopg2.extensions

    # ═══ اتصال قاعدة البيانات: واحد لكل خيط، مش مخزن مشترك ═══
    #
    # ‏اللي كان قبل كده: ThreadedConnectionPool بـ٢٠ اتصال. وباظ بطريقتين
    # الاتنين ظهروا في لوج الاستضافة:
    #
    # ‏① **تسريب اتصال مع كل طلب بيتقطع.** الاستضافة بتقطع الطلب بعد ١٢٠
    #    ثانية، والقطع بيوصل كـSystemExit -- وده BaseException مش
    #    Exception، فـ"except Exception" مابيشوفهوش والاتصال مايرجعش
    #    للمخزن. مقيس: كل قطع بيزوّد اتصال مستخدم ومايرجّعوش (١، ٢، ٣...).
    #    بعد ٢٠ قطع المخزن يخلص وكل طلب بعد كده يفشل.
    #
    # ‏② **قفل مهجور.** لو القطع جه وخيط ماسك قفل المخزن، القفل مايتفتحش
    #    تاني، وكل الخيوط تستنى عليه للأبد. ده اللي كان في اللوج:
    #    "psycopg2/pool.py in getconn -> self._lock.acquire()" والعامل
    #    واقف، لحد ما الاستضافة قتلته بـSIGKILL.
    #
    # ‏الحل: مافيش مخزن ولا قفل مشترك. كل خيط له اتصاله، ولو باظ بيتقفل
    # ويتفتح واحد جديد. الخيط اللي بيموت بياخد اتصاله لوحده معاه.
    #
    # ‏وحاجة تالتة: statement_timeout. من غيرها الاستعلام يقدر يستنى ١٢٠
    # ثانية كاملة لحد ما الاستضافة تقتل العامل. بيها بيرجع غلطة بعد ٢٠
    # ثانية والموقع يفضل واقف.
    CONNECT_TIMEOUT = int(os.environ.get("DB_CONNECT_TIMEOUT", "10"))
    STATEMENT_TIMEOUT_MS = int(os.environ.get("DB_STATEMENT_TIMEOUT_MS", "20000"))

    _db_local = threading.local()

    def _new_conn():
        # ‏**ممنوع** يتحط هنا options="-c statement_timeout=..." ولا أي
        # startup parameter تانية. قاعدة البيانات بتتوصّل من خلال pooler
        # (Neon/PgBouncer)، والبولر بيرفض الاتصال من أصله:
        #
        #     FATAL: unsupported startup parameter in options: statement_timeout
        #
        # ‏وده فشّل نشر كامل: التطبيق مقدرش يفتح ولا اتصال ومات وقت
        # التشغيل. وماظهرش عندي لأني كنت بجرّب على Postgres مباشر.
        # الحد بيتحط مع كل استعلام (شوف _with_timeout) -- ده بيشتغل على
        # أي بولر لأنه SQL عادي جوّه المعاملة، مش بارامتر فتح اتصال.
        return psycopg2.connect(
            DATABASE_URL,
            connect_timeout=CONNECT_TIMEOUT,
            # ‏الاستضافة بتقفل الاتصالات الساكنة من غير ما تقول، فبنخلي
            # النظام يسأل عليها -- بدل ما أول طلب بعد سكون يلاقي اتصال ميّت.
            keepalives=1, keepalives_idle=30,
            keepalives_interval=10, keepalives_count=3,
        )

    def _with_timeout(sql):
        """‏يلزق حد وقت الاستعلام قبله، في نفس النداء.

        ‏psycopg2 بيركّب البارامترات في النص وبيبعت النص كله مرة واحدة،
        فالجملتين بيمشوا في رحلة واحدة ومافيش تأخير زيادة. والنتيجة
        اللي بترجع هي نتيجة آخر جملة، يعني الاستعلام نفسه.

        ‏SET LOCAL مش SET: السطر جوّه المعاملة، فمابيتسرّبش لاتصال تاني
        على البولر -- البولر بيوزّع نفس اتصال السيرفر على عملاء كتير.
        """
        if STATEMENT_TIMEOUT_MS <= 0:
            return sql
        return "SET LOCAL statement_timeout = %d; %s" % (STATEMENT_TIMEOUT_MS, sql)

    def _drop_conn():
        conn = getattr(_db_local, "conn", None)
        _db_local.conn = None
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass

    def _pool_exec(sql, params, fetch):
        """ينفّذ الاستعلام على اتصال الخيط، ولو الاتصال باظ يفتح واحد جديد."""
        last_err = None
        for attempt in range(2):
            conn = getattr(_db_local, "conn", None)
            if conn is None or conn.closed:
                try:
                    conn = _db_local.conn = _new_conn()
                except psycopg2.OperationalError as e:
                    last_err = e
                    _db_local.conn = None
                    continue
            try:
                with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                    cur.execute(_with_timeout(sql), params)
                    if fetch == "one":
                        result = cur.fetchone()
                    elif fetch == "all":
                        result = cur.fetchall()
                    else:
                        result = None
                conn.commit()
                return result
            except psycopg2.extensions.QueryCanceledError:
                # ‏الاستعلام عدّى الحد. إعادته مش هتنجح، وبتضاعف الاستنى --
                # فبنرجع الغلطة على طول. (بترث من OperationalError، فلازم
                # تتمسك قبلها.)
                _drop_conn()
                raise
            except (psycopg2.OperationalError, psycopg2.InterfaceError) as e:
                last_err = e
                _drop_conn()
            except BaseException:
                # ‏**BaseException مقصودة**، مش Exception. القطع من
                # الاستضافة بيجي كـSystemExit، وهو مش Exception -- وده
                # بالظبط اللي كان بيسرّب الاتصالات لحد ما الموقع يقف.
                try:
                    conn.rollback()
                except BaseException:
                    _drop_conn()
                raise
        raise last_err

    def db_row(sql, params=()):
        return _pool_exec(sql.replace("?", "%s"), params, "one")
    def db_rows(sql, params=()):
        return _pool_exec(sql.replace("?", "%s"), params, "all")
    def db_run(sql, params=(), commit=True):
        _pool_exec(sql.replace("?", "%s"), params, None)
else:
    import sqlite3
    # قابل للتغيير عشان التستات تشتغل كل واحدة على قاعدة لوحدها بدل ما
    # يدوسوا على بعض. البرودكشن بيرفض يشتغل على sqlite أصلاً (شوف فوق).
    DB = os.environ.get("NUTRAX_DB", "/tmp/nutrax.db")
    def _dict_factory(cursor, row):
        return {col[0]: row[i] for i, col in enumerate(cursor.description)}
    def get_db():
        conn = sqlite3.connect(DB); conn.row_factory = _dict_factory; return conn
    def db_row(sql, params=()):
        conn = get_db(); r = conn.execute(sql, params).fetchone(); conn.close(); return r
    def db_rows(sql, params=()):
        conn = get_db(); r = conn.execute(sql, params).fetchall(); conn.close(); return r
    def db_run(sql, params=(), commit=True):
        # ‏finally مقصودة. إدراج بيترفض (قيد UNIQUE على موعد محجوز مثلاً)
        # كان بيرمي الغلطة قبل close()، فالاتصال يفضل مفتوح وماسك قفل
        # الكتابة لحد ما البايثون يلمّه -- وكل كتابة بعده ترجع
        # "database is locked". ظهرت مع اختبارات الحجز المزدوج.
        conn = get_db()
        try:
            conn.execute(sql, params)
            if commit: conn.commit()
        finally:
            conn.close()

# ═══ المستخدم بيتجاب مرة واحدة في الطلب ═══
# ‏كل صفحة كانت بتقرا نفس صف المستخدم ٣-٤ مرات: login_required، وفحص
# الاستبيان، والصفحة نفسها، وinject_globals. على Neon كل مرة رحلة شبكة.
# ‏الكاش في flask.g بس -- يعني جوّه الطلب الواحد، وبيتمسح لوحده لما الطلب
# يخلص. ولفّات الخلفية (التذكيرات) مالهاش طلب، فبتقرا من القاعدة كل مرة.
# ‏أي كتابة على جدول users بتمسحه، فالصفحة اللي بتعدّل الاسم وبعدين
# تعرضه بتشوف الجديد.
_raw_db_run = db_run


def _forget_users():
    from flask import g, has_request_context
    if has_request_context():
        g.pop("_nx_users", None)


def db_run(sql, params=(), commit=True):
    try:
        return _raw_db_run(sql, params, commit)
    finally:
        if "users" in sql.lower():
            _forget_users()

from werkzeug.security import generate_password_hash, check_password_hash

def hp(p):
    """تشفير الباسورد بطريقة آمنة (scrypt/pbkdf2 مع salt)"""
    return generate_password_hash(p)

def _legacy_hp(p):
    """الطريقة القديمة (SHA-256 بدون salt) — للتوافق مع الحسابات القديمة فقط"""
    return hashlib.sha256(p.encode()).hexdigest()

def verify_password(stored_hash, pw):
    """يتحقق من الباسورد: يجرب الطريقة الآمنة أولاً، ثم القديمة للحسابات المسجلة قبل التحديث"""
    if not stored_hash:
        return False
    try:
        if check_password_hash(stored_hash, pw):
            return True
    except Exception:
        pass
    # هاش قديم؟ (64 حرف hex = SHA-256)
    if len(stored_hash) == 64 and stored_hash == _legacy_hp(pw):
        return True
    return False

@app.template_global('t')
def t(ar, en):
    """ترجمة سريعة داخل القوالب: {{ t('عربي', 'English') }} — بتقرأ اللغة من الجلسة مباشرة."""
    try:
        return ar if session.get("lang", "ar") == "ar" else en
    except Exception:
        return ar

def log_error(where, exc, critical=False):
    """Record a caught exception instead of losing it.

    app.py catches a lot, and most of those handlers are correct fallbacks.
    The dangerous ones are where a failure changes what a patient is served or
    whether their data is saved -- those go through here so the failure shows
    up in the Render logs instead of running wrong in silence. Grep for
    NUTRAX-ERROR (or NUTRAX-CRITICAL) to find them.
    """
    tag = "NUTRAX-CRITICAL" if critical else "NUTRAX-ERROR"
    print(f"[{tag}] {where}: {type(exc).__name__}: {exc}", flush=True)


def cur_lang():
    """The session language, or Arabic outside a request (background threads)."""
    try:
        return session.get("lang", "ar")
    except Exception:
        return "ar"


# The medical conditions the plan forms offer. The Arabic side is what gets
# stored (and what UNSAFE_FOODS / filter_by_conditions match against), so these
# are display-only translations.
ENGLISH_CONDITIONS = {
    "قولون عصبي": "IBS",
    "سكري النوع الثاني": "Type 2 Diabetes",
    "سكري النوع الاول": "Type 1 Diabetes",
    "سكري": "Diabetes",
    "ضغط الدم المرتفع": "High Blood Pressure",
    "ضغط": "High Blood Pressure",
    "امراض القلب": "Heart Disease",
    "الفشل الكلوي المزمن": "Chronic Kidney Failure",
    "مرض الكلى المزمن - مرحلة 1-2": "CKD stage 1-2",
    "مرض الكلى المزمن - مرحلة 3-5 (قبل الغسيل)": "CKD stage 3-5 (pre-dialysis)",
    "غسيل كلوي": "On dialysis",
    "الحمل": "Pregnancy",
    "الرضاعة الطبيعية": "Breastfeeding",
    "السمنة": "Obesity",
    "G6PD": "G6PD",
    "ثلاسيميا": "Thalassemia",
    "نقص الحديد": "Iron Deficiency",
    "نقص فيتامين D3": "Vitamin D3 Deficiency",
    "حرق بطيء": "Slow Metabolism",
    "امساك مزمن": "Chronic Constipation",
    "حساسية اللاكتوز": "Lactose Intolerance",
    "الداء الزلاقي": "Celiac Disease",
    "الكبد الدهني": "Fatty Liver",
    "ويجوفي / أوزمبيك (سيماجلوتايد)": "Wegovy / Ozempic (semaglutide)",
    "مونجارو / زيباوند (تيرزيباتايد)": "Mounjaro / Zepbound (tirzepatide)",
    "ساكسيندا (ليراجلوتايد)": "Saxenda (liraglutide)",
    "تليف الكبد": "Cirrhosis",
    "فيروس الكبد بي": "Hepatitis B",
    "فيروس الكبد سي": "Hepatitis C",
    "حصوات المرارة": "Gallstones",
    "التهاب الأمعاء": "IBD (Crohn's/Colitis)",
    "حرقة المعدة (GERD)": "Acid Reflux (GERD)",
    "تكيس المبايض (PCOS/PMOS)": "PCOS / PMOS",
    "مضادات تخثر الدم (وارفارين)": "Blood thinners (warfarin)",
    "جرثومة المعدة (H. pylori)": "H. pylori",
    "فرط نمو بكتيريا الأمعاء (SIBO)": "SIBO",
    "الإسهال": "Diarrhoea",
    "الصدفية": "Psoriasis",
    "الذئبة الحمراء": "Lupus (SLE)",
    "التهاب المفاصل الروماتويدي": "Rheumatoid arthritis",
    "بعد استئصال المرارة": "After gallbladder removal",
    "بعد عمليات التكميم": "After sleeve surgery",
    "بطانة الرحم المهاجرة": "Endometriosis",
    "انقطاع النفس النومي": "Sleep apnoea",
    "الربو": "Asthma",
    "الوذمة الشحمية": "Lipoedema",
    "التصلب اللويحي المتعدد": "Multiple sclerosis",
    "متلازمة شوغرن": "Sjogren's syndrome",
    "النقرس": "Gout",
    "قصور الغدة الدرقية": "Hypothyroidism",
    "نشاط الغدة الدرقية": "Hyperthyroidism",
    "ارتفاع الكوليسترول": "High cholesterol",
    "اضطراب في الأكل": "Eating Disorder",
    "هشاشة العظام": "Osteoporosis",
    "الوقاية من السرطان": "Cancer Risk Reduction",
}


# ‏قوايم الرياضات وأحجام التمرين: ثوابت، مش بيانات طلب.
#
# ‏اتبعتوا الأول من راوت /generate لوحده، فأي حد تاني يعرض نفس القالب
# (اختبار، أو راوت جديد) كان بيقع على UndefinedError جوه الـfor. ودي
# غلطة بتتكرر كل ما خانة تتضاف. فبقوا globals للقالب: القالب
# مابيعتمدش على اللي ناداه.
try:
    import sports_nutrition as _sn_lists
    app.jinja_env.globals.setdefault("sports", _sn_lists.SPORTS)
    app.jinja_env.globals.setdefault("training_loads", _sn_lists.LOAD_LABELS)
except Exception:          # ‏القوايم إضافة، مش شرط لقيام التطبيق
    app.jinja_env.globals.setdefault("sports", {})
    app.jinja_env.globals.setdefault("training_loads", {})


def _day_calc_global(day, plan_info=None):
    import plan_engine
    return plan_engine.day_calc(day, plan_info)


app.jinja_env.globals["day_calc"] = _day_calc_global


@app.template_filter('cond_en')
def cond_en_filter(name):
    """A stored condition name, in the reader's language."""
    if cur_lang() == "ar":
        return name
    return ENGLISH_CONDITIONS.get((name or "").strip(), name)


@app.template_filter('culture_en')
def culture_en_filter(name):
    """A stored cuisine name, in the reader's language."""
    if cur_lang() == "ar":
        return name
    return _CULTURE_EN.get((name or "").strip(), name)


ENGLISH_DAYS = {
    "الاحد": "Sunday", "الأحد": "Sunday", "الاثنين": "Monday",
    "الثلاثاء": "Tuesday", "الاربعاء": "Wednesday", "الأربعاء": "Wednesday",
    "الخميس": "Thursday", "الجمعة": "Friday", "السبت": "Saturday",
}
# أيام النظام الكيميائي مسمّاة بتصنيفها ("يوم الفاكهة") مش بأسماء الأسبوع،
# والفلتر ده جدول بحث بيرجع العربي لو ملقاش الاسم -- فلو مش مسجّلة هنا كانت
# هتظهر عربي في الوضع الإنجليزي. متولّدة من CHEMICAL_DAYS عشان الأسماء
# ما تتكتبش في مكانين.
try:
    from chemical_diet import CHEMICAL_DAYS as _CHEMICAL_DAYS
    ENGLISH_DAYS.update({d["name"]: d["name_en"] for d in _CHEMICAL_DAYS})
except Exception as _e:
    print(f"chemical day names error: {_e}")
# stored values are Arabic; these render them in English where needed
_CULTURE_EN = {
    "مصري": "Egyptian", "خليجي": "Gulf", "شامي": "Levantine",
    "مغربي": "Moroccan", "عالمي": "International",
}
_GENDER_EN = {
    "ذكر": "Male", "أنثى": "Female", "انثى": "Female",
    "male": "Male", "female": "Female",
}


@app.template_filter('meal_en')
def meal_en(text):
    """Render a stored meal string in the session language.

    Meals are stored in Arabic on purpose -- filter_by_conditions matches
    Arabic substrings against UNSAFE_FOODS, so the stored text has to stay
    Arabic for the safety filtering to work. Translation happens here, on the
    way to the page.
    """
    from food_suggest import hide_ref, name_bare, no_emoji
    try:
        if session.get("lang", "ar") == "ar":
            return no_emoji(hide_ref(text))
        return no_emoji(hide_ref(translate_meal(name_bare(text))))
    except Exception:
        return no_emoji(hide_ref(text))


_UNIT_EN = {"جم": "g", "جرام": "g", "مل": "ml", "ملعقة": "tbsp", "ملاعق": "tbsp",
            "كوب": "cup", "كوباية": "cup"}


@app.template_global('nx_ref_names')
def nx_ref_names():
    """clean name -> stored name (with its "(USDA n)" key) for the named USDA choices, so the edit boxes can hide the key
    and put it back on save. Display helper only; the stored text and the calculation are unchanged."""
    import food_suggest as _fs
    return {clean: full for full, clean in _fs._ref_names()}


@app.template_global('nx_bare_names')
def nx_bare_names():
    from food_suggest import EMOJI_NAMES
    return EMOJI_NAMES


@app.template_global('meal_items')
def meal_items(text):
    """أصناف الوجبة اللي ليها كمية، بأسمائها بلغة المستخدم -- لزراير − / +.

    ‏هنا مش في routes_plans: صفحة المعاينة بتتعرض كمان من غير الـblueprint
    (اختبارات النظام الكيميائي بتعرضها على core لوحده)، والقالب اللي بينادي
    دالة مش متسجّلة بيقع كله مش الزرار بس.
    """
    import portion_scale
    items = portion_scale.meal_items(text)
    ar = session.get("lang", "ar") == "ar"
    for item in items:
        item["name_label"] = meal_en(item["name"])
        unit = item["unit"] if ar else _UNIT_EN.get(item["unit"], item["unit"])
        # ‏الوزن لازق في الرقم زي ما مكتوب في الوجبة ("60جم")، والملعقة بمسافة
        joint = "" if unit in ("جم", "جرام", "مل", "g", "ml", "") else " "
        item["qty_label"] = ("" if item["qty"] is None
                             else "%s%s%s" % (item["qty"], joint, unit))
        item["unit_label"] = unit
        if ar:
            from measures import measure_for
            item["measure"] = measure_for(item["text"])
        else:
            item["measure"] = ""
    return items


@app.template_filter('day_en')
def day_en(name):
    """Weekday names come out of the generator in Arabic."""
    try:
        if session.get("lang", "ar") == "ar":
            return name
        return ENGLISH_DAYS.get((name or "").strip(), name)
    except Exception:
        return name


@app.template_filter('from_json')
def from_json_filter(s):
    if not s: return {}
    try: return json.loads(s)
    except: return {}
@app.template_filter('num')
def num_filter(v, places=1):
    """يشيل الأصفار الزايدة: 110.0 -> 110، و 7.60 -> 7.6.

    قيم الأصناف مخزّنة float، فمن غيره الجدول بيبان "110.0 سعرة"."""
    try:
        f = round(float(v), places)
    except (TypeError, ValueError):
        return v
    return int(f) if f == int(f) else f
@app.template_filter('meal_sheet')
def meal_sheet(text):
    """الوجبة زي ما بتتكتب على ورقة العميل: بلغته، وجنب كل صنف مكياله.

    ‏صاحب المشروع: "عايز كل حاجة في الجدول تتكتب قد إيه جنبها بمكيال".
    العميل مش معاه ميزان. والمكيال بيتضاف هنا وقت العرض بس -- النص
    المتخزّن مابيتلمسش، وإلا أي تعديل بعده هيلاقي "(≈ كوب)" جوه الوجبة.
    ‏بالعربي بس: المكاييل مكتوبة عربي، وجملة عربي وسط ورقة إنجليزي أسوأ
    من مفيش.
    """
    if session.get("lang", "ar") != "ar":
        return meal_en(text)
    try:
        from measures import annotate
        from food_suggest import hide_ref, no_emoji
        return no_emoji(hide_ref(annotate(text or "")))
    except Exception:
        return text


@app.template_filter('no_emoji')
def no_emoji_filter(s):
    from food_suggest import no_emoji
    return no_emoji(s)


@app.template_filter('measures')
def measures_filter(s):
    try:
        from measures import annotate
        return annotate(s or "")
    except Exception:
        return s
def init_db():
    """Initialize database - safe with try/except for each table"""
    if DATABASE_URL:
        tables_pg = [
            """CREATE TABLE IF NOT EXISTS users (id SERIAL PRIMARY KEY, name TEXT, email TEXT UNIQUE, password TEXT, country TEXT, lang TEXT DEFAULT 'ar', height REAL, weight REAL, age INTEGER, gender TEXT DEFAULT 'male', goal TEXT DEFAULT 'maintain', activity REAL DEFAULT 1.55, is_admin INTEGER DEFAULT 0, role TEXT DEFAULT 'client', active INTEGER DEFAULT 1, phone TEXT, conditions TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
            """CREATE TABLE IF NOT EXISTS food_log (id SERIAL PRIMARY KEY, user_id INTEGER NOT NULL, log_date DATE NOT NULL, slug TEXT NOT NULL, food_name TEXT NOT NULL, grams INTEGER NOT NULL, cal INTEGER NOT NULL, p REAL, c REAL, f REAL, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
            """CREATE TABLE IF NOT EXISTS passkeys (id SERIAL PRIMARY KEY, user_id INTEGER NOT NULL, credential_id TEXT UNIQUE NOT NULL, public_key TEXT NOT NULL, sign_count INTEGER DEFAULT 0, label TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, last_used_at TIMESTAMP)""",
            """CREATE TABLE IF NOT EXISTS email_codes (id SERIAL PRIMARY KEY, email TEXT NOT NULL, purpose TEXT NOT NULL, code_hash TEXT NOT NULL, expires_at TIMESTAMP NOT NULL, attempts INTEGER DEFAULT 0, used INTEGER DEFAULT 0, created_at TIMESTAMP NOT NULL)""",
            """CREATE TABLE IF NOT EXISTS weight_log (id SERIAL PRIMARY KEY, user_id INTEGER, weight REAL, logged_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
            """CREATE TABLE IF NOT EXISTS saved_plans (id SERIAL PRIMARY KEY, user_id INTEGER, name TEXT, plan_data TEXT, plan_type TEXT DEFAULT 'personal', created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
            """CREATE TABLE IF NOT EXISTS patients (id SERIAL PRIMARY KEY, user_id INTEGER, name TEXT, age INTEGER, gender TEXT, height REAL, weight REAL, fat_pct REAL, bmi REAL, tdee INTEGER, goal_cal INTEGER, conditions TEXT, notes TEXT, status TEXT DEFAULT 'draft', created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
            """CREATE TABLE IF NOT EXISTS plan_requests (id SERIAL PRIMARY KEY, client_id INTEGER, client_name TEXT, status TEXT DEFAULT 'pending', request_data TEXT, plan_data TEXT, notes TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
            """CREATE TABLE IF NOT EXISTS plan_visits (id SERIAL PRIMARY KEY, user_id INTEGER, client_key TEXT, client_name TEXT, phone TEXT, visit_no INTEGER DEFAULT 1, age INTEGER, gender TEXT, height REAL, weight REAL, fat_pct REAL, bmi REAL, activity REAL, tdee INTEGER, goal_cal INTEGER, goal_type TEXT, diet_plan_type TEXT, conditions TEXT, visit_notes TEXT, plan_json TEXT, saved_plan_id INTEGER, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
            """CREATE TABLE IF NOT EXISTS plan_links (id SERIAL PRIMARY KEY, token TEXT UNIQUE, user_id INTEGER, client_name TEXT, plan_json TEXT, data_json TEXT, views INTEGER DEFAULT 0, revoked INTEGER DEFAULT 0, expires_at TIMESTAMP, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
            """CREATE TABLE IF NOT EXISTS messages (id SERIAL PRIMARY KEY, sender_id INTEGER, receiver_id INTEGER, message TEXT, is_read INTEGER DEFAULT 0, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
            """CREATE TABLE IF NOT EXISTS blocked_users (id SERIAL PRIMARY KEY, email TEXT UNIQUE, blocked_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, reason TEXT)""",
            """CREATE TABLE IF NOT EXISTS subscriptions (id SERIAL PRIMARY KEY, user_id INTEGER NOT NULL, stripe_customer_id TEXT, stripe_subscription_id TEXT, plan_key TEXT, status TEXT DEFAULT 'pending', currency TEXT DEFAULT 'USD', amount INTEGER DEFAULT 0, current_period_start TIMESTAMP, current_period_end TIMESTAMP, trial_end TIMESTAMP, cancel_at TIMESTAMP, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
            """CREATE TABLE IF NOT EXISTS payments (id SERIAL PRIMARY KEY, user_id INTEGER NOT NULL, stripe_session_id TEXT UNIQUE, stripe_payment_intent_id TEXT, plan_key TEXT, status TEXT DEFAULT 'pending', currency TEXT DEFAULT 'USD', amount INTEGER DEFAULT 0, expires_at TIMESTAMP, metadata TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
            """CREATE TABLE IF NOT EXISTS meal_checks (id SERIAL PRIMARY KEY, user_id INTEGER NOT NULL, check_date DATE NOT NULL, meal_key TEXT NOT NULL, UNIQUE(user_id, check_date, meal_key))""",
            """CREATE TABLE IF NOT EXISTS meal_reminders_sent (id SERIAL PRIMARY KEY, user_id INTEGER NOT NULL, check_date DATE NOT NULL, meal_key TEXT NOT NULL, UNIQUE(user_id, check_date, meal_key))""",
            """CREATE TABLE IF NOT EXISTS weekly_summary_sent (id SERIAL PRIMARY KEY, user_id INTEGER NOT NULL, week_key TEXT NOT NULL, UNIQUE(user_id, week_key))""",
            # ‏الخطة اللي الدكتور بيشتغل عليها. كانت في كوكي الجلسة، والكوكي
            # حده ٤٠٩٣ بايت في كل المتصفحات -- وخطة التكميم ٤٧٠٧ بايت. المتصفح
            # كان بيرمي الكوكي بالهدوء، فالتوليد يلف ويرجّع للفورم من غير جدول.
            """CREATE TABLE IF NOT EXISTS plan_drafts (id TEXT PRIMARY KEY, user_id INTEGER, data_json TEXT, plan_json TEXT, updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
            # ‏الحجز (replica/architecture.md، M1). الأوقات UTC، والمبالغ بالقرش.
            # slot_key عليه UNIQUE: ده اللي بيمنع الحجز المزدوج، مش الواجهة
            # -- والسبب مكتوب في booking.py.
            """CREATE TABLE IF NOT EXISTS services (id SERIAL PRIMARY KEY, name TEXT NOT NULL, duration_min INTEGER NOT NULL, price INTEGER NOT NULL DEFAULT 0, currency TEXT NOT NULL DEFAULT 'EGP', is_online INTEGER NOT NULL DEFAULT 1, active INTEGER NOT NULL DEFAULT 1, sort_order INTEGER DEFAULT 0, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
            """CREATE TABLE IF NOT EXISTS availability (id SERIAL PRIMARY KEY, weekday INTEGER NOT NULL, start_min INTEGER NOT NULL, end_min INTEGER NOT NULL, CHECK (end_min > start_min))""",
            """CREATE TABLE IF NOT EXISTS appointments (id SERIAL PRIMARY KEY, client_id INTEGER NOT NULL, service_id INTEGER NOT NULL, start_at TIMESTAMP NOT NULL, end_at TIMESTAMP NOT NULL, status TEXT NOT NULL DEFAULT 'pending', slot_key TEXT, video_url TEXT, client_note TEXT, admin_note TEXT, price INTEGER NOT NULL DEFAULT 0, currency TEXT NOT NULL DEFAULT 'EGP', pay_status TEXT NOT NULL DEFAULT 'unpaid', pay_method TEXT, pay_ref TEXT, reminder_sent INTEGER DEFAULT 0, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, UNIQUE (slot_key))""",
            """CREATE TABLE IF NOT EXISTS booking_settings (name TEXT PRIMARY KEY, value TEXT)""",
            """CREATE TABLE IF NOT EXISTS availability_blocks (id SERIAL PRIMARY KEY, start_at TIMESTAMP NOT NULL, end_at TIMESTAMP NOT NULL, reason TEXT)""",
            # ‏متابعة العميل اليومية: المياه، ملاحظات الوجبات، التوصيات، وتقييم
            # الاستشارة. meal_notes جدول لوحده بالقصد، مش أعمدة في meal_checks:
            # "صف موجود في meal_checks" معناها "الوجبة اتاكلت" في حساب الالتزام
            # والتتابع والتذكير -- ووجبة متخطّية هناك كانت هتتحسب التزام.
            """CREATE TABLE IF NOT EXISTS water_log (id SERIAL PRIMARY KEY, user_id INTEGER NOT NULL, amount_ml INTEGER NOT NULL, logged_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
            """CREATE TABLE IF NOT EXISTS appointment_ratings (id SERIAL PRIMARY KEY, appointment_id INTEGER NOT NULL UNIQUE, score INTEGER NOT NULL CHECK (score BETWEEN 1 AND 10), comment TEXT, anonymous INTEGER DEFAULT 0, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
            """CREATE TABLE IF NOT EXISTS recommendations (id SERIAL PRIMARY KEY, client_id INTEGER NOT NULL, kind TEXT NOT NULL, body TEXT NOT NULL, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
            """CREATE TABLE IF NOT EXISTS meal_notes (id SERIAL PRIMARY KEY, user_id INTEGER NOT NULL, check_date DATE NOT NULL, meal_key TEXT NOT NULL, skipped INTEGER DEFAULT 0, comment TEXT, UNIQUE(user_id, check_date, meal_key))""",
            """CREATE TABLE IF NOT EXISTS plan_templates (id SERIAL PRIMARY KEY, user_id INTEGER NOT NULL, name TEXT NOT NULL, diet_type TEXT, goal_cal INTEGER, plan_json TEXT NOT NULL, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
        ]
        for sql in tables_pg:
            try: db_run(sql)
            except Exception as e: print(f"Table create warning: {e}")
    else:
        tables_sq = [
            """CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, email TEXT UNIQUE, password TEXT, country TEXT, lang TEXT DEFAULT 'ar', height REAL, weight REAL, age INTEGER, gender TEXT DEFAULT 'male', goal TEXT DEFAULT 'maintain', activity REAL DEFAULT 1.55, is_admin INTEGER DEFAULT 0, role TEXT DEFAULT 'client', active INTEGER DEFAULT 1, phone TEXT, conditions TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
            """CREATE TABLE IF NOT EXISTS weight_log (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, weight REAL, logged_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
            """CREATE TABLE IF NOT EXISTS saved_plans (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, name TEXT, plan_data TEXT, plan_type TEXT DEFAULT 'personal', created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
            """CREATE TABLE IF NOT EXISTS patients (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, name TEXT, age INTEGER, gender TEXT, height REAL, weight REAL, fat_pct REAL, bmi REAL, tdee INTEGER, goal_cal INTEGER, conditions TEXT, notes TEXT, status TEXT DEFAULT 'draft', created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
            """CREATE TABLE IF NOT EXISTS plan_requests (id INTEGER PRIMARY KEY AUTOINCREMENT, client_id INTEGER, client_name TEXT, status TEXT DEFAULT 'pending', request_data TEXT, plan_data TEXT, notes TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
            """CREATE TABLE IF NOT EXISTS plan_visits (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, client_key TEXT, client_name TEXT, phone TEXT, visit_no INTEGER DEFAULT 1, age INTEGER, gender TEXT, height REAL, weight REAL, fat_pct REAL, bmi REAL, activity REAL, tdee INTEGER, goal_cal INTEGER, goal_type TEXT, diet_plan_type TEXT, conditions TEXT, visit_notes TEXT, plan_json TEXT, saved_plan_id INTEGER, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
            """CREATE TABLE IF NOT EXISTS plan_links (id INTEGER PRIMARY KEY AUTOINCREMENT, token TEXT UNIQUE, user_id INTEGER, client_name TEXT, plan_json TEXT, data_json TEXT, views INTEGER DEFAULT 0, revoked INTEGER DEFAULT 0, expires_at TIMESTAMP, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
            """CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY AUTOINCREMENT, sender_id INTEGER, receiver_id INTEGER, message TEXT, is_read INTEGER DEFAULT 0, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
            """CREATE TABLE IF NOT EXISTS blocked_users (id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT UNIQUE, blocked_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, reason TEXT)""",
            """CREATE TABLE IF NOT EXISTS subscriptions (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, stripe_customer_id TEXT, stripe_subscription_id TEXT, plan_key TEXT, status TEXT DEFAULT 'pending', currency TEXT DEFAULT 'USD', amount INTEGER DEFAULT 0, current_period_start TIMESTAMP, current_period_end TIMESTAMP, trial_end TIMESTAMP, cancel_at TIMESTAMP, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
            """CREATE TABLE IF NOT EXISTS payments (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, stripe_session_id TEXT UNIQUE, stripe_payment_intent_id TEXT, plan_key TEXT, status TEXT DEFAULT 'pending', currency TEXT DEFAULT 'USD', amount INTEGER DEFAULT 0, expires_at TIMESTAMP, metadata TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
            """CREATE TABLE IF NOT EXISTS meal_checks (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, check_date DATE NOT NULL, meal_key TEXT NOT NULL, UNIQUE(user_id, check_date, meal_key))""",
            """CREATE TABLE IF NOT EXISTS meal_reminders_sent (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, check_date DATE NOT NULL, meal_key TEXT NOT NULL, UNIQUE(user_id, check_date, meal_key))""",
            """CREATE TABLE IF NOT EXISTS weekly_summary_sent (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, week_key TEXT NOT NULL, UNIQUE(user_id, week_key))""",
            """CREATE TABLE IF NOT EXISTS plan_drafts (id TEXT PRIMARY KEY, user_id INTEGER, data_json TEXT, plan_json TEXT, updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
        """CREATE TABLE IF NOT EXISTS services (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, duration_min INTEGER NOT NULL, price INTEGER NOT NULL DEFAULT 0, currency TEXT NOT NULL DEFAULT 'EGP', is_online INTEGER NOT NULL DEFAULT 1, active INTEGER NOT NULL DEFAULT 1, sort_order INTEGER DEFAULT 0, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
        """CREATE TABLE IF NOT EXISTS availability (id INTEGER PRIMARY KEY AUTOINCREMENT, weekday INTEGER NOT NULL, start_min INTEGER NOT NULL, end_min INTEGER NOT NULL, CHECK (end_min > start_min))""",
        """CREATE TABLE IF NOT EXISTS appointments (id INTEGER PRIMARY KEY AUTOINCREMENT, client_id INTEGER NOT NULL, service_id INTEGER NOT NULL, start_at TIMESTAMP NOT NULL, end_at TIMESTAMP NOT NULL, status TEXT NOT NULL DEFAULT 'pending', slot_key TEXT, video_url TEXT, client_note TEXT, admin_note TEXT, price INTEGER NOT NULL DEFAULT 0, currency TEXT NOT NULL DEFAULT 'EGP', pay_status TEXT NOT NULL DEFAULT 'unpaid', pay_method TEXT, pay_ref TEXT, reminder_sent INTEGER DEFAULT 0, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, UNIQUE (slot_key))""",
        """CREATE TABLE IF NOT EXISTS booking_settings (name TEXT PRIMARY KEY, value TEXT)""",
        """CREATE TABLE IF NOT EXISTS availability_blocks (id INTEGER PRIMARY KEY AUTOINCREMENT, start_at TIMESTAMP NOT NULL, end_at TIMESTAMP NOT NULL, reason TEXT)""",
        """CREATE TABLE IF NOT EXISTS water_log (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, amount_ml INTEGER NOT NULL, logged_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
        """CREATE TABLE IF NOT EXISTS appointment_ratings (id INTEGER PRIMARY KEY AUTOINCREMENT, appointment_id INTEGER NOT NULL UNIQUE, score INTEGER NOT NULL CHECK (score BETWEEN 1 AND 10), comment TEXT, anonymous INTEGER DEFAULT 0, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
        """CREATE TABLE IF NOT EXISTS recommendations (id INTEGER PRIMARY KEY AUTOINCREMENT, client_id INTEGER NOT NULL, kind TEXT NOT NULL, body TEXT NOT NULL, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
        """CREATE TABLE IF NOT EXISTS meal_notes (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, check_date DATE NOT NULL, meal_key TEXT NOT NULL, skipped INTEGER DEFAULT 0, comment TEXT, UNIQUE(user_id, check_date, meal_key))""",
        """CREATE TABLE IF NOT EXISTS food_log (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, log_date DATE NOT NULL, slug TEXT NOT NULL, food_name TEXT NOT NULL, grams INTEGER NOT NULL, cal INTEGER NOT NULL, p REAL, c REAL, f REAL, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
        """CREATE TABLE IF NOT EXISTS passkeys (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, credential_id TEXT UNIQUE NOT NULL, public_key TEXT NOT NULL, sign_count INTEGER DEFAULT 0, label TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, last_used_at TIMESTAMP)""",
        """CREATE TABLE IF NOT EXISTS email_codes (id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT NOT NULL, purpose TEXT NOT NULL, code_hash TEXT NOT NULL, expires_at TIMESTAMP NOT NULL, attempts INTEGER DEFAULT 0, used INTEGER DEFAULT 0, created_at TIMESTAMP NOT NULL)""",
        """CREATE TABLE IF NOT EXISTS plan_templates (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, name TEXT NOT NULL, diet_type TEXT, goal_cal INTEGER, plan_json TEXT NOT NULL, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
        ]
        for sql in tables_sq:
            try: db_run(sql)
            except Exception as e: print(f"Table create warning: {e}")

    for col_sql in [
        "ALTER TABLE users ADD COLUMN role TEXT DEFAULT 'client'",
        "ALTER TABLE users ADD COLUMN active INTEGER DEFAULT 1",
        "ALTER TABLE users ADD COLUMN phone TEXT",
        "ALTER TABLE users ADD COLUMN conditions TEXT",
        "ALTER TABLE users ADD COLUMN created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP",
        "ALTER TABLE users ADD COLUMN doctor_notes TEXT",
        "ALTER TABLE users ADD COLUMN liked_foods TEXT",
        "ALTER TABLE users ADD COLUMN disliked_foods TEXT",
        "ALTER TABLE users ADD COLUMN allergies TEXT",
        "ALTER TABLE users ADD COLUMN onboarded_at TIMESTAMP",
        "ALTER TABLE users ADD COLUMN lifestyle_data TEXT",
        "ALTER TABLE subscriptions ADD COLUMN reminder_sent INTEGER DEFAULT 0",
        "ALTER TABLE payments ADD COLUMN reminder_sent INTEGER DEFAULT 0",
        # ‏الساعة اللي المواعيد بتتعرض بيها للعميل. العملاء في مصر.
        "ALTER TABLE users ADD COLUMN timezone TEXT DEFAULT 'Africa/Cairo'",
        "ALTER TABLE users ADD COLUMN water_goal_ml INTEGER DEFAULT 2000",
        # ‏بدائل الأصناف للعميل: شغّالة لكل عميل، والأخصائي يقفلها لعميل
        # بعينه من ملفه لو حالته محتاجة التزام حرفي بالخطة.
        "ALTER TABLE users ADD COLUMN allow_swaps INTEGER DEFAULT 1",
        # ‏الإيميل متأكّد ولا لأ. الافتراضي ١ علشان كل الحسابات اللي قبل الميزة
        # تفضل تدخل زي ما هي؛ الحساب الجديد بس بيتسجّل بـ ٠ (شوف register).
        "ALTER TABLE users ADD COLUMN email_verified INTEGER DEFAULT 1",
    ]:
        try: db_run(col_sql)
        except: pass

    for idx_sql in [
        "CREATE INDEX IF NOT EXISTS idx_appt_client ON appointments (client_id, start_at)",
        "CREATE INDEX IF NOT EXISTS idx_appt_start ON appointments (start_at)",
        "CREATE INDEX IF NOT EXISTS idx_water_user ON water_log (user_id, logged_at)",
        "CREATE INDEX IF NOT EXISTS idx_food_log_user ON food_log (user_id, log_date)",
        "CREATE INDEX IF NOT EXISTS idx_recs_client ON recommendations (client_id)",
    ]:
        try: db_run(idx_sql)
        except Exception as e: print(f"Index create warning: {e}")

    # حساب الأدمن: يتعمل مرة واحدة فقط من متغير بيئة — ولا يتم إعادة تعيين الباسورد أبداً
    admin = db_row("SELECT id FROM users WHERE email='admin@nutrax.com'")
    _admin_pw = os.environ.get("ADMIN_PASSWORD")
    if not admin:
        if _admin_pw:
            db_run("INSERT INTO users (name,email,password,is_admin,role,active) VALUES (?,?,?,1,'admin',1)", ("Admin","admin@nutrax.com",hp(_admin_pw)))
        else:
            print("WARNING: no admin account exists. Set ADMIN_PASSWORD env var and restart to create one.")
    elif _admin_pw:
        # ── تصفير الباسورد عند الطلب ──
        # الباسوردات متخزنة hash باتجاه واحد، فلو صاحب الموقع نسي باسورد
        # الأدمن مفيش طريقة يسترجعه بيها -- ومفيش حد تاني يقدر يعمله حساب.
        # الطريقة دي بتحلها من غير ما تفتح أي باب على النت: التصفير بيتطلب
        # الدخول على إعدادات السيرفس نفسها، واللي بيقدر يعمل كده هو المالك.
        # الاستخدام: حط ADMIN_PASSWORD بالجديد + ADMIN_PASSWORD_RESET=1،
        # استنى النشر، سجّل دخول، وبعدين امسح ADMIN_PASSWORD_RESET.
        if os.environ.get("ADMIN_PASSWORD_RESET", "").strip().lower() in ("1", "true", "yes"):
            db_run("UPDATE users SET password=?, active=1 WHERE email='admin@nutrax.com'",
                   (hp(_admin_pw),))
            print("=" * 70)
            print("ADMIN PASSWORD RESET from ADMIN_PASSWORD_RESET.")
            print("Sign in now, then DELETE the ADMIN_PASSWORD_RESET variable —")
            print("while it is set, every restart rewrites the password.")
            print("=" * 70)
        else:
            # ترحيل لمرة واحدة: لو الأدمن لسه باسورده هو الباسورد القديم المكشوف على GitHub (بأي صيغة تشفير)، نستبدله.
            # أول ما يتغير، الشرط مبيتحققش تاني ومفيش أي لمس للباسورد بعدها.
            _cur = db_row("SELECT password FROM users WHERE email='admin@nutrax.com'")
            if _cur and verify_password(_cur.get("password"), "nutrax2025"):
                db_run("UPDATE users SET password=? WHERE email='admin@nutrax.com'", (hp(_admin_pw),))
                print("admin password migrated away from compromised default.")

init_db()

# ── جدول الإشعارات (يتعمل مرة واحدة عند التشغيل) ──
try:
    ensure_notif_table(db_run, is_postgres=bool(DATABASE_URL))
except Exception as _e:
    print(f"notif table init error: {_e}")

# ── جدول مفاتيح الـ API (منتج المطورين) ──
try:
    ensure_api_table(db_run, is_postgres=bool(DATABASE_URL))
except Exception as _e:
    print(f"api_keys table init error: {_e}")
require_api_key = make_require_api_key(db_row, db_run)

# ── تذكير تجديد الاشتراك: فحص دوري في الخلفية كل 12 ساعة ──
def _renewal_reminders_loop():
    import time
    while True:
        try:
            send_renewal_reminders(db_run, db_rows, push_to_user)
        except Exception as e:
            print(f"[reminders] loop error: {e}")
        time.sleep(12 * 3600)

threading.Thread(target=_renewal_reminders_loop, daemon=True).start()

def normalize_email(email):
    """صيغة واحدة للإيميل: من غير مسافات وبحروف صغيرة.

    كيبورد الموبايل بيحط مسافة بعد الاقتراح، والدخول كان بيقارن الإيميل
    من غير ما يشيلها، فالدكتور كان بيكتب إيميله صح ويترفض -- وبعد ٥ محاولات
    الحساب كان بيتقفل ١٥ دقيقة على كل الأجهزة مش الموبايل بس."""
    return (email or "").strip().strip("‏‎ ").lower()


def get_user(email, pw):
    email = normalize_email(email)
    if not email:
        return None
    u = db_row("SELECT * FROM users WHERE email=?", (email,))
    if not u:
        # حسابات قديمة ممكن تكون اتخزنت بمسافة أو بحروف كبيرة
        u = db_row("SELECT * FROM users WHERE LOWER(TRIM(email))=?", (email,))
    if not u or not verify_password(u.get("password"), pw):
        return None
    # ترقية تلقائية: لو الحساب لسه بالهاش القديم، نحدثه للطريقة الآمنة
    if len(u.get("password") or "") == 64:
        try:
            db_run("UPDATE users SET password=? WHERE id=?", (hp(pw), u["id"]))
        except Exception as _e:
            print(f"hash upgrade error: {_e}")
    return u
def get_user_by_id(uid):
    from flask import g, has_request_context
    if not has_request_context():
        return db_row("SELECT * FROM users WHERE id=?", (uid,))
    cache = g.setdefault("_nx_users", {})
    if uid not in cache:
        cache[uid] = db_row("SELECT * FROM users WHERE id=?", (uid,))
    row = cache[uid]
    # ‏نسخة: لو صفحة عدّلت في القاموس، الكاش مايتغيّرش من وراها.
    return dict(row) if row is not None else None

# ── المتابعة: زيارات العميل عبر الوقت ──────────────────────────────────
# الخطط بتتحفظ تحت user_id بتاع الدكتور مش العميل، فمفيش هوية بتربط زيارة
# بالزيارة اللي قبلها. جدول plan_visits هو الرابط ده: مفتاح مبني على الاسم
# (والموبايل لو موجود) بيجمع زيارات نفس الشخص في خط واحد.

def visits_by_phone(doctor_uid, phone, limit=20):
    """‏زيارات عميل بالموبايل لوحده، من غير الاسم.

    client_key مبني على الاسم (اسم|آخر٦أرقام)، فالبحث بيه مستحيل من غير اسم.
    والدكتور بيكتب الرقم الأول عادة -- فده المدخل اللي المفروض يلاقي العميل.

    الموبايل بيتكتب بأشكال (+20، 0020، مسافات، شرطات)، فالمقارنة على آخر ٦
    أرقام بعد شيل أي حاجة مش رقم. الـLIKE بيضيّق النتيجة على مستوى SQL،
    والتأكيد النهائي في بايثون عشان أشكال الكتابة ماتفوّتش عميل.
    """
    digits = re.sub(r"\D", "", str(phone or ""))
    if len(digits) < 6:
        return []
    tail = digits[-6:]
    # ‏مينفعش نفلتر في SQL: الرقم متخزّن بأي شكل الدكتور كتبه ("+20 100 429
    # 4521")، والمسافة ممكن تقع جوه آخر ٦ أرقام نفسها -- فـLIKE '%294521'
    # مابيلاقيهاش. فبنجيب زيارات الدكتور الأخيرة ونقارن على الأرقام المجرّدة.
    # السقف 600 كفاية لعيادة، وبيمنع إن الاستعلام يكبر مع الوقت.
    try:
        rows = db_rows("""SELECT * FROM plan_visits WHERE user_id=?
                          ORDER BY created_at DESC, id DESC LIMIT 600""",
                       (doctor_uid,)) or []
    except Exception as e:
        log_error("visits_by_phone", e)
        return []
    out = []
    for r in rows:
        stored = re.sub(r"\D", "", str(dict(r).get("phone") or ""))
        if len(stored) >= 6 and stored[-6:] == tail:
            out.append(r)
            if len(out) >= limit:
                break
    return out


def visits_for(doctor_uid, key, limit=20):
    """زيارات عميل واحد، الأحدث الأول."""
    if not key:
        return []
    try:
        return db_rows("""SELECT * FROM plan_visits WHERE user_id=? AND client_key=?
                          ORDER BY created_at DESC, id DESC LIMIT ?""",
                       (doctor_uid, key, limit)) or []
    except Exception as e:
        log_error("visits_for", e)
        return []


def all_visits(doctor_uid, limit=3000):
    """‏كل زيارات الدكتور -- لوحة المتابعة بتجمّعها في بايثون.

    ليه مش GROUP BY: اللوحة محتاجة أول وزن وآخر وزن وآخر زيارتين في نفس
    الوقت، وده في SQL محتاج window functions. SQLite المحلي وPostgres
    اللي على الاستضافة بيختلفوا في دعمها، والعدد هنا عيادة واحدة مش
    ملايين صفوف -- فالتجميع في بايثون أبسط وبيشتغل على الاتنين.

    الأعمدة اللي بنجيبها هي اللي اللوحة بتقراها بس. SELECT * كان بيجيب
    plan_json كمان -- خطة أسبوع كاملة لكل زيارة، يعني ميجات على صفحة
    مالهاش لازمة بيها.
    """
    try:
        return db_rows("""SELECT id, client_key, client_name, phone, visit_no,
                                 age, gender, height, weight, fat_pct, bmi,
                                 activity, tdee, goal_cal, goal_type, created_at
                          FROM plan_visits WHERE user_id=?
                          ORDER BY created_at DESC, id DESC LIMIT ?""",
                       (doctor_uid, limit)) or []
    except Exception as e:
        log_error("all_visits", e)
        return []


def last_visit(doctor_uid, key):
    rows = visits_for(doctor_uid, key, limit=1)
    return dict(rows[0]) if rows else None


def record_visit(doctor_uid, data, plan, saved_plan_id=None):
    """يسجّل الزيارة الحالية. بيرجّع رقم الزيارة، أو None لو مقدرش."""
    from followup import client_key
    key = client_key(data.get("name"), data.get("phone"))
    if not key:
        return None
    try:
        prev = visits_for(doctor_uid, key, limit=1)
        visit_no = (int(prev[0]["visit_no"]) + 1) if prev else 1
        db_run("""INSERT INTO plan_visits
                  (user_id, client_key, client_name, phone, visit_no, age, gender,
                   height, weight, fat_pct, bmi, activity, tdee, goal_cal, goal_type,
                   diet_plan_type, conditions, visit_notes, plan_json, saved_plan_id)
                  VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
               (doctor_uid, key, (data.get("name") or "").strip(),
                (data.get("phone") or "").strip(), visit_no,
                _as_int(data.get("age")), data.get("gender"),
                _as_float(data.get("height")), _as_float(data.get("weight")),
                _as_float(data.get("fat_pct")), _as_float(data.get("bmi")),
                _as_float(data.get("activity")) or _as_float(data.get("activity_mult")),
                _as_int(data.get("tdee")), _as_int(data.get("goal_cal")),
                data.get("goal_type"), data.get("diet_plan_type"),
                json.dumps(data.get("symptoms") or [], ensure_ascii=False),
                (data.get("visit_notes") or "").strip(),
                json.dumps(plan or [], ensure_ascii=False), saved_plan_id))
        return visit_no
    except Exception as e:
        log_error("record_visit", e)
        return None


# ── لينك الجدول ── رابط للعميل من غير حساب ولا تسجيل دخول
#
# اللينك ده بيفتح خطة فيها بيانات صحية (وزن، حالات مرضية)، فالأمان فيه هو
# إن الرمز نفسه مستحيل يتخمّن. ١٢ حرف من ٥٧ احتمال = حوالي ٧٠ بت، يعني
# التخمين مش وارد -- ومع ذلك اللينك يفضل قصير.
#
# شيلنا الحروف اللي بتتلخبط على بعضها (0/O/o و 1/l/I) عشان لو حد اضطر
# يكتب اللينك بإيده أو يقراه من ورقة.
_LINK_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789"
_LINK_LEN = 12
LINK_DAYS = 120


def _new_token():
    import secrets
    return "".join(secrets.choice(_LINK_ALPHABET) for _ in range(_LINK_LEN))


def create_plan_link(doctor_uid, data, plan, days=LINK_DAYS):
    """يعمل رابط عام للخطة ويرجّع الرمز، أو None لو فشل."""
    import datetime as _dt
    expires = _dt.datetime.now() + _dt.timedelta(days=days)
    for _ in range(5):                      # لو الرمز اتكرر بالصدفة، نجرب تاني
        token = _new_token()
        try:
            db_run("""INSERT INTO plan_links (token, user_id, client_name, plan_json,
                                              data_json, expires_at)
                      VALUES (?,?,?,?,?,?)""",
                   (token, doctor_uid, (data.get("name") or "").strip(),
                    json.dumps(plan or [], ensure_ascii=False),
                    json.dumps(_link_safe(data), ensure_ascii=False), expires))
            return token
        except Exception as e:
            if "unique" not in str(e).lower() and "duplicate" not in str(e).lower():
                log_error("create_plan_link", e)
                return None
    return None


def _link_safe(data):
    """نسخة من بيانات الخطة من غير الحاجات اللي مالهاش لازمة على صفحة عامة.

    اللينك بيتبعت على واتساب وممكن يتنقل، فأي حاجة مش هتتعرض متتخزنش فيه
    أصلاً -- الموبايل ومفتاح ملف المتابعة وملاحظات الزيارة الداخلية."""
    drop = {"phone", "client_key", "visit_notes", "avoid_meals", "user_id"}
    return {k: v for k, v in (data or {}).items() if k not in drop}


def get_plan_link(token):
    """بيرجّع صف اللينك لو شغال، أو None لو مش موجود/ملغي/منتهي."""
    if not token or len(token) > 64:
        return None
    row = db_row("SELECT * FROM plan_links WHERE token=?", (token,))
    if not row or row.get("revoked"):
        return None
    exp = row.get("expires_at")
    if exp:
        try:
            import datetime as _dt
            if isinstance(exp, str):
                exp = _dt.datetime.strptime(exp[:19], "%Y-%m-%d %H:%M:%S")
            if exp < _dt.datetime.now():
                return None
        except Exception:
            pass
    return dict(row)


def bump_plan_link(token):
    try:
        db_run("UPDATE plan_links SET views = COALESCE(views,0) + 1 WHERE token=?", (token,))
    except Exception as e:
        log_error("bump_plan_link", e)


def update_visit(visit_id, data, plan, saved_plan_id=None):
    """يحدّث زيارة موجودة بدل ما يعمل واحدة جديدة.

    الدكتور بيولّد الجدول، يرجع يظبط الوزن، يولّد تاني. ده نفس الزيارة
    بعد تصحيح -- مش زيارتين. من غير ده، تظبيط الجدول تلات مرات كان بيسجّل
    تلات زيارات في نفس اليوم ويبوّظ حساب التقدّم كله."""
    if not visit_id:
        return False
    try:
        db_run("""UPDATE plan_visits SET client_name=?, phone=?, age=?, gender=?,
                         height=?, weight=?, fat_pct=?, bmi=?, activity=?, tdee=?,
                         goal_cal=?, goal_type=?, diet_plan_type=?, conditions=?,
                         visit_notes=?, plan_json=?, saved_plan_id=?
                  WHERE id=?""",
               ((data.get("name") or "").strip(), (data.get("phone") or "").strip(),
                _as_int(data.get("age")), data.get("gender"),
                _as_float(data.get("height")), _as_float(data.get("weight")),
                _as_float(data.get("fat_pct")), _as_float(data.get("bmi")),
                _as_float(data.get("activity")), _as_int(data.get("tdee")),
                _as_int(data.get("goal_cal")), data.get("goal_type"),
                data.get("diet_plan_type"),
                json.dumps(data.get("symptoms") or [], ensure_ascii=False),
                (data.get("visit_notes") or "").strip(),
                json.dumps(plan or [], ensure_ascii=False), saved_plan_id, visit_id))
        return True
    except Exception as e:
        log_error("update_visit", e)
        return False


def last_visit_id(doctor_uid, key):
    rows = visits_for(doctor_uid, key, limit=1)
    return rows[0]["id"] if rows else None


def search_clients(doctor_uid, q, limit=8):
    """‏اقتراحات عملاء وانت بتكتب -- بالرقم أو بالاسم، وجزء منه كفاية.

    الفرق عن visits_by_phone: دي عايزة ٦ أرقام كاملة وبترجّع عميل واحد.
    دي بترجّع قايمة من حرفين أو رقمين، عشان الدكتور يشوف الاسم ويدوس عليه
    بدل ما يكتب الرقم كله ويستنى.

    المطابقة على الأرقام المجرّدة (الموبايل متخزّن بأي شكل: +20، مسافات،
    شرطات) وعلى الاسم الموحّد (fold_name بيشيل التشكيل وبيوحّد الألف
    والهمزة، فـ"احمد" بتلاقي "أحمد").
    """
    from followup import fold_name      # موضعي زي client_key -- تفادي دورة استيراد

    q = (q or "").strip()
    if len(q) < 2:
        return []
    digits = re.sub(r"\D", "", q)
    folded = fold_name(q)
    try:
        rows = db_rows("""SELECT * FROM plan_visits WHERE user_id=?
                          ORDER BY created_at DESC, id DESC LIMIT 600""",
                       (doctor_uid,)) or []
    except Exception as e:
        log_error("search_clients", e)
        return []

    seen, out = set(), []
    for r in rows:
        row = dict(r)
        key = row.get("client_key")
        if not key or key in seen:
            continue                      # ‏أحدث زيارة لكل عميل بس
        hit = False
        if digits:
            stored = re.sub(r"\D", "", str(row.get("phone") or ""))
            hit = len(digits) >= 2 and digits in stored
        if not hit and folded:
            hit = folded in fold_name(row.get("client_name"))
        if not hit:
            continue
        seen.add(key)
        out.append({
            "key": key,
            "name": row.get("client_name") or "",
            "phone": row.get("phone") or "",
            "visits": int(row.get("visit_no") or 1),
            "last_weight": row.get("weight"),
            "last_at": str(row.get("created_at") or "")[:10],
            "days_since": _days_since(row.get("created_at")),
        })
        if len(out) >= limit:
            break
    return out


def _days_since(ts):
    """‏كام يوم فات على التاريخ ده. None لو مش قادر يقراه."""
    if not ts:
        return None
    txt = str(ts)[:19].replace("T", " ")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return max(0, (datetime.now() - datetime.strptime(txt, fmt)).days)
        except ValueError:
            continue
    return None


def recent_clients(doctor_uid, limit=60):
    """آخر عميل في كل ملف متابعة، مع عدد زياراته."""
    try:
        rows = db_rows("""SELECT client_key, MAX(client_name) AS client_name,
                                 COUNT(*) AS visits, MAX(visit_no) AS last_no,
                                 MAX(created_at) AS last_at
                          FROM plan_visits WHERE user_id=?
                          GROUP BY client_key ORDER BY MAX(created_at) DESC LIMIT ?""",
                       (doctor_uid, limit)) or []
        return [dict(r) for r in rows]
    except Exception as e:
        log_error("recent_clients", e)
        return []


def _as_float(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _as_int(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None

def register(name, email, pw, country, age=None, phone=None):
    # نفس التطبيع المستخدم في الدخول، عشان الحساب يتخزن بالصيغة اللي هيتدوّر بيها
    email = normalize_email(email)
    try:
        db_run("""INSERT INTO users (name,email,password,country,age,phone,role,active,email_verified) VALUES (?,?,?,?,?,?,'client',1,0)""",
               (name, email, hp(pw), country, age, phone))
        return "ok"
    except:
        return "exists"

def login_required(f):
    from functools import wraps
    @wraps(f)
    def decorated(*args, **kwargs):
        if "uid" not in session: return redirect("/login")
        return f(*args, **kwargs)
    return decorated

def admin_required(f):
    from functools import wraps
    @wraps(f)
    def decorated(*args, **kwargs):
        if "uid" not in session: return redirect("/login")
        u = get_user_by_id(session["uid"])
        if not u or (u.get("role") != "admin" and not u.get("is_admin")):
            return redirect("/dashboard")
        return f(*args, **kwargs)
    return decorated

def staff_required(f):
    from functools import wraps
    @wraps(f)
    def decorated(*args, **kwargs):
        if "uid" not in session: return redirect("/login")
        u = get_user_by_id(session["uid"])
        if not u or (u.get("role") not in ["admin", "nutritionist"] and not u.get("is_admin")):
            return redirect("/my-plan")
        return f(*args, **kwargs)
    return decorated


# ═══════════════════════════════════════════════
# SUBSCRIPTION/PAYMENT MIDDLEWARE
# ═══════════════════════════════════════════════

def subscription_required(f):
    """Decorator: العميل لازم يكون عنده اشتراك نشط أو دفعة سارية"""
    from functools import wraps
    @wraps(f)
    def decorated(*args, **kwargs):
        if "uid" not in session:
            return redirect("/login")
        u = get_user_by_id(session["uid"])
        # Admin/Nutritionist always allowed
        if u and (u.get("is_admin") or u.get("role") in ["admin", "nutritionist"]):
            return f(*args, **kwargs)
        # Client must have active access
        if not has_active_access(session["uid"], db_row):
            return redirect("/subscription-required?reason=" + (request.path or ""))
        return f(*args, **kwargs)
    return decorated

def get_user_role(u):
    if not u: return "client"
    if u.get("is_admin"): return "admin"
    return u.get("role") or "client"

def get_pending_requests_count():
    try:
        r = db_row("SELECT COUNT(*) as cnt FROM plan_requests WHERE status='pending'")
        return r.get("cnt", 0) if r else 0
    except:
        return 0

def can_log_weight(user_id):
    try:
        latest = db_row("SELECT * FROM weight_log WHERE user_id=? ORDER BY logged_at DESC LIMIT 1", (user_id,))
        if not latest: return (True, 0, 0)
        date_str = latest.get("logged_at")
        if isinstance(date_str, str):
            try: last_date = datetime.fromisoformat(date_str.replace('Z', ''))
            except:
                try: last_date = datetime.strptime(date_str.split('.')[0], "%Y-%m-%d %H:%M:%S")
                except: return (True, 0, 0)
        else:
            last_date = date_str
        diff = datetime.now() - last_date
        seconds = diff.total_seconds()
        week = 7 * 24 * 60 * 60
        if seconds >= week: return (True, 0, 0)
        left = week - seconds
        days = int(left // (24 * 60 * 60))
        hours = int((left % (24 * 60 * 60)) // 3600)
        return (False, days, hours)
    except:
        return (True, 0, 0)

def can_request_new_plan(client_id):
    try:
        latest = db_row("SELECT * FROM plan_requests WHERE client_id=? ORDER BY created_at DESC LIMIT 1", (client_id,))
        if not latest: return (True, 0, 0, None)
        date_str = latest.get("created_at")
        if isinstance(date_str, str):
            try: last_date = datetime.fromisoformat(date_str.replace('Z', ''))
            except:
                try: last_date = datetime.strptime(date_str.split('.')[0], "%Y-%m-%d %H:%M:%S")
                except: return (True, 0, 0, None)
        else:
            last_date = date_str
        diff = datetime.now() - last_date
        seconds = diff.total_seconds()
        week = 7 * 24 * 60 * 60
        if seconds >= week: return (True, 0, 0, last_date.strftime("%Y-%m-%d"))
        left = week - seconds
        days = int(left // (24 * 60 * 60))
        hours = int((left % (24 * 60 * 60)) // 3600)
        return (False, days, hours, last_date.strftime("%Y-%m-%d"))
    except:
        return (True, 0, 0, None)

# ═══════════════════════════════════════════════
# DAILY TIPS BASED ON CONDITIONS
# ═══════════════════════════════════════════════
DAILY_TIPS_GENERAL = [
    {"icon": "💧", "title": "اشرب المياه", "tip": "اشرب كوب ماء فاتر مع نصف ليمونة على الريق - يحفز الهضم",
     "title_en": "Drink water", "tip_en": "A cup of warm water with half a lemon on an empty stomach gets digestion going"},
    {"icon": "🚶", "title": "تمشى شوية", "tip": "30 دقيقة مشي بعد الغداء ينظم السكر ويساعد على الهضم",
     "title_en": "Take a walk", "tip_en": "A 30-minute walk after lunch steadies your blood sugar and helps digestion"},
    {"icon": "😴", "title": "نام كويس", "tip": "النوم 7-8 ساعات مهم زي الأكل والتمرين للوزن الصحي",
     "title_en": "Sleep well", "tip_en": "7-8 hours of sleep matters as much as food and training for a healthy weight"},
    {"icon": "🍎", "title": "فاكهة بدل الحلويات", "tip": "لو حسيت برغبة في حاجة حلوة، خد فاكهة بدل البسكويت",
     "title_en": "Fruit instead of sweets", "tip_en": "When you crave something sweet, reach for fruit instead of biscuits"},
    {"icon": "🥗", "title": "خضار في كل وجبة", "tip": "حط نصف الطبق خضار - شبع أكتر وسعرات أقل",
     "title_en": "Vegetables at every meal", "tip_en": "Fill half the plate with vegetables - fuller for fewer calories"},
    {"icon": "⏰", "title": "متاكلش بسرعة", "tip": "مضغ الأكل ببطء يخليك تشبع أسرع وتاكل أقل",
     "title_en": "Do not rush your food", "tip_en": "Chewing slowly makes you feel full sooner, so you eat less"},
    {"icon": "🧂", "title": "قلل الملح", "tip": "الأكل الجاهز فيه ملح كتير - حضر أكلك في البيت",
     "title_en": "Cut back on salt", "tip_en": "Ready-made food is heavy on salt - cook at home"},
]

CONDITION_TIPS = {
    "قولون": [
        {"icon": "⚠️", "title": "خلي بالك من القولون", "tip": "تجنب الفول والحمص والكرنب والبروكلي - بتعمل غازات",
     "title_en": "Mind your gut", "tip_en": "Skip fava beans, chickpeas, cabbage and broccoli - they cause gas"},
        {"icon": "🌶️", "title": "بعيداً عن الحار", "tip": "تجنب الفلفل الحار والبهارات الحارة - بتهيج القولون",
     "title_en": "Stay off the spice", "tip_en": "Avoid chilli and hot spices - they irritate the gut"},
        {"icon": "☕", "title": "قلل الكافيين", "tip": "القهوة والشاي بكميات كبيرة بتزود اضطراب القولون",
     "title_en": "Less caffeine", "tip_en": "Large amounts of coffee and tea make gut trouble worse"},
    ],
    "سكري": [
        {"icon": "🍞", "title": "خد بالك من الكارب", "tip": "ابعد عن الأرز الأبيض والخبز الأبيض - الأسمر أفضل",
     "title_en": "Watch the carbs", "tip_en": "Stay away from white rice and white bread - wholemeal is better"},
        {"icon": "🍯", "title": "السكر عدو", "tip": "تجنب السكر المضاف، العسل، والعصائر المحلاة",
     "title_en": "Sugar is the enemy", "tip_en": "Avoid added sugar, honey and sweetened juice"},
        {"icon": "📊", "title": "اقيس السكر", "tip": "قيس السكر قبل الفطار وبعد الأكل بساعتين",
     "title_en": "Check your blood sugar", "tip_en": "Measure before breakfast and 2 hours after eating"},
    ],
    "ضغط": [
        {"icon": "🧂", "title": "ملح أقل", "tip": "تجنب المخللات والصوصات الجاهزة والشاورما",
     "title_en": "Less salt", "tip_en": "Avoid pickles, ready-made sauces and shawarma"},
        {"icon": "🥬", "title": "خضار ورقية", "tip": "السبانخ والجرجير والبقدونس بيخفضوا الضغط",
     "title_en": "Leafy greens", "tip_en": "Spinach, rocket and parsley help bring blood pressure down"},
        {"icon": "🚫", "title": "ابعد عن المعلبات", "tip": "الأكل المعلب فيه ملح كتير جداً",
     "title_en": "Skip tinned food", "tip_en": "Tinned food carries a great deal of salt"},
    ],
    "كلوي": [
        {"icon": "💧", "title": "اشرب باعتدال", "tip": "اتبع تعليمات الدكتور بخصوص كمية المياه",
     "title_en": "Drink in moderation", "tip_en": "Follow your doctor's instructions on how much water to drink"},
        {"icon": "🍌", "title": "احذر البوتاسيوم", "tip": "قلل من الموز والطماطم والبطاطا والمكسرات",
     "title_en": "Careful with potassium", "tip_en": "Go easy on banana, tomato, potato and nuts"},
        {"icon": "🥩", "title": "بروتين معتدل", "tip": "كميات قليلة من البروتين الحيواني",
     "title_en": "Moderate protein", "tip_en": "Small amounts of animal protein"},
    ],
    "قلب": [
        {"icon": "🐟", "title": "أوميجا 3", "tip": "السمك مرتين في الأسبوع - السلمون والسردين أفضل",
     "title_en": "Omega 3", "tip_en": "Fish twice a week - salmon and sardines are best"},
        {"icon": "🥑", "title": "دهون صحية", "tip": "زيت الزيتون والأفوكادو بدل السمن والزبدة",
     "title_en": "Healthy fats", "tip_en": "Olive oil and avocado instead of ghee and butter"},
        {"icon": "🚭", "title": "قلل الملح", "tip": "الملح يرفع الضغط ويهد القلب",
     "title_en": "Cut back on salt", "tip_en": "Salt raises blood pressure and strains the heart"},
    ],
    "حامل": [
        {"icon": "🤰", "title": "حمض الفوليك", "tip": "السبانخ والبروكلي والعدس مهمين جداً للحمل",
     "title_en": "Folic acid", "tip_en": "Spinach, broccoli and lentils matter a great deal in pregnancy"},
        {"icon": "🥛", "title": "كالسيوم يومياً", "tip": "اللبن والزبادي والجبن لعظام الجنين",
     "title_en": "Calcium every day", "tip_en": "Milk, yogurt and cheese for the baby's bones"},
        {"icon": "🚫", "title": "تجنبي", "tip": "الكبدة، السمك النيء، والكافيين الكتير",
     "title_en": "Things to avoid", "tip_en": "Liver, raw fish and too much caffeine"},
    ],
    "g6pd": [
        {"icon": "🚫", "title": "ابعد عن الفول", "tip": "تجنب الفول، الحمص، اللوبيا والبقوليات الحمراء",
     "title_en": "Avoid fava beans", "tip_en": "Skip fava beans, chickpeas, black-eyed peas and red legumes"},
        {"icon": "💊", "title": "احذر الأدوية", "tip": "بعض الأدوية ممنوعة - استشر الدكتور قبل أي علاج",
     "title_en": "Careful with medicines", "tip_en": "Some medicines are off limits - ask your doctor before any treatment"},
        {"icon": "🌿", "title": "أعشاب آمنة", "tip": "تجنب الحناء والكافور وبعض الأعشاب",
     "title_en": "Safe herbs", "tip_en": "Avoid henna, camphor and certain herbs"},
    ],
    "ثلاسيميا": [
        {"icon": "🚫", "title": "قلل الحديد", "tip": "ابعد عن الكبدة واللحوم الحمراء بكميات كبيرة",
     "title_en": "Less iron", "tip_en": "Go easy on liver and large amounts of red meat"},
        {"icon": "☕", "title": "شاي مع الأكل", "tip": "الشاي يقلل امتصاص الحديد - اشربه مع الأكل",
     "title_en": "Tea with meals", "tip_en": "Tea lowers iron absorption - drink it with your food"},
        {"icon": "🥬", "title": "خضار آمنة", "tip": "البروكلي والكرنب والجزر مفيدين",
     "title_en": "Safe vegetables", "tip_en": "Broccoli, cabbage and carrots are good for you"},
    ],
    "لاكتوز": [
        {"icon": "🥛", "title": "ابعد عن الألبان", "tip": "تجنب الحليب والزبادي والجبن الطازج",
     "title_en": "Avoid dairy", "tip_en": "Skip milk, yogurt and fresh cheese"},
        {"icon": "🌱", "title": "بدائل نباتية", "tip": "حليب اللوز والصويا وجوز الهند بدائل ممتازة",
     "title_en": "Plant-based alternatives", "tip_en": "Almond, soy and coconut milk are excellent substitutes"},
        {"icon": "💊", "title": "أنزيم اللاكتيز", "tip": "ممكن تاخده قبل الأكل لو مضطر تاكل لبن",
     "title_en": "Lactase enzyme", "tip_en": "You can take it before eating if you have to have dairy"},
    ],
}

def _plan_name(plan_info, fallback=None):
    """The pricing plan's name in the reader's language."""
    if cur_lang() != "ar":
        en = (plan_info or {}).get("name_en")
        if en:
            return en
    return (plan_info or {}).get("name", fallback)


def _localize_tips(tips):
    """Swap in the English title/text when the session is in English.

    Returns copies: the module-level tip dicts are shared across requests and
    must not be mutated.
    """
    if cur_lang() == "ar":
        return tips
    return [dict(t, title=t.get("title_en") or t["title"],
                 tip=t.get("tip_en") or t["tip"]) for t in tips]


def get_tips_for_user(user):
    """Get personalized tips based on user's conditions"""
    tips = list(DAILY_TIPS_GENERAL)

    if user and user.get("conditions"):
        try:
            conditions = json.loads(user["conditions"])
            condition_map = {
                "قولون عصبي": "قولون", "IBS": "قولون",
                "سكري": "سكري", "diabetes": "سكري",
                "ضغط الدم": "ضغط", "hypertension": "ضغط",
                "فشل كلوي": "كلوي", "كلى": "كلوي",
                "الفشل الكلوي المزمن": "كلوي", "مرض الكلى المزمن - مرحلة 3-5 (قبل الغسيل)": "كلوي",
                "غسيل كلوي": "كلوي", "مرض الكلى المزمن - مرحلة 1-2": "ضغط",
                "أمراض القلب": "قلب", "قلب": "قلب",
                "حمل": "حامل", "رضاعة": "حامل",
                "G6PD": "g6pd", "نقص G6PD": "g6pd",
                "سكري النوع الثاني": "سكري", "ضغط الدم المرتفع": "ضغط",
                "امراض القلب": "قلب", "الحمل": "حامل",
                "ثلاسيميا": "ثلاسيميا",
                "حساسية اللاكتوز": "لاكتوز", "lactose": "لاكتوز",
            }
            for cond in conditions:
                key = condition_map.get(cond)
                if key and key in CONDITION_TIPS:
                    tips = CONDITION_TIPS[key] + tips
        except:
            pass

    return _localize_tips(tips)


def is_email_blocked(email):
    """Check if email is in blocked list - safe if table missing"""
    if not email: return False
    try:
        row = db_row("SELECT id FROM blocked_users WHERE email=?", (email.lower().strip(),))
        return row is not None
    except Exception:
        return False

# ═══ حماية تسجيل الدخول من محاولات التخمين المتكررة (Brute-force) ═══
# ملاحظة: تخزين في الذاكرة — يشتغل صح طول ما السيرفر عامل بـ worker واحد (وضع Render الحالي).
# لو زاد عدد الـ workers مستقبلاً، لازم ينتقل التخزين لقاعدة البيانات أو Redis.
_LOGIN_MAX_ATTEMPTS = 5
_LOGIN_WINDOW_SECONDS = 15 * 60
import time as _time
_login_attempts = {}

def _is_login_rate_limited(email):
    if not email: return False
    now = _time.time()
    attempts = [t for t in _login_attempts.get(email, []) if now - t < _LOGIN_WINDOW_SECONDS]
    _login_attempts[email] = attempts
    return len(attempts) >= _LOGIN_MAX_ATTEMPTS

def _record_failed_login(email):
    if not email: return
    _login_attempts.setdefault(email, []).append(_time.time())

def _clear_login_attempts(email):
    _login_attempts.pop(email, None)

def get_unread_messages_count(user_id):
    """Get count of unread messages - safe if table missing"""
    try:
        row = db_row("SELECT COUNT(*) as c FROM messages WHERE receiver_id=? AND is_read=0", (user_id,))
        return row["c"] if row else 0
    except Exception:
        return 0



@app.context_processor
def inject_globals():
    """Make unread message count and pending count available in all templates"""
    ctx = {"unread_messages": 0, "pending_count": 0, "active_access": None, "notif_unread": 0}
    if "uid" in session:
        try:
            ctx["unread_messages"] = get_unread_messages_count(session["uid"])
            user = get_user_by_id(session["uid"])
            # ‏صاحب الجلسة. صفحة ملف العميل بتبعت **العميل** في user، فالقايمة
            # الجانبية كانت بتطلع باسمه وقايمته هو. base.html بيقرا ده.
            ctx["viewer"] = user
            if user and (user.get("is_admin") or user.get("role") in ["admin", "nutritionist"]):
                ctx["pending_count"] = get_pending_requests_count()
                # عدد الإشعارات غير المقروءة (للجرس الأحمر في الـ navbar)
                try:
                    ctx["notif_unread"] = get_unread_count(db_row)
                except: pass
            # Get active access info for all users
            try:
                ctx["active_access"] = get_user_access_info(session["uid"], db_row, cur_lang())
            except: pass
        except: pass
    return ctx


# رسائل صفحة الدخول/التسجيل بالعربي والإنجليزي
_LOGIN_MSGS = {
    "blocked":      ("هذا الحساب محظور. تواصل مع الإدارة.",
                     "This account is blocked. Please contact support."),
    "rate_limited": ("محاولات دخول كتير غلط على الحساب ده. حاول تاني بعد 15 دقيقة.",
                     "Too many failed login attempts for this account. Try again in 15 minutes."),
    "inactive":     ("هذا الحساب غير مفعل. تواصل مع الإدارة.",
                     "This account is not active. Please contact support."),
    "bad_creds":    ("البريد او كلمة المرور غير صحيحة",
                     "Incorrect email or password"),
    "all_required": ("كل البيانات مطلوبة",
                     "All fields are required"),
    "pw_short":     ("كلمة السر لازم 6 أحرف على الأقل",
                     "Password must be at least 6 characters"),
    "registered":   ("تم التسجيل بنجاح! سجل دخولك دلوقتي.",
                     "Registered successfully! You can sign in now."),
    "email_taken":  ("البريد الإلكتروني مستخدم بالفعل",
                     "This email is already registered"),
}

def _login_msg(key, lang):
    ar, en = _LOGIN_MSGS[key]
    return ar if (lang or "ar") == "ar" else en

# ═══════════════════════════════════════════════
# The canonical origin, used by canonical tags and the sitemap.
# Set DOMAIN in the environment to move it to a custom domain.
# ═══════════════════════════════════════════════
# ═══════════════════════════════════════════════
# إثبات ملكية الموقع لجوجل (Search Console)
# ═══════════════════════════════════════════════
# النطاق الفرعي على onrender.com مش ملكك، فطريقة سجل TXT في الـ DNS مستحيلة
# تنجح معاه — لازم "بادئة عنوان URL" مع meta tag أو ملف HTML. الاتنين مدعومين
# هنا: حط الرمز في متغير البيئة وانشر.
GOOGLE_SITE_VERIFICATION = os.environ.get("GOOGLE_SITE_VERIFICATION", "").strip()
# الطريقة التانية: جوجل بيديك ملف اسمه googleXXXX.html — حط اسمه هنا
GOOGLE_VERIFY_FILE = os.environ.get("GOOGLE_VERIFY_FILE", "").strip()


@app.template_global('google_verification')
def google_verification():
    """The token Search Console asks you to put on the page, if one is set."""
    return GOOGLE_SITE_VERIFICATION


@app.route("/<regex_google_file>")
def google_verify_file(regex_google_file):
    """Serve the googleXXXX.html file Search Console fetches.

    The file itself is committed under static/, so verification needs no
    configuration at all -- deploy and it is there. Only a name matching
    google*.html that actually exists in static/ is served; anything else is a
    404, so this cannot be used to reach other paths.
    """
    from flask import abort, send_from_directory
    name = regex_google_file
    if not (name.startswith("google") and name.endswith(".html")) or "/" in name:
        abort(404)
    path = os.path.join(app.root_path, "static", name)
    if not os.path.isfile(path):
        # fall back to the env-var form, for a token not committed to the repo
        if GOOGLE_VERIFY_FILE and name == GOOGLE_VERIFY_FILE:
            return Response(f"google-site-verification: {name}\n", mimetype="text/html")
        abort(404)
    return send_from_directory(os.path.join(app.root_path, "static"), name,
                               mimetype="text/html")


@app.template_global('site_origin')
def site_origin():
    from api_platform import DOMAIN as _D
    return (_D or "").rstrip("/")


@app.template_global('food_count')
def food_count():
    """عدد الأصناف، متقرّب لأقرب ٥٠ للعرض ("+900" بدل "938").

    كان مكتوب "+500" بإيد في ٤ أماكن، وفضل ٥٠٠ بعد ما القاعدة بقت ٩٣٨.
    الرقم دلوقتي بييجي من الداتا نفسها فمش هيبوظ تاني."""
    try:
        from food_data import FOODS
        return (len(FOODS) // 50) * 50
    except Exception:
        return 500


# ═══════════════════════════════════════════════
# Shared by the client's own pages and the staff view of them
# ═══════════════════════════════════════════════
COUNTRY_DIAL_CODES = {
    "مصر": "20", "السعودية": "966", "الإمارات": "971", "الكويت": "965",
    "قطر": "974", "البحرين": "973", "عمان": "968", "الأردن": "962",
    "لبنان": "961", "المغرب": "212", "الجزائر": "213", "تونس": "216",
}


def build_whatsapp_link(phone, country=None):
    """يحوّل رقم العميل المحلي لرابط واتساب صحيح بكود الدولة."""
    if not phone:
        return None
    digits = re.sub(r"\D", "", str(phone))
    if not digits:
        return None
    if digits.startswith("00"):
        digits = digits[2:]
    code = COUNTRY_DIAL_CODES.get((country or "").strip())
    if code:
        if digits.startswith(code):
            pass  # الرقم أصلاً بكود الدولة
        elif digits.startswith("0"):
            digits = code + digits[1:]
        else:
            digits = code + digits
    return f"https://wa.me/{digits}"

def client_now(user=None):
    """‏دلوقتي على ساعة العميل، من غير منطقة زمنية (naive).

    ‏السيرفر شغّال UTC والعملاء في القاهرة. يوم الوجبات كان بيتحسب
    بـdatetime.now() -- ساعة السيرفر -- فعميل بيعلّم على فطاره ١٢:٣٠ بعد
    نص الليل كانت العلامة بتروح لإمبارح، والتذكير بيوصل متأخر ساعتين.
    ‏بياخد صف المستخدم (أو رقمه). من غير منطقة مسجّلة: القاهرة.
    """
    import booking
    if user is not None and not isinstance(user, dict):
        user = get_user_by_id(user)
    zone = booking.tz((user or {}).get("timezone"))
    return booking.to_local(booking.utcnow(), zone).replace(tzinfo=None)


def get_meal_tracking(user_id):
    """بيرجّع وجبات النهارده من خطة العميل المعتمدة + حالة التعليم + نسبة التزام الأسبوع"""
    now = client_now(user_id)
    out = {"has_plan": False, "today_meals": [], "today_date": now.strftime("%Y-%m-%d"),
           "day_name": "", "week_pct": None, "today_done": 0, "today_total": 0}
    try:
        latest = db_row("SELECT plan_data FROM plan_requests WHERE client_id=? AND status='approved' ORDER BY updated_at DESC LIMIT 1", (user_id,))
        if not latest or not latest.get("plan_data"):
            return out
        pd = json.loads(latest["plan_data"])
        plan = pd.get("plan") or []
        if not plan:
            return out
        # اليوم الحالي: الخطة بتبدأ بالأحد — Python: Monday=0..Sunday=6
        idx = (now.weekday() + 1) % 7
        idx = min(idx, len(plan) - 1)
        day = plan[idx]
        labels = day.get("meal_labels") or {}
        emojis = day.get("meal_emojis") or {}
        # the plan stores Arabic labels/meals; swap them out for display in EN
        if cur_lang() != "ar":
            _info = get_diet_plan_info(day.get("diet_type")
                                       or (pd.get("data") or {}).get("diet_plan_type", "standard"))
            labels = _info.get("meal_labels_en") or labels
        meal_keys = [k for k in ["breakfast","snack1","meal1","pre_workout","lunch","post_workout","iftar","snack","snack2","suhoor","meal2","dinner"] if day.get(k)]
        checks = {}
        try:
            rows = db_rows("SELECT meal_key FROM meal_checks WHERE user_id=? AND check_date=?", (user_id, out["today_date"]))
            checks = {r["meal_key"]: 1 for r in (rows or [])}
        except Exception:
            pass
        for k in meal_keys:
            out["today_meals"].append({"key": k, "label": labels.get(k, k), "emoji": emojis.get(k, "🍽️"),
                                       "text": day.get(k, ""), "checked": bool(checks.get(k))})
        out["has_plan"] = True
        # ‏اليوم نفسه بأرقامه، علشان دواير الماكروز (day_progress) تقرا منه
        out["day"] = day
        out["meal_keys"] = meal_keys
        out["labels"] = {k: labels.get(k, k) for k in meal_keys}
        out["day_name"] = day.get("day", "")
        if cur_lang() != "ar":
            out["day_name"] = ENGLISH_DAYS.get(out["day_name"], out["day_name"])
        out["today_total"] = len(meal_keys)
        out["today_done"] = sum(1 for m in out["today_meals"] if m["checked"])
        # التزام آخر 7 أيام
        try:
            week_ago = (now - timedelta(days=6)).strftime("%Y-%m-%d")
            r = db_row("SELECT COUNT(*) as c FROM meal_checks WHERE user_id=? AND check_date>=?", (user_id, week_ago))
            done = (r or {}).get("c", 0)
            expected = max(len(meal_keys) * 7, 1)
            out["week_pct"] = min(round(done / expected * 100), 100)
        except Exception:
            pass
    except Exception as _e:
        print(f"meal tracking error: {_e}")
    return out
