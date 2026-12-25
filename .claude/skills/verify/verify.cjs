// ‏يشغّل الموقع محليًا بداتا وهمية (serve.py) ويجرّب عليه أربع حاجات
// بمقاس موبايل وديسكتوب: الدخول، عمل خطة، المعاينة، الحجز.
//
//   node .claude/skills/verify/verify.cjs [--out فولدر الصور]
//
// ‏بيقع (exit 1) لو أي خطوة ماوصلتش لصفحتها، أو أي صفحة فيها: خطأ جافاسكربت،
// رد ٥٠٠ من السيرفر، أو سكرول بالعرض. الصور بتتحفظ في الحالتين.
const { chromium, devices } = require("playwright");
const { spawn } = require("child_process");
const http = require("http");
const net = require("net");
const fs = require("fs");
const path = require("path");

const arg = (name, dflt) => {
  const i = process.argv.indexOf("--" + name);
  return i > 0 ? process.argv[i + 1] : dflt;
};
const OUT = path.resolve(arg("out", path.join(require("os").tmpdir(), "nutrax-verify")));
let BASE = "";                                    // ‏بيتحدد من freePort()
const PASS = "verify-pass-123";                    // ‏نفسه في serve.py
const ADMIN = "admin@nutrax.com";
const CLIENT = "verify-client@example.test";

// ‏السيرفر السحابي توقيته "UTC"، و/me/timezone بيرفضه (عايز "قارة/مدينة")،
// ومفيش عميل حقيقي كده. فالمتصفح بتوقيت القاهرة.
const TZ = "Africa/Cairo";

// ‏bookIn: بعد كام يوم. المقاسين شغالين مع بعض، فكل واحد بيحجز يوم غير التاني.
const SCREENS = [
  { name: "mobile", context: { ...devices["iPhone 13"], defaultBrowserType: undefined }, bookIn: 1 },
  { name: "desktop", context: { viewport: { width: 1280, height: 800 } }, bookIn: 2 },
];

const problems = [];
const results = [];

// ‏بورت فاضي كل مرة: بورت ثابت عليه سيرفر قديم كان هيخلّي الفحص يعدّي على
// كود قديم من غير ما حد ياخد باله.
const freePort = () => new Promise((res, rej) => {
  const s = net.createServer().on("error", rej);
  s.listen(0, "127.0.0.1", () => { const { port } = s.address(); s.close(() => res(port)); });
});

function startServer(port) {
  const proc = spawn("python3", [path.join(__dirname, "serve.py"), String(port)],
                     { stdio: ["ignore", "pipe", "pipe"] });
  let log = "";
  proc.stdout.on("data", d => (log += d));
  proc.stderr.on("data", d => (log += d));
  proc.getLog = () => log;
  return proc;
}

async function waitForServer(proc) {
  for (let i = 0; i < 120; i++) {
    if (proc.exitCode !== null) break;
    const up = proc.getLog().includes("READY") && await new Promise(res => {
      http.get(BASE + "/health", r => { r.resume(); res(r.statusCode < 500); })
          .on("error", () => res(false));
    });
    if (up) return;
    await new Promise(r => setTimeout(r, 500));
  }
  throw new Error("السيرفر ماقامش:\n" + proc.getLog().slice(-2000));
}

// ‏كل صفحة بتتراقب من أول ما تتفتح: خطأ الجافاسكربت بيحصل ساعة التحميل.
function watch(page, screen) {
  const at = () => `[${screen}] ${page.url().replace(BASE, "")}`;
  page.on("pageerror", e => problems.push(`${at()} خطأ جافاسكربت: ${e.message}`));
  page.on("console", m => {
    if (m.type() !== "error") return;
    // ‏خطوط Google وFont Awesome بتتقفل في شبكة الجلسة السحابية. ده مش عطل
    // في الموقع، فبيتعدّى -- بس أي رابط من الموقع نفسه لأ.
    const url = (m.location() || {}).url || "";
    if (/Failed to load resource/.test(m.text()) && !url.startsWith(BASE)) return;
    problems.push(`${at()} console: ${m.text()} ${url}`);
  });
  page.on("response", r => {
    if (r.url().startsWith(BASE) && r.status() >= 500)
      problems.push(`${at()} السيرفر رد ${r.status()} على ${r.url().replace(BASE, "")}`);
  });
}

async function check(page, screen, step) {
  await page.waitForLoadState("load");
  // ‏الـsplash بيغطّي أول فتحة ~٢ ثانية، والصورة قبله بتطلع شاشة سودا.
  await page.waitForFunction(() => !document.getElementById("nxSplash"), null, { timeout: 10000 });
  await page.waitForTimeout(400);                  // ‏الأنيميشن والـJS بعد التحميل
  const over = await page.evaluate(() => {
    const w = document.documentElement.clientWidth;
    if (document.documentElement.scrollWidth <= w + 1) return null;
    // ‏مين اللي طالع برّه: أكتر عنصر ظاهر حافته بعيدة عن الشاشة.
    let worst = null, by = 1;
    for (const e of document.body.querySelectorAll("*")) {
      if (e.closest(".sidebar")) continue;         // ‏درج الموبايل مستخبي برّه بالقصد
      const r = e.getBoundingClientRect(), out = Math.max(r.right - w, -r.left);
      if (r.width && r.height && out > by) { worst = e; by = out; }
    }
    return `${document.documentElement.scrollWidth}px على ${w}px` +
           (worst ? `: ${worst.outerHTML.slice(0, 90)}` : "");
  });
  if (over) problems.push(`[${screen}] ${step}: سكرول بالعرض ${over}`);
  // ‏صورتين: الشاشة زي ما العميل شايفها (الأشرطة الثابتة بتغطّي إيه؟)،
  // والصفحة كلها.
  await page.screenshot({ path: path.join(OUT, `${screen}-${step}.png`) });
  await page.screenshot({ path: path.join(OUT, `${screen}-${step}-full.png`), fullPage: true });
}

