"""BLS price parsing and grocery calculations without network access."""
import unittest
from unittest.mock import patch

import httpx

from backend.tools.bls import BLSLine, estimate_bls, latest_price


class BLSTests(unittest.IsolatedAsyncioTestCase):
    async def test_parses_latest_month_and_skips_unavailable_values(self):
        def handler(request):
            self.assertTrue(request.url.path.endswith("APU0000709112"))
            return httpx.Response(200, json={"status": "REQUEST_SUCCEEDED", "Results": {"series": [{"data": [
                {"year": "2026", "period": "M12", "value": "-"},
                {"year": "2026", "period": "M11", "value": "4.25"},
                {"year": "2025", "period": "M13", "value": "99"},
                {"year": "2026", "period": "M01", "value": "3.99"},
            ]}]}})
        client = httpx.AsyncClient
        with patch("backend.tools.bls.httpx.AsyncClient",
                   side_effect=lambda **kw: client(transport=httpx.MockTransport(handler), **kw)):
            result = await latest_price("milk")
        self.assertEqual((result["price"], result["month"], result["unit"]), (4.25, 11, "gallon"))
        self.assertEqual(result["series_id"], "APU0000709112")

    async def test_partial_cost_and_unit_checks(self):
        quote = {"food": "milk", "price": 4, "unit": "gallon", "year": 2026, "month": 11}
        async def lookup(food):
            return quote if food == "milk" else {"error": "No match"}
        with patch("backend.tools.bls.latest_price", side_effect=lookup):
            result = await estimate_bls([
                BLSLine(food="milk", quantity=2, unit="gallon"),
                BLSLine(food="milk", quantity=1, unit="mL"),
                BLSLine(food="tomato", quantity=1, unit="pound"),
            ])
        self.assertEqual(result["known_total"], 8)
        self.assertFalse(result["complete"])
        self.assertEqual(len(result["missing"]), 2)

    async def test_failures_and_unmapped_food(self):
        self.assertIn("error", await latest_price("liver"))
        def handler(request):
            return httpx.Response(429)
        client = httpx.AsyncClient
        with patch("backend.tools.bls.httpx.AsyncClient",
                   side_effect=lambda **kw: client(transport=httpx.MockTransport(handler), **kw)):
            self.assertIn("error", await latest_price("milk"))
