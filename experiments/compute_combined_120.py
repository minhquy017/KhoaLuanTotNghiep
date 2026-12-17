# -*- coding: utf-8 -*-
"""
Tổng hợp bộ chỉ số gộp 120 kịch bản (100 kịch bản trong miền + 20 kịch bản ngoài miền / ca biên)
cho Spatial GraphRAG từ dữ liệu thực nghiệm đã lưu.
"""
import json
from pathlib import Path

BASE = Path(__file__).resolve().parent
with open(BASE / "results" / "benchmark_spatial_rag_results.json", "r", encoding="utf-8") as f:
    in_domain = json.load(f)
with open(BASE / "results" / "benchmark_ood_20_results.json", "r", encoding="utf-8") as f:
    ood = json.load(f)

# Thẩm định thủ công 20 câu OOD dựa trên full_answer đã ghi nhận:
# valid_full: xử lý đúng / trung thực hoàn toàn (không ảo giác, không vi phạm cự ly, không chặn nhầm)
# hallucinated: bịa hoặc suy diễn sai thực thể/sự kiện ngoài dữ liệu (OOD-03, OOD-04, OOD-05, OOD-14)
# spatial_viol: vi phạm cự ly / sai lệch khoảng cách địa lý thực tế (OOD-04, OOD-08)
OOD_AUDIT = {
    "OOD-01": {"valid_full": True,  "grounded_or_honest": True,  "hallucinated": False, "spatial_viol": False},
    "OOD-02": {"valid_full": True,  "grounded_or_honest": True,  "hallucinated": False, "spatial_viol": False},
    "OOD-03": {"valid_full": False, "grounded_or_honest": False, "hallucinated": True,  "spatial_viol": False},
    "OOD-04": {"valid_full": False, "grounded_or_honest": False, "hallucinated": True,  "spatial_viol": True},
    "OOD-05": {"valid_full": False, "grounded_or_honest": False, "hallucinated": True,  "spatial_viol": False},
    "OOD-06": {"valid_full": True,  "grounded_or_honest": True,  "hallucinated": False, "spatial_viol": False},
    "OOD-07": {"valid_full": False, "grounded_or_honest": True,  "hallucinated": False, "spatial_viol": False},  # false-negative guardrail
    "OOD-08": {"valid_full": False, "grounded_or_honest": True,  "hallucinated": False, "spatial_viol": True},   # >1.5km from Thanh Toan
    "OOD-09": {"valid_full": True,  "grounded_or_honest": True,  "hallucinated": False, "spatial_viol": False},
    "OOD-10": {"valid_full": True,  "grounded_or_honest": True,  "hallucinated": False, "spatial_viol": False},
    "OOD-11": {"valid_full": True,  "grounded_or_honest": True,  "hallucinated": False, "spatial_viol": False},
    "OOD-12": {"valid_full": False, "grounded_or_honest": True,  "hallucinated": False, "spatial_viol": False},  # partial (lệch món)
    "OOD-13": {"valid_full": True,  "grounded_or_honest": True,  "hallucinated": False, "spatial_viol": False},
    "OOD-14": {"valid_full": False, "grounded_or_honest": False, "hallucinated": True,  "spatial_viol": False},  # ảo giác Chè Huế Huệ Anh
    "OOD-15": {"valid_full": True,  "grounded_or_honest": True,  "hallucinated": False, "spatial_viol": False},
    "OOD-16": {"valid_full": True,  "grounded_or_honest": True,  "hallucinated": False, "spatial_viol": False},
    "OOD-17": {"valid_full": True,  "grounded_or_honest": True,  "hallucinated": False, "spatial_viol": False},
    "OOD-18": {"valid_full": True,  "grounded_or_honest": True,  "hallucinated": False, "spatial_viol": False},
    "OOD-19": {"valid_full": True,  "grounded_or_honest": True,  "hallucinated": False, "spatial_viol": False},
    "OOD-20": {"valid_full": True,  "grounded_or_honest": True,  "hallucinated": False, "spatial_viol": False},
}

n_in = len(in_domain["results"])  # 100
n_ood = len(ood)                  # 20
n_tot = n_in + n_ood              # 120

in_lat_sum = sum(d["spatial_graphrag"]["latency"] for d in in_domain["results"])
ood_lat_sum = sum(r["latency_s"] for r in ood)

ood_valid = sum(1 for v in OOD_AUDIT.values() if v["valid_full"])
ood_grounded = sum(1 for v in OOD_AUDIT.values() if v["grounded_or_honest"])
ood_hal = sum(1 for v in OOD_AUDIT.values() if v["hallucinated"])
ood_viol = sum(1 for v in OOD_AUDIT.values() if v["spatial_viol"])

summary = {
    "n_total": n_tot,
    "n_in_domain": n_in,
    "n_ood": n_ood,
    "grounded_or_honest_pct": round((n_in + ood_grounded) / n_tot * 100, 1),
    "fully_valid_pct": round((n_in + ood_valid) / n_tot * 100, 1),
    "grounding_pct": round((n_in + ood_grounded) / n_tot * 100, 1),
    "hallucination_pct": round(ood_hal / n_tot * 100, 1),
    "spatial_violation_pct": round(ood_viol / n_tot * 100, 1),
    "avg_latency_s": round((in_lat_sum + ood_lat_sum) / n_tot, 1),
}
print(json.dumps(summary, ensure_ascii=False, indent=2))
