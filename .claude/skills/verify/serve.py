# -*- coding: utf-8 -*-
"""‏الموقع محليًا على قاعدة SQLite مؤقتة فيها داتا وهمية، لـ verify.cjs.

    python3 .claude/skills/verify/serve.py [port]

‏بيطبع "READY <port>" لما الموقع يبقى جاهز. كل تشغيل بيبدأ من قاعدة فاضية.

‏ليه المتغيّرات دي بتتشال قبل استيراد app: الجلسة ممكن يكون فيها
DATABASE_URL حقيقي (Neon)، ومن غير ما يتشال الفحص كان هيكتب عملاء
وحجوزات وهمية في قاعدة العملاء الحقيقية. ونفس الكلام للإيميل والدفع
والـpush ومفتاح Claude: الفحص مايبعتش حاجة لحد ولا يصرف فلوس.
"""

import os
import sys
import tempfile
from datetime import datetime

for var in ("DATABASE_URL", "SMTP_HOST", "SMTP_USER", "SMTP_PASS", "SMTP_FROM",
            "ADMIN_EMAIL", "ANTHROPIC_API_KEY", "GEMINI_API_KEY",
            "STRIPE_SECRET_KEY", "STRIPE_PUBLIC_KEY", "STRIPE_WEBHOOK_SECRET",
            "VAPID_PUBLIC_KEY", "VAPID_PRIVATE_KEY", "SENTRY_DSN"):
    os.environ.pop(var, None)

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 5055
DB = os.path.join(tempfile.mkdtemp(prefix="nutrax-verify-"), "verify.db")
os.environ["NUTRAX_DB"] = DB
os.environ["SECRET_KEY"] = "verify-local-key"
# ‏نفس الباسورد في verify.cjs. حساب الأدمن بيتعمل منه أول تشغيل (core.py).
os.environ["ADMIN_PASSWORD"] = "verify-pass-123"

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

import app as A                                   # noqa: E402
from werkzeug.security import generate_password_hash  # noqa: E402

CLIENT_EMAIL = "verify-client@example.test"

# ‏عميلة وهمية: مأكّدة إيميلها وعدّت على الاستبيان، فالدخول بيوصلها
# للوحة على طول من غير كود ولا استبيان.
A.db_run("INSERT INTO users (name, email, password, country, age, phone, role, "
         "active, email_verified, onboarded_at) "
         "VALUES (?,?,?,?,?,?,'client',1,1,?)",
         ("سارة تجريبية", CLIENT_EMAIL, generate_password_hash("verify-pass-123"),
          "مصر", 31, "01000000000", datetime.now()))

# ‏من غير خدمة وساعات عمل صفحة الحجز بتقول "مفيش مواعيد" ومفيش حاجة تتجرّب.
# ‏الساعات بتوقيت الأخصائي (BOOKING_TZ)، كل أيام الأسبوع ٩ الصبح لـ٩ بالليل،
# فدايمًا فيه موعد متاح بعد أقل مهلة للحجز مهما كانت الساعة.
A.db_run("INSERT INTO services (name, duration_min, price) VALUES (?,?,?)",
         ("استشارة أونلاين", 30, 30000))   # بالقرش: ٣٠٠ جنيه
for weekday in range(7):
    A.db_run("INSERT INTO availability (weekday, start_min, end_min) "
             "VALUES (?,?,?)", (weekday, 9 * 60, 21 * 60))

print("READY %d %s" % (PORT, DB), flush=True)
A.app.run(host="127.0.0.1", port=PORT, debug=False, use_reloader=False,
          threaded=True)
