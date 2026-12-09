/* NX launch splash: about 1.8 s, tap to skip. Once per open of the site, in the browser and the app. */
(function () {
  // The owner (8 Dec 2026): the logo should play every time the site is opened, signed in or
  // not -- it used to be the first visit on the device only (localStorage). But not on every
  // link inside that visit, and not when coming back to a tab left open in the background.
  // That is exactly sessionStorage's life: one tab, cleared when it closes, kept when a phone
  // restores the tab. If storage is blocked, the splash just plays (it is tap to skip).
  var area = null;
  try { area = window.sessionStorage; } catch (e) {}
  try {
    if (area) {
      if (area.getItem('nx_splash')) return;
      area.setItem('nx_splash', '1');
    }
  } catch (e) {}
  var reduce = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
  // The owner asked (8 Dec 2026, with a reference video) for the logo to be "built" on screen:
  // construction lines, then the NX outline draws, then it fills, then the name comes in.
  // The outline is the official icon's own contour (LOGO_PTS in landing.html, the same trace the
  // 3D scene extrudes) -- not a redrawing that looks like it. That trace came off a 512 px
  // bitmap and zig-zags a little; scaled up on the splash the owner saw it as "pixelated", so it is
  // averaged over a few neighbours here (never across the mark's real corners) before thinning.
  // The whole build runs in 1.8 s. At 2.4 s the owner liked it but said the site should open
  // faster (8 Dec 2026), so every beat was halved to 1.2 s; then "too fast, a bit slower -- it is
  // the site itself that should open fast" (9 Dec), so every beat is 1.5x the 1.2 s version.
  // Every element's resting style is the finished logo; the keyframes only hold the earlier
  // states, so "reduce motion" (animation:none) lands straight on the finished lockup.
  var NX = 'M150.3 175.8 142.4 177.2 134.9 179.5 127.8 182.8 123.3 185.5 119 188.6 113 194 109.5 198 107.8 200.1 106.3 202.2 103.7 206.8 102.5 209.1 100.5 213.9 99.1 219 98.1 224.2 97.3 232.3 97 240.7 97.1 328.1 97.3 330.8 97.9 333.1 99.3 334.8 101.4 335.6 104 335.8 140.5 336 146.1 335.9 148.6 335.5 150.4 334.6 151.5 332.8 151.9 330.4 152 327.6 152 262.8 152.1 254.4 152.6 248.9 153 246.3 154.4 241.2 155.3 238.8 156.5 236.5 157.9 234.4 159.5 232.4 163.2 228.9 167.5 226.1 172.2 224 177.3 222.5 182.5 221.7 187.9 221.4 193.3 221.8 195.9 222.3 200.9 223.6 203.4 224.6 208 227.1 210.2 228.6 214.3 232 218.1 235.8 223.6 242 285.4 315.1 291 320.9 295.2 324.1 297.4 325.4 299.7 326.4 302.1 327.1 304.6 327.5 307 327.6 309.5 327.3 311.9 326.6 314.3 325.7 316.6 324.6 321 321.7 333.5 311.2 335.7 310.4 337.8 310.6 339.8 311.8 341.6 313.6 353.9 328 357.8 331.3 359.9 332.6 362.2 333.7 364.5 334.6 367 335.2 372.3 335.9 400.4 336 406 335.9 408.5 335.7 410.2 335.1 410.9 334 410.3 332.4 409 330.4 388.4 305.1 349.5 259.2 348 257.1 347.3 254.8 347.7 252.6 348.9 250.5 350.7 248.4 408.4 190.5 410 188.7 410.8 187 410.3 185.9 408.6 185.3 406.2 185.1 358.3 185 352.8 185.3 350.1 185.7 345 187.1 340.3 189.3 338.1 190.8 333.9 194.2 311.9 216.1 304.2 224.1 302.5 226.1 301.8 228.2 302.2 230.3 303.4 232.4 333.7 270.6 338.6 277 341.7 281.3 342.5 283.5 342.4 285.5 341.3 287 339.6 287.4 337.6 286.7 335.7 285.1 297.8 238.8 282 220 267.5 203.4 261.8 197.5 257.9 193.7 253.7 190.2 247.2 185.7 240.3 181.9 233 179 225.4 177 217.4 175.7 212 175.3 203.6 175 169.8 175 158.5 175.1Z';
  var st = document.createElement('style');
  st.textContent =
    '#nxSplash{position:fixed;inset:0;z-index:2147483000;background:#040507;display:flex;align-items:center;justify-content:center;opacity:1;transition:opacity .35s ease}' +
    '#nxSplash.out{opacity:0;pointer-events:none}' +
    '#nxSplash svg{width:min(78vw,360px);height:auto;overflow:visible}' +
    '#nxSplash .gd{fill:none;stroke:#62DF50;stroke-width:1;stroke-dasharray:1;opacity:0;animation:nxgd 1.28s ease both}' +
    '#nxSplash .hd{fill:#040507;stroke:#62DF50;stroke-width:1.5;opacity:0;animation:nxhd 1.2s ease both}' +
    '#nxSplash .mk{fill:#62DF50;fill-opacity:1;stroke:#62DF50;stroke-width:3;stroke-linejoin:round;stroke-dasharray:1;stroke-dashoffset:0;' +
      'transform-box:fill-box;transform-origin:50% 50%;animation:nxdraw .75s cubic-bezier(.6,0,.3,1) .15s both,nxfill .38s ease-out .87s both}' +
    '#nxSplash .lt{font:800 40px system-ui,-apple-system,"Segoe UI",sans-serif;fill:#fff;text-anchor:middle;animation:nxlt .42s cubic-bezier(.2,.8,.2,1) both}' +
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
    gd('line', 'x1="40" y1="336" x2="468" y2="336"', .05) +
    gd('line', 'x1="97" y1="120" x2="97" y2="380"', .09) +
    gd('line', 'x1="411" y1="120" x2="411" y2="380"', .14) +
    gd('circle', 'cx="187" cy="265" r="90"', .15) +
    gd('line', 'x1="286" y1="350" x2="426" y2="170"', .21);
  var handles = '';
  [[97, 175], [411, 175], [97, 336], [411, 336]].forEach(function (p, i) {
    handles += '<rect class="hd" x="' + (p[0] - 5) + '" y="' + (p[1] - 5) + '" width="10" height="10" style="animation-delay:' + (i * .05) + 's"/>';
  });
  var word = '';
  'NUTRAX'.split('').forEach(function (ch, i) {
    word += '<text class="lt' + (ch === 'X' ? ' g' : '') + '" x="' + (254 + (i - 2.5) * 46) + '" y="420" style="animation-delay:' + (1.02 + i * .05).toFixed(3) + 's">' + ch + '</text>';
  });
  var o = document.createElement('div');
  o.id = 'nxSplash'; o.setAttribute('aria-hidden', 'true');
  o.innerHTML = '<svg viewBox="40 120 428 320" focusable="false">' + guides + handles +
    '<path class="mk" pathLength="1" d="' + NX + '"/>' + word + '</svg>';
  (document.body || document.documentElement).appendChild(o);
  var done = false;
  function hide() { if (done) return; done = true; o.classList.add('out'); setTimeout(function () { o.remove(); st.remove(); }, 400); }
  o.addEventListener('click', hide);
  setTimeout(hide, reduce ? 500 : 1800);
})();
