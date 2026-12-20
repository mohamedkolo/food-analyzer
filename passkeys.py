# -*- coding: utf-8 -*-
"""‏الدخول بالبصمة أو Face ID (Passkeys / WebAuthn).

‏صاحب المشروع طلبها ١٩ ديسمبر ("بصمة للوش"). العملاء بيفتحوا من الموبايل،
وكلمة السر بتتنسي أو بتتكتب غلط على كيبورد التليفون، وكل نسيان كان رسالة
للدكتور أو كود على الإيميل.

‏إزاي بتشتغل: العميل وهو داخل بكلمة السر بيدوس "فعّل" في الإعدادات،
والموبايل بيعمل مفتاح خاص بالموقع ده ويحفظه عنده بعد ما Face ID يوافق.
إحنا بنحفظ المفتاح العام بس. بعد كده الدخول = الموبايل يوقّع على رقم
عشوائي بنبعته، وإحنا نتأكد من التوقيع. البصمة ولا صورة الوش بيوصلوا
السيرفر أبدًا، والتوقيع مربوط باسم الموقع، فصفحة مزيّفة شبهنا ماتقدرش
تستخدمه.

‏كلمة السر بتفضل شغّالة زي ما هي. ده باب زيادة، مش بديل.
"""

import base64
import json
from datetime import datetime

from flask import Blueprint, jsonify, redirect, request, session
from webauthn import (generate_authentication_options, generate_registration_options,
                      options_to_json, verify_authentication_response,
                      verify_registration_response)
from webauthn.helpers.structs import (AuthenticatorSelectionCriteria,
                                      PublicKeyCredentialDescriptor,
                                      ResidentKeyRequirement,
                                      UserVerificationRequirement)

from core import (db_row, db_rows, db_run, get_user_by_id, get_user_role,
                  is_email_blocked, login_required)

bp = Blueprint("passkeys", __name__)

RP_NAME = "NutraX"


def _b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _rp():
    """‏(اسم الموقع، العنوان) زي ما المتصفح شايفهم.

    ‏Render بيفك الـHTTPS قبل ما الطلب يوصلنا، فالطلب جوّه شكله http؛ من
    غير X-Forwarded-Proto العنوان كان هيطلع http://... والمتصفح بيكتب
    https://... وكل دخول كان هيترفض.
    """
    host = request.host
    secure = request.is_secure or request.headers.get("X-Forwarded-Proto", "").startswith("https")
    return host.split(":")[0], ("https://" if secure else "http://") + host


def _label():
    ua = request.headers.get("User-Agent", "")
    for key, name in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"),
                      ("Macintosh", "Mac"), ("Windows", "Windows")):
        if key in ua:
            return name
    return ""


def _bad(msg_ar, msg_en, code=400):
    ar = session.get("lang", "ar") == "ar"
    return jsonify(ok=False, error=msg_ar if ar else msg_en), code


def user_passkeys(uid):
    return db_rows("SELECT id, credential_id, label, created_at, last_used_at FROM passkeys"
                   " WHERE user_id=? ORDER BY id", (uid,))


# ── تسجيل جهاز (والعميل داخل) ──

@bp.route("/passkey/register/options", methods=["POST"])
@login_required
def register_options():
    u = get_user_by_id(session["uid"])
    rp_id, _ = _rp()
    have = db_rows("SELECT credential_id FROM passkeys WHERE user_id=?", (u["id"],))
    opts = generate_registration_options(
        rp_id=rp_id, rp_name=RP_NAME,
        user_id=str(u["id"]).encode(),
        user_name=u.get("email") or str(u["id"]),
        user_display_name=u.get("name") or u.get("email") or "",
        # ‏نفس الموبايل مايتسجّلش مرتين
        exclude_credentials=[PublicKeyCredentialDescriptor(id=_unb64(r["credential_id"])) for r in have],
        # ‏resident_key: المفتاح بيتحفظ على الموبايل باسم الحساب، فالدخول بعدين
        # مش محتاج يكتب الإيميل. user_verification: الوش أو الصباع لازم، مش
        # مجرد إن الموبايل في الإيد.
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.REQUIRED,
            user_verification=UserVerificationRequirement.REQUIRED),
    )
    session["pk_reg"] = _b64(opts.challenge)
    return options_to_json(opts), 200, {"Content-Type": "application/json"}


