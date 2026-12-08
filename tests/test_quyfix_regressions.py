# -*- coding: utf-8 -*-
"""
Regression tests for all Group 1 & Group 2 fixes on branch `quyfix`.
"""
import base64
import io
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from pydantic import ValidationError

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from src.app.schemas.chat_schema import ChatRequest
from src.planner.itinerary_planner import get_itinerary_planner
from src.rag.visual_retriever import VisualRetriever
from src.rag.weather_rules import classify_weather, LEVEL_HOT


def _make_tiny_png_b64() -> str:
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), color=(180, 40, 40)).save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


class TestQuyfixBackendRegressions(unittest.TestCase):
    def test_visual_retriever_blocks_lfi_and_oversize_b64(self):
        vr = VisualRetriever.__new__(VisualRetriever)
        # Existing local file path must NOT be read by default (allow_local_path=False)
        existing_file = str(Path(__file__).resolve())
        self.assertTrue(os.path.isfile(existing_file))
        self.assertIsNone(vr._decode_image_input(existing_file))
        # UNC path must be blocked
        self.assertIsNone(vr._decode_image_input(r"\\127.0.0.1\c$\Windows\win.ini"))
        # Oversized Base64 (>14M chars) must be rejected
        self.assertIsNone(vr._decode_image_input("A" * (vr.MAX_BASE64_CHARS + 10)))
        # Valid small PNG Base64 must decode to RGB PIL image
        img = vr._decode_image_input(_make_tiny_png_b64())
        self.assertIsNotNone(img)
        self.assertEqual(img.mode, "RGB")

    def test_chat_schema_enforces_query_max_length(self):
        with self.assertRaises(ValidationError):
            ChatRequest(query="x" * 2001)
        ok = ChatRequest(query="Đại Nội Huế mở cửa mấy giờ?")
        self.assertEqual(ok.query, "Đại Nội Huế mở cửa mấy giờ?")

    def test_weather_rules_hot_cloudy_wmo_2_and_3(self):
        self.assertEqual(
            classify_weather({"temp": 38, "precipitation": 0, "weather_code": 2})["level"],
            LEVEL_HOT,
        )
        self.assertEqual(
            classify_weather({"temp": 37, "precipitation": 0, "weather_code": 3})["level"],
            LEVEL_HOT,
        )

    def test_itinerary_planner_never_schedules_closed_sites_at_night(self):
        planner = get_itinerary_planner()
        closed_at_night = ("Đại Nội", "Cung An Định", "Chợ Đông Ba")
        weather_cases = [
            None,
            {"temp": 27, "precipitation": 0, "weather_code": 1},
            {"temp": 37, "precipitation": 0, "weather_code": 2},
            {"temp": 25, "precipitation": 1.5, "weather_code": 61},
            {"temp": 26, "precipitation": 8.0, "weather_code": 95},
        ]
        for w in weather_cases:
            plan = planner.plan_itinerary(num_days=3, weather_context=w)
            for day in plan["days"]:
                for slot in day["slots"]:
                    if slot.get("slot_name") == "Buổi Đêm":
                        for bad in closed_at_night:
                            self.assertNotIn(
                                bad,
                                slot["place_name"],
                                f"Đêm ngày {day['day_number']} (weather={w}) không được xếp {slot['place_name']}",
                            )

    def test_vector_retriever_monotonic_cosine_similarity(self):
        from src.rag.vector_retriever import VectorRetriever

        vr = VectorRetriever.__new__(VectorRetriever)
        vr.device = "cpu"

        class _FakeEmb:
            def tolist(self):
                return [[0.1, 0.2]]

        class _FakeModel:
            def encode(self, *args, **kwargs):
                return _FakeEmb()

        class _FakeCollection:
            def query(self, **kwargs):
                return {
                    "documents": [["doc_opposite", "doc_good"]],
                    "metadatas": [[{"rating": 5.0}, {"rating": 4.8}]],
                    "distances": [[1.05, 0.20]],
                }

        vr.model = _FakeModel()
        vr.collection = _FakeCollection()
        reviews, max_conf = vr.query_reviews("bún bò huế", n_results=2)
        self.assertEqual(len(reviews), 1)
        self.assertEqual(reviews[0]["text"], "doc_good")
        self.assertAlmostEqual(max_conf, 0.8, places=4)

    def test_out_of_scope_confidence_stays_zero(self):
        from src.app.routes.chat_route import _build_chat_response

        req = ChatRequest(query="Giá Bitcoin hôm nay?")
        res = {
            "query": req.query,
            "answer": "Xin lỗi, tôi chỉ hỗ trợ du lịch Huế.",
            "route_taken": "out_of_scope",
            "confidence_score": 0.0,
            "matched_places": [],
            "graph_trace": [],
        }
        resp = _build_chat_response(req, req.query, res)
        self.assertEqual(resp.confidence_score, 0.0)

    def test_dual_intent_anaphora_tu_lang_minh_mang_to_cau_truong_tien(self):
        from src.rag.agent_graph import node_extract_and_retrieve_kg

        q = "Ở đó có gần quán ăn nào ngon không, chỉ đường từ đó về Cầu Trường Tiền giúp tôi?"
        state = {
            "query": q,
            "locality": "Thành phố Huế",
            "history": [],
            "preferences": None,
            "session_context": {
                "anchor_place_id": "place_8878",
                "anchor_place_label": "Lăng Minh Mạng",
                "anchor_place_kind": "site",
            },
            "image_base64": None,
            "user_lat": None,
            "user_lng": None,
            "weather_context": None,
            "language": "vi",
        }
        res = node_extract_and_retrieve_kg(state)
        place_ids = [p.get("node_id") for p in res.get("matched_places", [])]
        self.assertIn("place_8878", place_ids)
        self.assertIn("place_8919", place_ids)
        self.assertNotIn("place_8881", place_ids)


if __name__ == "__main__":
    unittest.main()

