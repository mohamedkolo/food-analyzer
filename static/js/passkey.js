/* ‏الدخول بالبصمة أو Face ID (Passkeys). السيرفر في passkeys.py.
 *
 * ‏المتصفح بيدّينا ويستلم بايتات (ArrayBuffer)، والسيرفر بيتكلم JSON
 * بـ base64url، فكل اللي هنا تقريبًا تحويل بين الاتنين.
 *
 * ‏الأزرار مخفية في الصفحة، والملف ده بيظهّرها بس لو المتصفح بيدعم
 * Passkeys -- زرار بيقول "ادخل بالبصمة" ومش بيعمل حاجة أسوأ من مفيش زرار.
 */
(function () {
  'use strict';
  // ‏صفحة الدخول نفسها بتطلب كلمة السر أو البصمة، فاللي عدّى منها في التاب
  // ده اتأكدنا منه خلاص -- مانطلبش Face ID تاني أول ما يوصل للوحة التحكم.
  if (document.querySelector('[data-passkey-login]')) {
    try { sessionStorage.setItem('nx_unlocked', '1'); } catch (e) {}
  }
  if (!window.PublicKeyCredential || !navigator.credentials) return;

  // ‏الجهاز ده عليه بصمة لأنهي حساب (شاشة القفل في base.html بتقرا دول).
  function remember(credId, uid) {
    try {
      localStorage.setItem('nx_pk', credId);
      if (uid) localStorage.setItem('nx_pk_uid', String(uid));
      sessionStorage.setItem('nx_unlocked', '1');
    } catch (e) {}
  }

  function toBuf(s) {
    s = s.replace(/-/g, '+').replace(/_/g, '/');
    while (s.length % 4) s += '=';
    var bin = atob(s), out = new Uint8Array(bin.length);
    for (var i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out.buffer;
  }
  function toB64(buf) {
    var b = new Uint8Array(buf), s = '';
    for (var i = 0; i < b.length; i++) s += String.fromCharCode(b[i]);
    return btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  }
  function post(url, csrf, body) {
    return fetch(url, {
      method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
      body: JSON.stringify(body || {})
    }).then(function (r) {
      return r.json().catch(function () { return { ok: false }; }).then(function (j) {
        if (!r.ok || j.ok === false) throw new Error(j.error || '');
        return j;
      });
    });
  }
  function say(box, text, bad) {
    if (!box) return;
    box.textContent = text;
    box.hidden = !text;
    box.classList.toggle('bad', !!bad);
  }
  // ‏العميل لو داس "إلغاء" في نافذة Face ID ده مش غلط، فمابنقولش "حصلت مشكلة".
  function failText(btn, e) {
    if (e && e.name === 'NotAllowedError') return btn.dataset.cancelled || '';
    if (e && e.name === 'InvalidStateError') return btn.dataset.already || '';
    return (e && e.message) || btn.dataset.failed || '';
  }

  // ‏التوقيع بالبصمة: allow = مفتاح بعينه (شاشة القفل) أو فاضي (الموبايل
  // يعرض الحسابات اللي عنده).
  function signIn(csrf, allow) {
    var cred;
    return post('/passkey/login/options', csrf).then(function (o) {
      o.challenge = toBuf(o.challenge);
      if (allow) o.allowCredentials = [{ type: 'public-key', id: toBuf(allow) }];
      else (o.allowCredentials || []).forEach(function (c) { c.id = toBuf(c.id); });
      return navigator.credentials.get({ publicKey: o });
    }).then(function (c) {
      cred = c;
      return post('/passkey/login', csrf, {
        id: c.id, rawId: toB64(c.rawId), type: c.type,
        response: {
          clientDataJSON: toB64(c.response.clientDataJSON),
          authenticatorData: toB64(c.response.authenticatorData),
          signature: toB64(c.response.signature),
          userHandle: c.response.userHandle ? toB64(c.response.userHandle) : null
        }
      });
    }).then(function (j) {
      remember(cred.id, j.uid);
      return j;
    });
  }

  // ── الدخول ──
  document.querySelectorAll('[data-passkey-login]').forEach(function (btn) {
    var wrap = btn.closest('[data-passkey-wrap]');
    if (wrap) wrap.hidden = false;
    var box = document.getElementById(btn.getAttribute('aria-describedby'));
    btn.addEventListener('click', function () {
      btn.disabled = true;
      say(box, '');
      signIn(btn.dataset.csrf).then(function (j) {
        location.href = j.next || '/dashboard';
      }).catch(function (e) {
        btn.disabled = false;
        say(box, failText(btn, e), true);
      });
    });
  });

  // ── شاشة القفل (base.html) ──
  var lock = document.querySelector('[data-face-lock]');
  if (lock && !lock.hidden) {
    var ubtn = lock.querySelector('[data-passkey-unlock]');
    var ubox = document.getElementById(ubtn.getAttribute('aria-describedby'));
    // ‏اللي ورا القفل مايتوصلّوش بالـTab ولا قارئ الشاشة.
    var behind = Array.prototype.filter.call(document.body.children, function (el) {
      return el !== lock && el.tagName !== 'SCRIPT' && el.tagName !== 'STYLE' && el.id !== 'nxSplash';
    });
    behind.forEach(function (el) { el.inert = true; });
    var unlock = function (quiet) {
      ubtn.disabled = true;
      say(ubox, '');
      var key = '';
      try { key = localStorage.getItem('nx_pk') || ''; } catch (e) {}
      signIn(ubtn.dataset.csrf, key).then(function (j) {
        if (String(j.uid) !== lock.dataset.uid) { location.href = j.next || '/dashboard'; return; }
        behind.forEach(function (el) { el.inert = false; });
        lock.hidden = true;
        document.documentElement.style.overflow = '';
      }).catch(function (e) {
        ubtn.disabled = false;
        ubtn.focus();
        // ‏أول محاولة بتبدأ لوحدها؛ لو المتصفح رفضها من غير ضغطة (Safari
        // ساعات بيطلب ضغطة) أو العميل لغاها، الزرار موجود من غير رسالة غلط.
        // ‏بعد ضغطة: المتصفح بيدّي نفس الغلط للإلغاء وللبصمة اللي مش
        // متسجّلة، فبنقول الاتنين في جملة واحدة بدل ما الزرار يبان ميّت.
        if (quiet) return;
        say(ubox, (e && e.name !== 'NotAllowedError' && e.message) || ubtn.dataset.failed, true);
      });
    };
    ubtn.addEventListener('click', function () { unlock(false); });
    lock.focus();
    unlock(true);
  }

  // ── تفعيل على الجهاز ده (من الإعدادات) ──
  document.querySelectorAll('[data-passkey-add]').forEach(function (btn) {
    btn.hidden = false;
    var off = document.querySelector('[data-passkey-unsupported]');
    if (off) off.hidden = true;
    var box = document.getElementById(btn.getAttribute('aria-describedby'));
    btn.addEventListener('click', function () {
      var csrf = btn.dataset.csrf, made = '';
      btn.disabled = true;
      say(box, '');
      post('/passkey/register/options', csrf).then(function (o) {
        o.challenge = toBuf(o.challenge);
        o.user.id = toBuf(o.user.id);
        (o.excludeCredentials || []).forEach(function (c) { c.id = toBuf(c.id); });
        return navigator.credentials.create({ publicKey: o });
      }).then(function (c) {
        made = c.id;
        return post('/passkey/register', csrf, {
          id: c.id, rawId: toB64(c.rawId), type: c.type,
          response: {
            clientDataJSON: toB64(c.response.clientDataJSON),
            attestationObject: toB64(c.response.attestationObject),
            transports: c.response.getTransports ? c.response.getTransports() : []
          }
        });
      }).then(function () {
        remember(made, btn.dataset.uid);
        location.reload();
      }).catch(function (e) {
        btn.disabled = false;
        say(box, failText(btn, e), true);
      });
    });
  });

  // ── شيل الجهاز ده من الإعدادات = يتشال القفل من عليه ──
  document.querySelectorAll('form[data-credential]').forEach(function (f) {
    f.addEventListener('submit', function () {
      try {
        if (localStorage.getItem('nx_pk') === f.dataset.credential) {
          localStorage.removeItem('nx_pk');
          localStorage.removeItem('nx_pk_uid');
        }
      } catch (e) {}
    });
  });
})();
