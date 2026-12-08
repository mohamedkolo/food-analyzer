/* NX launch splash: about 2.4 s, tap to skip. App: once per launch. Browser: first visit on the device only. */
(function () {
  // Installed app (home-screen PWA / Play Store TWA): once per app launch (sessionStorage).
  // Normal browser tab (Safari, Chrome): once per device, on the first visit only (localStorage),
  // so a returning visitor or a visitor from Google is never delayed again. If the browser blocks
  // localStorage (Safari private mode), it falls back to once per tab.
  var app = (window.matchMedia && matchMedia('(display-mode: standalone)').matches) ||
            (window.navigator && navigator.standalone === true);
  var store = function (kind) { try { return window[kind]; } catch (e) { return null; } };
  try {
    var area = app ? store('sessionStorage') : (store('localStorage') || store('sessionStorage'));
    if (area) {
      if (area.getItem('nx_splash')) return;
      area.setItem('nx_splash', '1');
    }
  } catch (e) {}
  var reduce = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
  // The owner asked (8 Dec 2026, with a reference video) for the logo to be "built" on screen:
  // construction lines, then the NX outline draws, then it fills, then the name comes in.
  // The outline is the official icon's own contour (LOGO_PTS in landing.html, the same trace the
  // 3D scene extrudes), thinned where points were collinear -- not a redrawing that looks like it.
  // Every element's resting style is the finished logo; the keyframes only hold the earlier
  // states, so "reduce motion" (animation:none) lands straight on the finished lockup.
  var NX = 'M150.2 175.4 139.8 177.5 132.4 180.1 125.4 183.8 116.7 190 110.8 195.6 106 202.1 102.1 208.9 99.2 216.2 98.1 221.4 97.1 232.2 97 325.4 97.3 330.8 97.9 333.1 99.3 334.8 103.9 335.9 140.6 336 146.1 335.9 148.6 335.5 150.4 334.6 151.5 332.8 152 327.7 152 251.5 152.4 246 153.5 240.8 155.8 236.1 158.8 231.8 162.8 228.3 167.2 225.5 172 223.4 177.1 222 187.9 221 196.2 221.6 201.2 223 208.2 226.4 214.6 231.6 283.5 313.1 290.8 321.3 296.9 326.4 299.3 327.5 304.4 328.7 309.8 328.4 312.3 327.8 316.9 325.4 331.4 312.7 335.7 310.4 337.8 310.6 339.8 311.8 357.3 332.3 361.4 335.1 366.6 335.9 400.5 336 408.5 335.7 410.2 335.1 410.9 334 410.3 332.4 386.7 303 349.4 259.2 348 257.1 347.3 254.8 347.7 252.6 350.7 248.4 408.4 190.5 410.8 187 410.3 185.9 408.6 185.3 400.6 185 352.6 185 344.5 185.8 342.1 186.8 337.9 190.2 305.9 222.1 302.5 226.1 301.8 228.2 302.2 230.3 303.4 232.4 337.1 274.8 341.7 281.3 342.5 283.5 342.4 285.5 341.3 287 339.6 287.4 337.6 286.7 333.9 283.1 296.1 236.7 262 197.2 253.9 189.9 247.3 185.3 240.4 181.6 235.6 179.6 225.5 176.7 217.6 175.4 158.5 175Z';
  var st = document.createElement('style');
  st.textContent =
    '#nxSplash{position:fixed;inset:0;z-index:2147483000;background:#040507;display:flex;align-items:center;justify-content:center;opacity:1;transition:opacity .45s ease}' +
    '#nxSplash.out{opacity:0;pointer-events:none}' +
    '#nxSplash svg{width:min(78vw,360px);height:auto;overflow:visible}' +
    '#nxSplash .gd{fill:none;stroke:#62DF50;stroke-width:1;stroke-dasharray:1;opacity:0;animation:nxgd 1.7s ease both}' +
    '#nxSplash .hd{fill:#040507;stroke:#62DF50;stroke-width:1.5;opacity:0;animation:nxhd 1.6s ease both}' +
    '#nxSplash .mk{fill:#62DF50;fill-opacity:1;stroke:#62DF50;stroke-width:3;stroke-linejoin:round;stroke-dasharray:1;stroke-dashoffset:0;' +
      'transform-box:fill-box;transform-origin:50% 50%;animation:nxdraw 1s cubic-bezier(.6,0,.3,1) .25s both,nxfill .4s ease-out 1.15s both}' +
    '#nxSplash .lt{font:800 40px system-ui,-apple-system,"Segoe UI",sans-serif;fill:#fff;text-anchor:middle;animation:nxlt .45s cubic-bezier(.2,.8,.2,1) both}' +
    '#nxSplash .lt.g{fill:#62DF50}' +
    '@keyframes nxgd{0%{opacity:.55;stroke-dashoffset:1}30%{opacity:.55;stroke-dashoffset:0}70%{opacity:.4;stroke-dashoffset:0}100%{opacity:0;stroke-dashoffset:0}}' +
    '@keyframes nxhd{0%,12%{opacity:0}22%,70%{opacity:1}100%{opacity:0}}' +
    '@keyframes nxdraw{from{stroke-dashoffset:1;fill-opacity:0}to{stroke-dashoffset:0;fill-opacity:0}}' +
    '@keyframes nxfill{from{fill-opacity:0;transform:scale(1)}55%{transform:scale(1.045)}to{fill-opacity:1;transform:scale(1)}}' +
    '@keyframes nxlt{from{opacity:0;transform:translateY(16px)}to{opacity:1;transform:none}}' +
    '@media (prefers-reduced-motion:reduce){#nxSplash *{animation:none}}';
  document.head.appendChild(st);
  // Guides: the logo's cap and base lines, its two outer verticals, the arch's circle and the
  // X stroke's diagonal -- the lines the mark is actually built on, staggered like a sketch.
  var gd = function (tag, attrs, delay) {
    return '<' + tag + ' class="gd" pathLength="1" ' + attrs + ' style="animation-delay:' + delay + 's"/>';
  };
  var guides =
    gd('line', 'x1="40" y1="175" x2="468" y2="175"', 0) +
    gd('line', 'x1="40" y1="336" x2="468" y2="336"', .06) +
    gd('line', 'x1="97" y1="120" x2="97" y2="380"', .12) +
    gd('line', 'x1="411" y1="120" x2="411" y2="380"', .18) +
    gd('circle', 'cx="187" cy="265" r="90"', .2) +
    gd('line', 'x1="286" y1="350" x2="426" y2="170"', .28);
  var handles = '';
  [[97, 175], [411, 175], [97, 336], [411, 336]].forEach(function (p, i) {
    handles += '<rect class="hd" x="' + (p[0] - 5) + '" y="' + (p[1] - 5) + '" width="10" height="10" style="animation-delay:' + (i * .05) + 's"/>';
  });
  var word = '';
  'NUTRAX'.split('').forEach(function (ch, i) {
    word += '<text class="lt' + (ch === 'X' ? ' g' : '') + '" x="' + (254 + (i - 2.5) * 46) + '" y="420" style="animation-delay:' + (1.4 + i * .07).toFixed(2) + 's">' + ch + '</text>';
  });
  var o = document.createElement('div');
  o.id = 'nxSplash'; o.setAttribute('aria-hidden', 'true');
  o.innerHTML = '<svg viewBox="40 120 428 320" focusable="false">' + guides + handles +
    '<path class="mk" pathLength="1" d="' + NX + '"/>' + word + '</svg>';
  (document.body || document.documentElement).appendChild(o);
  var done = false;
  function hide() { if (done) return; done = true; o.classList.add('out'); setTimeout(function () { o.remove(); st.remove(); }, 520); }
  o.addEventListener('click', hide);
  setTimeout(hide, reduce ? 700 : 2400);
})();
