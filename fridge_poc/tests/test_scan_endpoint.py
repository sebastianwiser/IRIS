"""Test the upload endpoint with a fake model response."""
import io
import json
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient
from PIL import Image

from backend.main import app


class ScanEndpointTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        buffer = io.BytesIO()
        Image.new("RGB", (8, 12)).save(buffer, "JPEG")
        self.image = buffer.getvalue()

    def test_valid_photo_returns_contract(self):
        with patch("backend.services.scan_service.astra.analyze_image", new=AsyncMock(return_value=('{"items": []}', {}))):
            response = self.client.post("/api/scans", files={"file": ("fridge.jpg", self.image, "image/jpeg")})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["detections"], [])
        self.assertEqual(response.json()["model"], "gpt-6.3-astra")

    def test_package_details_reach_the_browser(self):
        item = {"name": "Yellow mustard", "identification_status": "identified",
                "uncertainty_reason": None, "box": [0.12, 0.2, 0.3, 0.7],
                "container_type": "bottle", "capacity": 200, "unit": "mL", "capacity_source": "label",
                "fullness_percent": 50, "fullness_source": "estimated"}
        model = AsyncMock(return_value=(json.dumps({"items": [item]}), {}))
        with patch("backend.services.scan_service.astra.analyze_image", new=model):
            response = self.client.post("/api/scans", files={"file": ("fridge.jpg", self.image, "image/jpeg")})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["prompt_version"], "initial-scan-v5")
        self.assertIn("capacity_source", model.await_args.args[1])
        self.assertIn("fullness_percent", model.await_args.args[1])
        detection, = response.json()["detections"]
        self.assertTrue(detection.pop("detection_id"))
        self.assertIsNone(detection.pop("match_number"))
        self.assertFalse(detection.pop("size_defaulted"))
        self.assertEqual(detection, item)

    def test_missing_estimates_filled_independently_in_one_call(self):
        base = {"name": "Unidentified jar", "identification_status": "unidentified",
                "uncertainty_reason": "Obscured", "box": [0, 0, 1, 1], "container_type": "jar"}
        items = [
            base | {"capacity_source": "unknown", "fullness_percent": 0, "fullness_source": "estimated"},
            base | {"capacity": 340, "unit": "g", "capacity_source": "label", "fullness_percent": None},
            base | {"name": "Eggs", "container_type": "carton"},
            base | {"name": "Apple", "container_type": None, "capacity_source": "not_applicable", "unit": "item"},
        ]
        model = AsyncMock(return_value=(json.dumps({"items": items}), {}))
        with patch("backend.services.scan_service.astra.analyze_image", new=model):
            response = self.client.post("/api/scans", files={"file": ("fridge.jpg", self.image, "image/jpeg")})
        model.assert_awaited_once()
        empty, opaque, eggs, apple = response.json()["detections"]
        self.assertTrue(empty["size_defaulted"])
        self.assertEqual(empty["fullness_percent"], 0)
        self.assertEqual(empty["identification_status"], "unidentified")
        self.assertEqual((opaque["capacity"], opaque["capacity_source"]), (340, "label"))
        self.assertEqual((opaque["fullness_percent"], opaque["fullness_source"]), (50, "assumed"))
        self.assertEqual((eggs["capacity"], eggs["unit"], eggs["fullness_percent"]), (12, "item", 50))
        self.assertIsNone(apple["capacity"])
        self.assertIsNone(apple["fullness_percent"])

    def test_closeup_suggests_only_unique_matches_in_the_selected_section(self):
        section = [{"number": n, "name": "Jar", "status": "unidentified", "x": 0.2, "y": 0.3}
                   for n in [1, 7]]
        items = [{"name": "Jam", "identification_status": "identified", "uncertainty_reason": None,
                  "box": [0, 0, 1, 1], "match_number": n} for n in [1, 7, 7, 99, None, True, "new"]]
        model = AsyncMock(return_value=(json.dumps({"items": items}), {}))
        with patch("backend.services.scan_service.astra.analyze_image", new=model):
            response = self.client.post("/api/scans", data={"section": json.dumps(section)},
                                        files={"file": ("detail.jpg", self.image, "image/jpeg")})
        model.assert_awaited_once()
        self.assertIn("Original section data", model.await_args.args[1])
        self.assertIn('"number": 7', model.await_args.args[1])
        result = response.json()
        self.assertIn("retake", result["prompt_version"])
        self.assertEqual([d["match_number"] for d in result["detections"]], [1] + [None] * 6)

    def test_empty_drawn_area_and_bad_context(self):
        model = AsyncMock(return_value=('{"items":[]}', {}))
        with patch("backend.services.scan_service.astra.analyze_image", new=model):
            for data, status in [('broken', 400), ('[{}]', 400), ('[]', 200)]:
                response = self.client.post("/api/scans", data={"section": data},
                                            files={"file": ("detail.jpg", self.image, "image/jpeg")})
                self.assertEqual(response.status_code, status)
        model.assert_awaited_once()
        self.assertIn("Original section data", model.await_args.args[1])

    def test_invalid_upload_and_provider_failure(self):
        response = self.client.post("/api/scans", files={"file": ("bad.jpg", b"bad", "image/jpeg")})
        self.assertEqual(response.status_code, 400)
        with patch("backend.services.scan_service.astra.analyze_image", new=AsyncMock(side_effect=httpx.ConnectError("failed"))):
            response = self.client.post("/api/scans", files={"file": ("fridge.jpg", self.image, "image/jpeg")})
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.json()["error"]["code"], "scan_failed")
