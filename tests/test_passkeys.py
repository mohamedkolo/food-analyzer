# -*- coding: utf-8 -*-
"""‏الدخول بالبصمة أو Face ID (Passkeys / WebAuthn).

‏ليه: صاحب المشروع طلب "بصمة للوش" (١٩ ديسمبر). العميل بيفتح الموقع من
الموبايل، وكلمة السر بتتنسي أو بتتكتب غلط على كيبورد التليفون. الـPasskey
بتخلي الموبايل نفسه يتأكد من الوش أو الصباع، والموقع بيستلم توقيع بس --
البصمة عمرها ما بتسيب الجهاز.

‏الاختبار ده فيه "جهاز" مزيّف مكتوب بـ Python: بيولّد مفتاح ويوقّع زي ما
الموبايل بيعمل بالظبط، فالتحقق الحقيقي (مكتبة webauthn) هو اللي بيتجرّب،
مش نسخة مبسّطة منه.

Run with:  python3 tests/test_passkeys.py
"""
import base64
import hashlib
import json
import os
import re
import struct
import sys
from datetime import datetime

os.environ.setdefault("SECRET_KEY", "test-key")
os.environ.setdefault("NUTRAX_DB", "/tmp/nutrax_suite.db")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cbor2  # noqa: E402
from cryptography.hazmat.primitives import hashes  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402
from werkzeug.security import generate_password_hash  # noqa: E402

import app as A  # noqa: E402

ORIGIN = "http://localhost"
RP_ID = "localhost"


def _b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


class FakePhone:
    """‏جهاز بيعمل اللي الموبايل بيعمله بعد ما Face ID يوافق."""

    def __init__(self):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.cred_id = os.urandom(16)
        self.count = 0
        self.user_handle = b""

    def _cose(self):
        n = self.key.public_key().public_numbers()
        return cbor2.dumps({1: 2, 3: -7, -1: 1,
                            -2: n.x.to_bytes(32, "big"), -3: n.y.to_bytes(32, "big")})

    def create(self, options, origin=ORIGIN):
        self.user_handle = _unb64(options["user"]["id"])
        client = json.dumps({"type": "webauthn.create", "challenge": options["challenge"],
                             "origin": origin}).encode()
        auth = (hashlib.sha256(options["rp"]["id"].encode()).digest() + bytes([0x45])
                + struct.pack(">I", 0) + bytes(16)
                + struct.pack(">H", len(self.cred_id)) + self.cred_id + self._cose())
        att = cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": auth})
        return {"id": _b64(self.cred_id), "rawId": _b64(self.cred_id), "type": "public-key",
                "response": {"clientDataJSON": _b64(client), "attestationObject": _b64(att)}}

    def get(self, options, origin=ORIGIN, key=None):
        self.count += 1
        client = json.dumps({"type": "webauthn.get", "challenge": options["challenge"],
                             "origin": origin}).encode()
        auth = (hashlib.sha256(options["rpId"].encode()).digest() + bytes([0x05])
                + struct.pack(">I", self.count))
        sig = (key or self.key).sign(auth + hashlib.sha256(client).digest(),
                                     ec.ECDSA(hashes.SHA256()))
        return {"id": _b64(self.cred_id), "rawId": _b64(self.cred_id), "type": "public-key",
                "response": {"clientDataJSON": _b64(client), "authenticatorData": _b64(auth),
                             "signature": _b64(sig), "userHandle": _b64(self.user_handle)}}


def _mk(email, **cols):
    row = A.db_row("SELECT id FROM users WHERE email=?", (email,))
    if row:
        return row["id"]
    keys = ["name", "email", "password", "role", "active", "onboarded_at"] + list(cols)
    vals = ["T", email, generate_password_hash("pw123456"), "client", 1, datetime.now()] + list(cols.values())
    A.db_run(f"INSERT INTO users ({','.join(keys)}) VALUES ({','.join(['?'] * len(keys))})", tuple(vals))
    return A.db_row("SELECT id FROM users WHERE email=?", (email,))["id"]


