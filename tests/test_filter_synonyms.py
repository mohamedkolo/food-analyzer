# -*- coding: utf-8 -*-
"""‏الفلترة الطبية: الأكل الممنوع بيتمنع بأي اسم.

‏مراجعة منظمة (٤ ديسمبر): كل صنف في كل وجبة اتربط بصنفه في جدول الأكل،
واتقارن بمجموعة الممنوع لكل حالة. القوايم بتمنع **مجموعة** ("مكسرات"،
"بقوليات"، "لحم احمر") والوجبات بتكتب **الصنف** ("لوز"، "فول"، "لحم
٢٠٠جم") -- والمطابقة نصية، فالصنف كان بيعدّي:

  ‏- اللحمة الحمرا (تكيس، روماتويد، صدفية، كوليسترول، نقرس): ~٤٠ وجبة لكل
    حالة فيها "لحم ٢٠٠جم" أو "لحم بقري مشوي".
  ‏- القولون التقرحي: لوز (٣١ وجبة)، فول، حمص، عدس، زبدة فول سوداني، بذر شيا.
  ‏- الكلى: لوز (٣٢ وجبة)، عين جمل، كاجو -- والقايمة بتمنع "مكسرات".
  ‏- الإسهال: الطعمية والفلافل (فول وحمص) -- والقايمة بتمنع الفول والحمص.
  ‏- G6PD: "عين جمل" هو الجوز الممنوع. اللاكتوز: "يوغورت". الصدفية وبعد
    المرارة: "لبن كامل" هو "حليب كامل".

Run with:  python3 tests/test_filter_synonyms.py
"""

import contextlib
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("SECRET_KEY", "test-key")
os.environ.setdefault("ADMIN_PASSWORD", "pw123456")
os.environ["NUTRAX_DB"] = "/tmp/nutrax_filter_synonyms_test.db"

with contextlib.redirect_stdout(io.StringIO()):
    import app as A  # noqa: E402,F401
import meal_database as M  # noqa: E402

BANNED = {
    # ‏لحمة حمرا باسمها
    "تكيس": ["🥩 لحم 200جم", "🍖 لحم مشوي 120جم", "🥩 لحم بقرى مشوى 150جم", "🥩 ستيك 200جم", "🍖 لحم ضأن 150جم"],
    "روماتويد": ["🥩 لحم 200جم", "🥩 لحم بقري قليل الدهن 150جم", "🍢 كفتة 150جم"],
    "صدفية": ["🥩 لحم 200جم", "🥛 لبن كامل 200مل", "🥛 لبن 200مل"],
    "كوليسترول": ["🥩 لحم 200جم"],
    "نقرس": ["🥩 لحم 200جم"],
    # ‏مكسرات وبقوليات وبذور بأسمائها
    "تقرحي": ["🌰 لوز 15جم", "🌰 عين جمل 15جم", "🌰 كاجو 20جم", "🥘 فول مدمس 150جم", "🧆 حمص 100جم",
              "🍲 عدس 150جم", "🥜 زبدة فول سوداني 15جم", "🌰 بذر شيا 10جم", "🌰 بذور كتان 10جم", "🫓 فلافل 3"],
    "كلوي": ["🌰 لوز 15جم", "🌰 عين جمل 15جم", "🌰 كاجو 20جم", "🌰 فستق 20جم", "🥜 زبدة لوز 15جم"],
    "اسهال": ["🧆 طعمية مشوية 50جم", "🫓 فلافل 3", "🫘 فاصوليا سوداء 100جم"],
    "g6pd": ["🌰 عين جمل 15جم"],
    "لاكتوز": ["🥣 يوغورت 150جم", "🥛 لبن 200مل"],
    "بعد المرارة": ["🥛 لبن كامل 200مل"],
}