async function login(page, email) {
  await page.goto(BASE + "/login");
  await page.fill("#f_email", email);
  await page.fill("#f_password", PASS);
  await Promise.all([page.waitForURL(u => !u.pathname.startsWith("/login"), { timeout: 20000 }),
                     page.click('#loginForm button[type="submit"]')]);
}

const FLOWS = [
  ["login", async (page, s) => {
    await page.goto(BASE + "/login");
    await check(page, s, "1-login");
    await login(page, ADMIN);
    if (!page.url().includes("/dashboard")) throw new Error("الأدمن وصل لـ " + page.url());
    // ‏أول دخول بيحفظ توقيت المتصفح وبيعيد تحميل اللوحة مرة.
    await page.waitForFunction(tz => (document.querySelector(".dash") || { dataset: {} }).dataset.tz === tz,
                               TZ, { timeout: 15000 });
    await check(page, s, "2-dashboard");
  }],
  ["generate", async (page, s) => {
    await page.goto(BASE + "/generate");
    await page.fill("#nameField", "عميل تجريبي");
    await page.selectOption("#genderField", { index: 1 });
    await page.fill("#ageField", "34");
    await page.fill("#hField", "165");
    await page.fill("#wField", "82");
    await check(page, s, "3-generate");
    await Promise.all([page.waitForURL("**/preview", { timeout: 90000 }),
                       page.click("#wzSubmit")]);
  }],
  ["preview", async (page, s) => {
    const tabs = page.locator('[role="tab"]');
    if (await tabs.count() < 7) throw new Error("المعاينة فيها " + await tabs.count() + " تاب، مش ٧ أيام");
    await tabs.nth(1).click();
    if (await tabs.nth(1).getAttribute("aria-selected") !== "true")
      throw new Error("تاب اليوم التاني مااتفتحش");
    if (!(await page.locator('[role="tabpanel"]:visible').count()))
      throw new Error("مفيش يوم ظاهر في المعاينة");
    await check(page, s, "4-preview");
  }],
  ["booking", async (page, s) => {
    await page.goto(BASE + "/logout");
    await login(page, CLIENT);
    await check(page, s, "5-client-home");
    const days = SCREENS.find(x => x.name === s).bookIn;
    const day = new Date(Date.now() + days * 864e5).toISOString().slice(0, 10);
    await page.goto(`${BASE}/book?date=${day}`);
    // ‏الفحص قبل الضغط: صفحة مكسورة بتوقّع الضغطة، والسبب الحقيقي مابيتقالش.
    await check(page, s, "6-book");
    await page.locator(".bk-slot").first().click();
    await Promise.all([page.waitForURL(/\/book\/\d+/, { timeout: 20000 }),
                       page.click('form[action="/book"] button[type="submit"]')]);
    await check(page, s, "7-booked");
  }],
];

(async () => {
  fs.rmSync(OUT, { recursive: true, force: true });
  fs.mkdirSync(OUT, { recursive: true });
  const port = await freePort();
  BASE = `http://127.0.0.1:${port}`;
  const server = startServer(port);
  let browser;
  try {
    await waitForServer(server);
    browser = await chromium.launch();
    await Promise.all(SCREENS.map(async ({ name, context }) => {
      const ctx = await browser.newContext({ locale: "ar-EG", timezoneId: TZ, ...context });
      const page = await ctx.newPage();
      page.setDefaultTimeout(10000);
      watch(page, name);
      for (const [flow, run] of FLOWS) {
        const mine = () => problems.filter(p => p.startsWith(`[${name}]`)).length;
        const before = mine();
        try {
          await run(page, name);
        } catch (e) {
          problems.push(`[${name}] ${flow}: ${e.message.split("\n")[0]} (الصفحة: ${page.url()})`);
          await page.screenshot({ path: path.join(OUT, `${name}-FAILED-${flow}.png`) }).catch(() => {});
        }
        results.push(`${mine() === before ? "✓" : "✗"} ${name.padEnd(8)} ${flow}`);
      }
      await ctx.close();
    }));
  } catch (e) {
    problems.push(e.message);
  } finally {
    if (browser) await browser.close();
    server.kill();
    // ‏القاعدة المؤقتة اللي serve.py عملها (الاسم بيتأكد منه قبل المسح).
    const db = (server.getLog().match(/^READY \d+ (.+)$/m) || [])[1];
    if (db && path.basename(path.dirname(db)).startsWith("nutrax-verify-"))
      fs.rmSync(path.dirname(db), { recursive: true, force: true });
  }
  console.log(results.join("\n"));
  console.log(`\nالصور: ${OUT}`);
  if (problems.length) {
    console.log(`\n${problems.length} مشكلة:`);
    for (const p of problems) console.log("  - " + p);
    const tail = server.getLog().split("\n").filter(l => /Traceback|Error|" 5\d\d /.test(l)).slice(-15);
    if (tail.length) console.log("\nمن سجل السيرفر:\n" + tail.join("\n"));
    process.exit(1);
  }
  console.log("كله نجح.");
})();
