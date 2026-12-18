# -*- coding: utf-8 -*-
"""‏البحث بالاسم في Open Food Facts من محلل الطعام.

‏الباركود كان شغال، بس المنتج اللي مش في إيدك (أو الباركود مش باين)
مكنش له طريق: الأكل المكتوب بالإيد في food_data مفيهوش منتجات معلّبة.

‏Open Food Facts بيقول صراحةً: البحث ١٠ طلبات في الدقيقة لكل IP،
وماينفعش "بحث وانت بتكتب" -- هيقفلوا علينا. فالبحث بزرار، والنتيجة
بتتحفظ ساعة، والسيرفر بيقف لوحده قبل الحد.

‏الاختبارات دي مابتنادّيش الشبكة.

Run with:  python3 tests/test_off_name_search.py
"""

import io
import json
import os
import re
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("SECRET_KEY", "test-key")
os.environ.setdefault("ADMIN_PASSWORD", "pw123456")
os.environ["NUTRAX_DB"] = "/tmp/nutrax_off_search_test.db"

import barcode_scan as B  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(os.path.dirname(HERE), "templates", "analyzer.html")


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _fake_search(products, seen):
    def urlopen(req, timeout=None):
        seen.append(req)
        return _Resp(json.dumps({"count": len(products), "products": products}).encode())
    return urlopen


def _fresh():
    B._search_cache.clear()
    B._search_times.clear()


def _app():
    # ‏app بيستورد Flask: الاختبارات اللي فوق دي بتشتغل من غيره
    import app as A
    A.app.config["WTF_CSRF_ENABLED"] = False
    return A


NUTELLA = {"code": "3017620422003", "product_name": "Nutella",
           "nutriments": {"energy-kcal_100g": 539, "proteins_100g": 6.3,
                          "carbohydrates_100g": 57.5, "fat_100g": 30.9}}


def test_the_search_asks_the_search_endpoint_with_a_clear_name():
    from unittest.mock import patch
    _fresh()
    seen = []
    with patch.object(B.urllib.request, "urlopen", _fake_search([NUTELLA], seen)):
        got = B.search_products("nutella")
    assert got and got[0]["code"] == "3017620422003", got
    req = seen[0]
    url = urllib.parse.urlparse(req.full_url)
    assert url.netloc == "world.openfoodfacts.org" and url.path == "/cgi/search.pl", req.full_url
    q = urllib.parse.parse_qs(url.query)
    assert q["search_terms"] == ["nutella"] and q["json"] == ["1"], q
    # ‏الحقول اللي محتاجينها بس، مش المنتج كله بصوره ومكوناته
    assert "nutriments" in q["fields"][0], q
    assert req.get_header("User-agent", "").startswith("NutraX"), req.headers


def test_the_same_search_twice_asks_once():
    """‏١٠ طلبات في الدقيقة بس: نفس الكلمة مش لازم تتسأل تاني."""
    from unittest.mock import patch
    _fresh()
    seen = []
    with patch.object(B.urllib.request, "urlopen", _fake_search([NUTELLA], seen)):
        B.search_products("Nutella ")
        B.search_products("nutella")
    assert len(seen) == 1, len(seen)


def test_the_server_stops_itself_before_the_limit():
    from unittest.mock import patch
    _fresh()
    seen = []
    with patch.object(B.urllib.request, "urlopen", _fake_search([], seen)):
        for i in range(B.SEARCH_PER_MINUTE):
            B.search_products("word %d" % i)
        try:
            B.search_products("one more")
        except B.SearchBusy:
            pass
        else:
            raise AssertionError("‏السيرفر عدّى الحد وهيتقفل علينا")
    assert len(seen) == B.SEARCH_PER_MINUTE, len(seen)
    assert B.SEARCH_PER_MINUTE < 10


def test_a_name_from_the_database_cannot_carry_html():
    """‏الأسامي في Open Food Facts بيكتبها أي حد، والكارت بيتبني
    بـinnerHTML. والبحث بالاسم بيجيب عشر منتجات بدل واحد."""
    A = _app()
    food = A._barcode_food({"product_name": "<img src=x onerror=alert(1)> Lay's & Co",
                            "nutriments": {"energy-kcal_100g": 500}}, "1")
    for bad in "<>'\"&`":
        assert bad not in food["n"], food["n"]
    assert "Lay" in food["n"], food["n"]


def test_the_analyzer_returns_cards_for_a_name():
    from unittest.mock import patch
    _fresh()
    A = _app()
    no_energy = {"code": "1", "product_name": "Mystery", "nutriments": {}}
    seen = []
    with patch.object(B.urllib.request, "urlopen", _fake_search([NUTELLA, no_energy], seen)):
        payload, status = A._search_foods("nutella")
    assert status == 200 and payload["ok"], payload
    # ‏المنتج اللي مالوش سعرات مالوش كارت -- زي الباركود بالظبط
    assert [f["n"] for f in payload["foods"]] == ["Nutella"], payload
    assert payload["foods"][0]["cal"] == 539 and payload["foods"][0]["barcode"] == "3017620422003"


def test_bad_queries_and_outages_are_said_plainly():
    from unittest.mock import patch
    _fresh()
    A = _app()
    assert A._search_foods("")[1] == 400
    assert A._search_foods("a")[1] == 400
    with patch.object(B.urllib.request, "urlopen", side_effect=OSError("down")):
        payload, status = A._search_foods("labneh")
    assert status == 502 and not payload["ok"], payload
    with patch.object(B.urllib.request, "urlopen", _fake_search([], [])):
        payload, status = A._search_foods("zzzz")
    assert status == 404 and not payload["ok"], payload
    with patch.object(B, "search_products", side_effect=B.SearchBusy()):
        payload, status = A._search_foods("milk")
    assert status == 429 and not payload["ok"], payload


def test_the_search_route_needs_a_subscription():
    A = _app()
    r = A.app.test_client().get("/api/food/search?q=nutella")
    assert r.status_code in (302, 401, 403), r.status_code


def test_the_page_searches_by_name_with_a_button_not_while_typing():
    page = io.open(PAGE, encoding="utf-8").read()
    assert 'id="offSearchBtn"' in page and "/api/food/search?q=" in page
    # ‏الـfetch بتاع البحث مايتنادّاش من الـinput listener
    typing = page[page.index("searchInput.addEventListener('input'"):]
    typing = typing[:typing.index("});")]
    assert "fetch(" not in typing and "searchOFF(" not in typing, typing


def test_the_page_tells_where_the_numbers_came_from():
    page = io.open(PAGE, encoding="utf-8").read()
    assert re.search(r"offFrom:\s*\{\{\s*t\(", page), "‏النتيجة مش بتقول إنها من Open Food Facts"


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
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