ALLOWED = {
    # ‏الطيور والسمك مش لحمة حمرا، ولسان العصفور مكرونة
    # (‏"كفتة دجاج" لأ: قايمة التكيس نفسها بتمنع "كفتة" بالاسم)
    "تكيس": ["🍗 صدر دجاج 150جم", "🦃 لحم ديك رومي 100جم", "🐟 سمك 150جم",
             "🍲 شوربة لسان عصفور بالخضار 250مل"],
    "روماتويد": ["🍗 كفتة دجاج 150جم", "🍗 دجاج 150جم بدون لحم"],
    # ‏حليب اللوز مش مكسرات ولا ألبان، والطحينة مش مكسرات
    "كلوي": ["🥛 لبن لوز 200مل", "🥛 حليب لوز غير محلى 200مل"],
    "صدفية": ["🥛 لبن لوز 200مل", "🧀 لبنة 50جم"],
    "تقرحي": ["🥣 طحينة 10جم", "🫒 زيت زيتون 5جم"],
}


def test_a_banned_group_is_banned_by_each_of_its_foods():
    missed = [(k, t) for k, texts in BANNED.items() for t in texts if not M._contains_unsafe(t, k)]
    assert not missed, missed


def test_what_is_not_in_the_group_is_not_caught():
    caught = [(k, t) for k, texts in ALLOWED.items() for t in texts if M._contains_unsafe(t, k)]
    assert not caught, caught



def test_honey_is_sugar_wherever_sugar_is_banned():
    """‏صاحب المشروع (٤ ديسمبر): العسل يتقفل على كل حالة بتمنع السكر. منظمة
    الصحة العالمية (إرشادات السكر ٢٠١٥) بتعدّ العسل "سكر حر" زي المضاف."""
    for key, banned in M.UNSAFE_FOODS.items():
        if "سكر" in banned:
            assert M._contains_unsafe("🍯 عسل 1 ملعقة", key), key
            assert not M._contains_unsafe("🥣 زبادي 150جم بدون عسل", key) or "زبادي" in banned, key


def test_kidney_bans_seeds_and_tahini_like_nuts():
    """‏صاحب المشروع (٥ ديسمبر): البذور والطحينة يتقفلوا على الكلى زي المكسرات.
    لكل ١٠٠جم (USDA): طحينة ~٧٣٠ مجم فوسفور، شيا ~٨٦٠، سمسم ~٦٣٠، كتان ~٦٤٠
    -- أعلى من اللوز (~٤٨٠) اللي ممنوع أصلًا."""
    for text in ("🥜 طحينة 15جم", "🥘 فول بالطحينة 150جم", "🐟 سمك بالطحينة 150جم",
                 "🍬 حلاوة طحينية 30جم", "🌰 بذر شيا 10جم", "🌰 بذور كتان 10جم", "🥯 سمسم 10جم"):
        assert M._contains_unsafe(text, "كلوي"), text
    assert not M._contains_unsafe("🍗 صدر دجاج 150جم + 🥗 سلطة خضراء 150جم", "كلوي")


def test_kidney_bans_legumes_but_not_green_beans():
    """‏صاحب المشروع (٨ ديسمبر): البقوليات تتقفل على الكلى. لكل كوب مطبوخ
    (USDA) العدس ~٧٣٠ مجم بوتاسيوم و~٣٦٠ فوسفور، والفول والحمص قريب منهم؛
    NKF بتحطهم في قايمة البوتاسيوم والفوسفور العاليين. الفاصوليا الخضرا
    (~١٨٠ مجم) في قايمة البوتاسيوم القليل، فبتفضل."""
    for text in ("🫘 فول مدمس 150جم", "🍲 عدس 150جم", "🥙 حمص 100جم", "🫓 فلافل 3",
                 "🧆 طعمية 3", "🍛 كشري 300جم", "🫘 فاصوليا بيضاء 150جم",
                 "🫘 لوبيا 150جم", "🥣 شوربة عدس 250مل", "🍲 بيصارة 200جم"):
        assert M._contains_unsafe(text, "كلوي"), text
    for text in ("🫛 فاصوليا خضراء 150جم", "🫛 فاصوليا خضرا مسلوقة 100جم",
                 "🍗 صدر دجاج 150جم + 🥗 سلطة خضراء 150جم"):
        assert not M._contains_unsafe(text, "كلوي"), text


