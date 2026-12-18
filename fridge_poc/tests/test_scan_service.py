"""Exercise the data boundary without making paid API calls."""
import io
import json
import unittest
from unittest.mock import AsyncMock, patch

from PIL import Image

from backend.services.scan_service import InvalidImage, InvalidModelResponse, parse_detections, prepare_image, scan_photo


def photo_bytes():
    buffer = io.BytesIO()
    Image.new("RGB", (8, 12), "white").save(buffer, format="JPEG")
    return buffer.getvalue()


class ScanServiceTests(unittest.IsolatedAsyncioTestCase):
    def test_fullness_is_independent_of_capacity(self):
        item = {"name": "Milk", "identification_status": "identified", "uncertainty_reason": None,
                "box": [0, 0, 1, 1], "container_type": "bottle", "capacity_source": "unknown"}
        for value in [None, 0, 25, 60, 100]:
            detection, = parse_detections(json.dumps({"items": [item | {"fullness_percent": value}]}))
            self.assertEqual(detection.fullness_percent, value)
        for value in [-1, 101, True, "50%"]:
            with self.subTest(value=value), self.assertRaises(InvalidModelResponse):
                parse_detections(json.dumps({"items": [item | {"fullness_percent": value}]}))
        loose = item | {"name": "Apple", "container_type": None, "capacity_source": "not_applicable",
                        "unit": "item", "fullness_percent": 100}
        with self.assertRaises(InvalidModelResponse):
            parse_detections(json.dumps({"items": [loose]}))

    def test_package_size_is_independent_of_identity(self):
        milk = {"name": "Milk", "identification_status": "identified",
                "uncertainty_reason": None, "box": [0, 0, 0.5, 1]}
        examples = [
            {"container_type": "carton", "capacity": 1.5, "unit": "L", "capacity_source": "estimated"},
            {"container_type": "carton", "capacity": None, "unit": None, "capacity_source": "unknown"},
            {"name": "Apple", "container_type": None, "capacity": None, "unit": "item",
             "capacity_source": "not_applicable"},
            {"name": "Eggs", "container_type": "carton", "capacity": 12, "unit": "item",
             "capacity_source": "label"},
        ]
        for example in examples:
            with self.subTest(example=example):
                item = milk | example
                detection, = parse_detections(json.dumps({"items": [item]}))
                for key, value in example.items():
                    self.assertEqual(getattr(detection, key), value)
                self.assertEqual(detection.identification_status, "identified")

    def test_invalid_package_sizes_rejected(self):
        item = {"name": "Mustard", "identification_status": "possible",
                "uncertainty_reason": "Label obscured", "box": [0, 0, 1, 1],
                "container_type": "bottle", "capacity": 200, "unit": "mL", "capacity_source": "label"}
        for change in [
            {"capacity": 0}, {"capacity": -1}, {"capacity": True}, {"capacity": "200 mL"},
            {"capacity": None}, {"unit": None}, {"unit": "serving"}, {"unit": "item", "capacity": 1.5},
            {"capacity_source": "unknown"}, {"capacity_source": "not_applicable"},
            {"capacity_source": "confirmed"},
        ]:
            with self.subTest(change=change), self.assertRaises(InvalidModelResponse):
                parse_detections(json.dumps({"items": [item | change]}))

    def test_image_orientation_is_applied(self):
        photo = Image.new("RGB", (8, 12), "white")
        exif = photo.getexif()
        exif[274] = 6
        buffer = io.BytesIO()
        photo.save(buffer, format="JPEG", exif=exif)
        image, size = prepare_image(buffer.getvalue())
        self.assertEqual(size, (12, 8))
        self.assertEqual(Image.open(io.BytesIO(image)).size, size)

    def test_bad_image_rejected(self):
        with self.assertRaises(InvalidImage):
            prepare_image(b"not an image")

    def test_boxes_are_validated(self):
        item = {"name": "milk", "identification_status": "identified", "uncertainty_reason": None, "box": [0, 0, 2, 1]}
        with self.assertRaises(InvalidModelResponse):
            parse_detections(json.dumps({"items": [item]}))
        with self.assertRaises(InvalidModelResponse):
            parse_detections("not JSON")
        self.assertEqual(parse_detections('```json\n{"items": []}\n```'), [])

    async def test_scan_uses_model_result_and_generates_ids(self):
        text = json.dumps({"items": [{"name": "milk", "identification_status": "identified", "uncertainty_reason": None, "box": [0.1, 0.2, 0.5, 0.9]}]})
        with patch("backend.services.scan_service.astra.analyze_image", new=AsyncMock(return_value=(text, {"input_tokens": 12, "output_tokens": 5}))):
            result = await scan_photo(photo_bytes())
        self.assertEqual(result.detections[0].name, "milk")
        self.assertEqual(result.detections[0].capacity_source, "estimated")
        self.assertTrue(result.detections[0].size_defaulted)
        self.assertEqual(result.detections[0].capacity, 1)
        self.assertEqual(result.detections[0].unit, "L")
        self.assertEqual(result.detections[0].fullness_source, "assumed")
        self.assertTrue(result.detections[0].detection_id)
        self.assertEqual(result.image.width, 8)
        self.assertTrue(result.image.data_url.startswith("data:image/jpeg;base64,"))
        self.assertEqual(result.usage.input_tokens, 12)
