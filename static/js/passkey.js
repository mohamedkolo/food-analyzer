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
  if (!window.PublicKeyCredential || !navigator.credentials) return;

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

  // ── الدخول ──
  document.querySelectorAll('[data-passkey-login]').forEach(function (btn) {
    var wrap = btn.closest('[data-passkey-wrap]');
    if (wrap) wrap.hidden = false;
    var box = document.getElementById(btn.getAttribute('aria-describedby'));
    btn.addEventListener('click', function () {
      var csrf = btn.dataset.csrf;
      btn.disabled = true;
      say(box, '');
      post('/passkey/login/options', csrf).then(function (o) {
        o.challenge = toBuf(o.challenge);
        (o.allowCredentials || []).forEach(function (c) { c.id = toBuf(c.id); });
        return navigator.credentials.get({ publicKey: o });
      }).then(function (c) {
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
        location.href = j.next || '/dashboard';
      }).catch(function (e) {
        btn.disabled = false;
        say(box, failText(btn, e), true);
      });
    });
  });

  // ── تفعيل على الجهاز ده (من الإعدادات) ──
  document.querySelectorAll('[data-passkey-add]').forEach(function (btn) {
    btn.hidden = false;
    var off = document.querySelector('[data-passkey-unsupported]');
    if (off) off.hidden = true;
    var box = document.getElementById(btn.getAttribute('aria-describedby'));
    btn.addEventListener('click', function () {
      var csrf = btn.dataset.csrf;
      btn.disabled = true;
      say(box, '');
      post('/passkey/register/options', csrf).then(function (o) {
        o.challenge = toBuf(o.challenge);
        o.user.id = toBuf(o.user.id);
        (o.excludeCredentials || []).forEach(function (c) { c.id = toBuf(c.id); });
        return navigator.credentials.create({ publicKey: o });
      }).then(function (c) {
        return post('/passkey/register', csrf, {
          id: c.id, rawId: toB64(c.rawId), type: c.type,
          response: {
            clientDataJSON: toB64(c.response.clientDataJSON),
            attestationObject: toB64(c.response.attestationObject),
            transports: c.response.getTransports ? c.response.getTransports() : []
          }
        });
      }).then(function () {
        location.reload();
      }).catch(function (e) {
        btn.disabled = false;
        say(box, failText(btn, e), true);
      });
    });
  });
})();