def test_rice_without_a_type_is_white_rice_for_pcos_and_constipation():
    """‏صاحب المشروع (٥ ديسمبر): زي السكري (١ ديسمبر). القوايم بتمنع "ارز ابيض"،
    والوجبات بتكتب "ارز ١٠٠جم" -- وهو رز أبيض (الجسر بيحسبه "أرز أبيض مطبوخ")."""
    for key in ("تكيس", "امساك"):
        for text in ("🍚 ارز 100جم", "🍚 أرز 150جم", "🍚 رز 120جم", "🍗 دجاج 150جم + 🍚 ارز 100جم"):
            assert M._contains_unsafe(text, key), (key, text)
        for text in ("🍚 ارز بني 100جم", "🍚 أرز بني مطبوخ 150جم", "🥗 سلطة 150جم بدون ارز"):
            assert not M._contains_unsafe(text, key), (key, text)
    meals = [{"meal": "🍗 صدر دجاج 150جم + 🍚 ارز 100جم + 🥗 سلطة 150جم", "cal": 450, "p": 45}]
    out = [m["meal"] for m in M.filter_by_conditions(meals, ["امساك مزمن"])]
    assert out == ["🍗 صدر دجاج 150جم + 🍚 أرز بني مطبوخ 100جم + 🥗 سلطة 150جم"], out


def test_falafel_without_a_type_is_fried():
    """‏صاحب المشروع (٢٥ ديسمبر): "فلافل ٣" من غير نوع مقلية (جدول الأكل بيحسبها
    كده)، فتتقفل على كل حالة بتمنع المقلي. المشوية وبالفرن يفضلوا مسموحين."""
    keys = [k for k, banned in M.UNSAFE_FOODS.items() if "مقلي" in banned]
    assert {"قلب", "كوليسترول", "مرارة"} <= set(keys), keys
    for key in keys:
        for text in ("🫓 فلافل 3", "🧆 طعمية 4 قطع", "🥚 شكشوكة بالفلافل 4 قطع", "🥗 سلطة + 🫓 الفلافل 2"):
            assert M._contains_unsafe(text, key), (key, text)
    # ‏الحالات اللي بتمنع البقوليات نفسها بتمنع المشوية برضه، وده زي ما هو
    for key in ("قلب", "كوليسترول", "مرارة"):
        for text in ("🫓 فلافل مشوية 4", "🫓 طعمية مشوية بالفرن 4", "🧆 طعمية بالفرن 5", "🥗 سلطة بدون فلافل"):
            assert not M._contains_unsafe(text, key), (key, text)
    assert not M._contains_unsafe("🫓 فلافل 3", "ضغط")


def test_a_falafel_side_becomes_grilled():
    meals = [{"meal": "🥚 بيض 2 + 🫓 فلافل 3 + 🥗 سلطة 150جم", "cal": 400, "p": 25},
             {"meal": "🥚 شكشوكة بالفلافل 4 قطع + 🥗 سلطة 150جم", "cal": 400, "p": 25}]
    out = [m["meal"] for m in M.filter_by_conditions(meals, ["امراض القلب"])]
    assert "🥚 بيض 2 + 🫓 فلافل مشوية 3 + 🥗 سلطة 150جم" in out, out
    assert not any("شكشوكة" in t for t in out), out


def test_a_plain_red_meat_side_becomes_chicken():
    """‏غدا التكيس للتضخيم نزل لـ٧ وجبات آمنة بعد ما اللحمة الحمرا اتقفلت."""
    meals = [{"meal": "🥩 لحم بقرى مشوى 200جم + 🍠 بطاطا حلوة 150جم + 🥗 سلطة خضراء 150جم", "cal": 600, "p": 50},
             {"meal": "🥬 ملوخية بلحم 150جم + 🍚 أرز بني 100جم", "cal": 400, "p": 20}]
    out = [m["meal"] for m in M.filter_by_conditions(meals, ["تكيس المبايض"])]
    assert "🍗 صدر دجاج بدون جلد مطبوخ أو مشوى 200جم + 🍠 بطاطا حلوة 150جم + 🥗 سلطة خضراء 150جم" in out, out
    assert not any("ملوخية" in t for t in out), out     # ‏اللحمة جوه الطبق: بيتشال


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print("PASS", name)
        except Exception as e:  # noqa: BLE001
            failed += 1
            print("FAIL", name, "--", repr(e)[:600])
    print("\n%d passed, %d failed" % (len(tests) - failed, failed))
    sys.exit(1 if failed else 0)