def _token(c, page="/login"):
    html = c.get(page).get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', html) or \
        re.search(r'data-csrf="([^"]+)"', html)
    assert m, "no csrf token on " + page
    return m.group(1)


def _post(c, url, tok, body=None):
    return c.post(url, data=json.dumps(body or {}), content_type="application/json",
                  headers={"X-CSRFToken": tok})


def _logged_in(uid):
    c = A.app.test_client()
    with c.session_transaction() as s:
        s["uid"], s["role"], s["lang"] = uid, "client", "ar"
    return c


def _enrol(uid, phone):
    c = _logged_in(uid)
    tok = _token(c, "/settings")
    r = _post(c, "/passkey/register/options", tok)
    assert r.status_code == 200, r.status_code
    opts = r.get_json()
    r = _post(c, "/passkey/register", tok, phone.create(opts))
    assert r.status_code == 200, r.get_data(as_text=True)
    assert r.get_json()["ok"] is True
    return c


def _try_login(phone, key=None, origin=ORIGIN):
    c = A.app.test_client()
    tok = _token(c)
    opts = _post(c, "/passkey/login/options", tok).get_json()
    r = _post(c, "/passkey/login", tok, phone.get(opts, origin=origin, key=key))
    with c.session_transaction() as s:
        uid = s.get("uid")
    return r, uid


# ── الصفحات ──

def test_login_page_offers_face_id():
    html = A.app.test_client().get("/login").get_data(as_text=True)
    assert "data-passkey-login" in html
    assert "/static/js/passkey.js" in html
    assert "Face ID" in html


def test_settings_offers_to_turn_it_on():
    uid = _mk("pk-settings@t.test")
    html = _logged_in(uid).get("/settings").get_data(as_text=True)
    assert "data-passkey-add" in html
    assert "/static/js/passkey.js" in html


def test_enrolment_needs_a_signed_in_user():
    c = A.app.test_client()
    tok = _token(c)
    r = _post(c, "/passkey/register/options", tok)
    assert r.status_code in (302, 401), r.status_code


# ── التسجيل والدخول ──

def test_enrol_then_sign_in_with_face_id():
    uid = _mk("pk-flow@t.test")
    phone = FakePhone()
    _enrol(uid, phone)
    row = A.db_row("SELECT * FROM passkeys WHERE user_id=?", (uid,))
    assert row and row["credential_id"] == _b64(phone.cred_id)
    r, got = _try_login(phone)
    assert r.status_code == 200, r.get_data(as_text=True)
    assert r.get_json()["next"] == "/dashboard"
    assert got == uid


def test_the_device_shows_on_settings_after_enrolment():
    uid = _mk("pk-list@t.test")
    c = _enrol(uid, FakePhone())
    html = c.get("/settings").get_data(as_text=True)
    assert "data-passkey-row" in html


def test_a_wrong_key_does_not_sign_in():
    uid = _mk("pk-wrongkey@t.test")
    phone = FakePhone()
    _enrol(uid, phone)
    r, got = _try_login(phone, key=ec.generate_private_key(ec.SECP256R1()))
    assert r.status_code == 400
    assert got is None


def test_another_site_cannot_use_the_signature():
    uid = _mk("pk-origin@t.test")
    phone = FakePhone()
    _enrol(uid, phone)
    r, got = _try_login(phone, origin="https://evil.example")
    assert r.status_code == 400
    assert got is None


def test_an_old_signature_cannot_be_replayed():
    uid = _mk("pk-replay@t.test")
    phone = FakePhone()
    _enrol(uid, phone)
    c = A.app.test_client()
    tok = _token(c)
    opts = _post(c, "/passkey/login/options", tok).get_json()
    signed = phone.get(opts)
    assert _post(c, "/passkey/login", tok, signed).status_code == 200
    c2 = A.app.test_client()
    tok2 = _token(c2)
    _post(c2, "/passkey/login/options", tok2)
    assert _post(c2, "/passkey/login", tok2, signed).status_code == 400
    with c2.session_transaction() as s:
        assert s.get("uid") is None


