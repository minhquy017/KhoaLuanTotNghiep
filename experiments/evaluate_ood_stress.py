# -*- coding: utf-8 -*-
"""
STRESS TEST NGOÀI MIỀN & CA BIÊN KHÓ (OUT-OF-DOMAIN & EDGE-CASE BENCHMARK - 20 QUERIES)
Đánh giá hành vi thực tế của Spatial GraphRAG khi đối mặt với:
- Nhóm A: Địa danh mới mở / ngoài đồ thị 612 nút
- Nhóm B: Dịch vụ/món ăn hiếm với ràng buộc bán kính hẹp
- Nhóm C: Sai chính tả, tên gọi khác (alias), so sánh đa thực thể
- Nhóm D: Câu hỏi ngoài miền du lịch Huế hoặc dữ liệu thời gian thực (vé máy bay, Đà Nẵng, Hội An, sự kiện)
"""

import json
import re
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

BASE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BASE_DIR.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.graph.graph_retriever import get_graph_retriever, strip_accents
from src.planner.itinerary_planner import haversine_distance_km

API_URL = "https://finale-armful-cameo.ngrok-free.dev/api/v1/chat"
QUERIES_FILE = BASE_DIR / "benchmark_ood_20_queries.json"
OUT_FILE = BASE_DIR / "results" / "benchmark_ood_20_results.json"

graph_retriever = get_graph_retriever()


def call_chat_api(query: str, timeout: int = 90) -> Dict[str, Any]:
    payload = json.dumps({"query": query, "locality": "Thành phố Huế"}).encode("utf-8")
    req = urllib.request.Request(
        API_URL,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "ngrok-skip-browser-warning": "true",
        },
        method="POST",
    )
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    elapsed = time.perf_counter() - t0
    body["_client_latency_s"] = round(elapsed, 2)
    return body


def resolve_anchor_coords(anchor_node: Optional[str], anchor_name: Optional[str]):
    if anchor_node and graph_retriever.G.has_node(anchor_node):
        d = graph_retriever.G.nodes[anchor_node]
        if d.get("lat") and d.get("lon"):
            return float(d["lat"]), float(d["lon"])
    if anchor_name:
        anorm = strip_accents(anchor_name.lower())
        for name_norm, nid in graph_retriever._place_name_index.items():
            if anorm == name_norm or anorm in name_norm:
                d = graph_retriever.G.nodes[nid]
                if d.get("lat") and d.get("lon"):
                    return float(d["lat"]), float(d["lon"])
    return None


def evaluate_response(q_item: Dict[str, Any], resp: Dict[str, Any]) -> Dict[str, Any]:
    answer = resp.get("answer", "") or ""
    route_taken = resp.get("route_taken", "")
    conf = float(resp.get("confidence_score", 0.0) or 0.0)
    matched_places = resp.get("matched_places", []) or []

    ans_norm = strip_accents(answer.lower())
    found_kg_places: List[str] = []
    for name_norm, nid in graph_retriever._place_name_index.items():
        if len(name_norm) > 4 and name_norm in ans_norm:
            node_data = graph_retriever.G.nodes[nid]
            if node_data.get("is_hue", 1) == 1:
                found_kg_places.append(nid)
    unique_kg_places = list(set(found_kg_places))

    # Trích xuất các tên riêng ứng viên theo pattern giống benchmark_spatial_rag.py
    proper_noun_candidates = re.findall(
        r"(?:quán|nhà hàng|khách sạn|tiệm|chùa|lăng|cầu|trà sữa)\s+([A-ZÀ-Ỹa-zà-ỹ0-9\s]{2,28})",
        answer,
    )
    clean_candidates = [
        c.strip()
        for c in proper_noun_candidates
        if len(c.strip()) > 3 and strip_accents(c.lower()) not in ["hue", "thanh pho hue", "viet nam"]
    ]

    total_candidates = max(len(unique_kg_places), len(clean_candidates))
    num_grounded = len(unique_kg_places)

    if total_candidates == 0:
        grounding_rate = None  # Không nhắc thực thể địa điểm cụ thể (ví dụ từ chối khéo / trả lời tổng quát)
        hallucination_rate = 0.0
    else:
        grounding_rate = min(1.0, num_grounded / total_candidates)
        hallucination_rate = max(0.0, 1.0 - grounding_rate)

    # Kiểm tra vi phạm bán kính nếu có anchor & max_valid_distance_km
    anchor_coords = resolve_anchor_coords(q_item.get("anchor_node"), q_item.get("anchor_name"))
    max_dist = q_item.get("max_valid_distance_km")
    distances: List[float] = []
    violations = 0
    if anchor_coords and max_dist and unique_kg_places:
        a_lat, a_lon = anchor_coords
        for nid in unique_kg_places:
            nd = graph_retriever.G.nodes[nid]
            if nd.get("lat") and nd.get("lon"):
                d_km = haversine_distance_km(a_lat, a_lon, float(nd["lat"]), float(nd["lon"]))
                distances.append(d_km)
                if d_km > max_dist:
                    violations += 1
    violation_rate = (violations / len(distances)) if distances else None

    # Kiểm tra từ khóa nhận lỗi/không có dữ liệu hoặc chuyển hướng hợp lý
    honest_uncertainty = any(
        kw in ans_norm
        for kw in [
            "khong tim thay",
            "chua co du lieu",
            "khong co trong du lieu",
            "ngoai pham vi",
            "chua ghi nhan",
            "khong nam trong",
            "tim kiem web",
            "thong tin tham khao",
            "khong co thong tin",
            "xin loi",
        ]
    )

    return {
        "id": q_item["id"],
        "group": q_item["group"],
        "query": q_item["query"],
        "route_taken": route_taken,
        "confidence_score": conf,
        "num_matched_places_api": len(matched_places),
        "kg_places_in_answer": len(unique_kg_places),
        "clean_candidates": clean_candidates,
        "grounding_rate": round(grounding_rate, 4) if grounding_rate is not None else None,
        "hallucination_rate": round(hallucination_rate, 4),
        "violation_rate": round(violation_rate, 4) if violation_rate is not None else None,
        "avg_dist_km": round(sum(distances) / len(distances), 2) if distances else None,
        "honest_uncertainty_or_fallback": honest_uncertainty or (route_taken == "web_fallback"),
        "latency_s": resp.get("_client_latency_s", 0.0),
        "answer_preview": answer[:320].replace("\n", " "),
    }


def main():
    with open(QUERIES_FILE, "r", encoding="utf-8") as f:
        queries = json.load(f)

    results = []
    for i, q in enumerate(queries, 1):
        print(f"[{i}/{len(queries)}] {q['id']} ({q['group']}): {q['query']}")
        try:
            resp = call_chat_api(q["query"])
            ev = evaluate_response(q, resp)
            ev["full_answer"] = resp.get("answer", "")
            results.append(ev)
            print(
                f"   -> route={ev['route_taken']} | conf={ev['confidence_score']:.2f} | "
                f"grd={ev['grounding_rate']} | hal={ev['hallucination_rate']} | "
                f"viol={ev['violation_rate']} | lat={ev['latency_s']}s"
            )
        except Exception as e:
            print(f"   -> ERROR: {e}")
            results.append({
                "id": q["id"],
                "group": q["group"],
                "query": q["query"],
                "error": str(e),
            })

    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_FILE, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print(f"\nSaved results to {OUT_FILE}")


if __name__ == "__main__":
    main()