@bp.route("/passkey/register", methods=["POST"])
@login_required
def register():
    challenge = session.pop("pk_reg", None)
    if not challenge:
        return _bad("ابدأ من الأول", "Please start again")
    rp_id, origin = _rp()
    try:
        v = verify_registration_response(
            credential=request.get_data(as_text=True), expected_challenge=_unb64(challenge),
            expected_origin=origin, expected_rp_id=rp_id, require_user_verification=True)
    except Exception as e:  # noqa: BLE001
        print(f"passkey register refused: {type(e).__name__}: {e}")
        return _bad("الجهاز مارجّعش رد سليم، جرّب تاني", "The device's reply was not valid, try again")
    try:
        db_run("INSERT INTO passkeys (user_id, credential_id, public_key, sign_count, label, created_at)"
               " VALUES (?,?,?,?,?,?)",
               (session["uid"], _b64(v.credential_id), _b64(v.credential_public_key),
                v.sign_count, _label(), datetime.now()))
    except Exception:
        return _bad("الجهاز ده متسجّل قبل كده", "This device is already set up")
    return jsonify(ok=True)


# ── الدخول ──

@bp.route("/passkey/login/options", methods=["POST"])
def login_options():
    rp_id, _ = _rp()
    # ‏من غير allow_credentials: الموبايل بيعرض الحسابات المحفوظة عنده للموقع
    # ده، فالعميل مش محتاج يكتب إيميله الأول.
    opts = generate_authentication_options(
        rp_id=rp_id, user_verification=UserVerificationRequirement.REQUIRED)
    session["pk_auth"] = _b64(opts.challenge)
    return options_to_json(opts), 200, {"Content-Type": "application/json"}


@bp.route("/passkey/login", methods=["POST"])
def login():
    # ‏الرقم العشوائي بيتشال من الجلسة أول ما يتقري، فتوقيع اتبعت مرة
    # مايدخّلش تاني.
    challenge = session.pop("pk_auth", None)
    try:
        cred = json.loads(request.get_data(as_text=True) or "{}")
    except ValueError:
        cred = {}
    row = db_row("SELECT * FROM passkeys WHERE credential_id=?", (cred.get("id") or "",))
    if not challenge or not row:
        return _bad("البصمة دي مش متسجّلة على أي حساب. ادخل بكلمة السر وفعّلها من الإعدادات",
                    "This passkey isn't linked to an account. Sign in with your password and turn it on in Settings")
    rp_id, origin = _rp()
    try:
        v = verify_authentication_response(
            credential=cred, expected_challenge=_unb64(challenge),
            expected_rp_id=rp_id, expected_origin=origin,
            credential_public_key=_unb64(row["public_key"]),
            credential_current_sign_count=row["sign_count"] or 0,
            require_user_verification=True)
    except Exception as e:  # noqa: BLE001
        print(f"passkey login refused: {type(e).__name__}: {e}")
        return _bad("ماقدرناش نتأكد من البصمة، جرّب تاني أو ادخل بكلمة السر",
                    "We couldn't verify it, try again or use your password")
    u = get_user_by_id(row["user_id"])
    # ‏نفس أبواب /login: الحساب الموقوف أو المحظور مايدخلش ولو البصمة سليمة.
    if not u or not u.get("active", 1) or is_email_blocked(u.get("email")):
        return _bad("الحساب ده موقوف، كلّم الأخصائي", "This account is disabled, contact your nutritionist", 403)
    db_run("UPDATE passkeys SET sign_count=?, last_used_at=? WHERE id=?",
           (v.new_sign_count, datetime.now(), row["id"]))
    session.permanent = True
    session["uid"] = u["id"]
    session["lang"] = u.get("lang") or "ar"
    session["role"] = get_user_role(u)
    nxt = (session.pop("after_login", None) if u.get("onboarded_at") else None) or "/dashboard"
    # ‏uid: شاشة القفل (base.html) بتقارنه بالحساب المفتوح -- نفس الحساب
    # بتختفي وبس، حساب تاني بتروح لصفحته.
    return jsonify(ok=True, next=nxt, uid=u["id"])


# ── شيل جهاز ──

@bp.route("/passkey/<int:pid>/delete", methods=["POST"])
@login_required
def delete(pid):
    # ‏user_id في الشرط: محدش يشيل جهاز حد تاني برقمه.
    db_run("DELETE FROM passkeys WHERE id=? AND user_id=?", (pid, session["uid"]))
    return redirect("/settings")