def test_unknown_device_is_refused():
    r, got = _try_login(FakePhone())
    assert r.status_code == 400
    assert got is None


def test_a_deactivated_account_cannot_sign_in():
    uid = _mk("pk-inactive@t.test")
    phone = FakePhone()
    _enrol(uid, phone)
    A.db_run("UPDATE users SET active=0 WHERE id=?", (uid,))
    r, got = _try_login(phone)
    assert r.status_code == 403
    assert got is None


# ── الشيل ──

def test_removing_a_device_stops_it_signing_in():
    uid = _mk("pk-remove@t.test")
    phone = FakePhone()
    c = _enrol(uid, phone)
    pid = A.db_row("SELECT id FROM passkeys WHERE user_id=?", (uid,))["id"]
    tok = _token(c, "/settings")
    c.post(f"/passkey/{pid}/delete", data={"csrf_token": tok})
    assert A.db_row("SELECT id FROM passkeys WHERE id=?", (pid,)) is None
    r, got = _try_login(phone)
    assert got is None


def test_nobody_can_remove_someone_elses_device():
    owner = _mk("pk-owner@t.test")
    other = _mk("pk-other@t.test")
    _enrol(owner, FakePhone())
    pid = A.db_row("SELECT id FROM passkeys WHERE user_id=?", (owner,))["id"]
    c = _logged_in(other)
    tok = _token(c, "/settings")
    c.post(f"/passkey/{pid}/delete", data={"csrf_token": tok})
    assert A.db_row("SELECT id FROM passkeys WHERE id=?", (pid,)) is not None


# ── القفل مع كل فتحة (٢٠ ديسمبر) ──
# ‏صاحب المشروع: "عايز كل ما اخش ياخد بصمة الوش". الجهاز اللي متفعّل عليه
# Face ID بيطلبه مع كل فتحة جديدة للموقع (زي اللوجو: sessionStorage)، مش
# مع كل لينك جوّه نفس الفتحة.

def test_signed_in_pages_carry_the_face_id_lock():
    uid = _mk("pk-lock@t.test")
    html = _logged_in(uid).get("/settings").get_data(as_text=True)
    assert "data-face-lock" in html, "no lock screen on a signed-in page"
    assert "data-passkey-unlock" in html
    assert 'href="/logout"' in html.split("data-face-lock", 1)[1], "no way back to the password"
    assert "/static/js/passkey.js" in html


def test_visitors_get_no_lock():
    html = A.app.test_client().get("/").get_data(as_text=True)
    assert "data-face-lock" not in html


def test_face_id_sign_in_says_which_account():
    # ‏شاشة القفل بتقارن: لو نفس الحساب بتختفي، لو حساب تاني بتروح لصفحته.
    uid = _mk("pk-which@t.test")
    phone = FakePhone()
    _enrol(uid, phone)
    r, _ = _try_login(phone)
    assert r.get_json().get("uid") == uid, r.get_json()


def test_settings_rows_name_their_key():
    # ‏لما العميل يشيل الجهاز ده من الإعدادات، القفل لازم يتشال من عليه كمان،
    # وإلا هيفضل يطلب بصمة مابقتش متسجّلة.
    uid = _mk("pk-rowkey@t.test")
    phone = FakePhone()
    c = _enrol(uid, phone)
    html = c.get("/settings").get_data(as_text=True)
    assert 'data-credential="%s"' % _b64(phone.cred_id) in html


if __name__ == "__main__":
    tests = [(n, f) for n, f in list(globals().items())
             if n.startswith("test_") and callable(f)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print("PASS", name)
        except Exception as e:  # noqa: BLE001
            failed += 1
            print("FAIL", name, "--", repr(e)[:300])
    print("\n%d passed, %d failed" % (len(tests) - failed, failed))
    sys.exit(1 if failed else 0)
