# -*- coding: utf-8 -*-
"""Vẽ lại biểu đồ đối sánh benchmark_spatial_comparison.png: nâng trục Y tránh đè chú thích và dùng dấu phẩy thập phân."""
import shutil
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
out_docs = ROOT / "docs" / "figures" / "benchmark_spatial_comparison.png"
out_tex = ROOT / "thesis-latex" / "img" / "benchmark_spatial_comparison.png"

def fmt_vi(val: float, decimals: int = 1) -> str:
    return f"{val:.{decimals}f}".replace(".", ",")

plt.figure(figsize=(14, 6))
methods = ["Zero-shot LLM", "Naive RAG\n(Vector only)", "Spatial GraphRAG\n(Proposed)"]
x = np.arange(len(methods))
width = 0.35

# Subplot 1: Spatial Violation Rate vs Hallucination Rate (N=120 scenarios)
plt.subplot(1, 2, 1)
violation_values = [40.9, 36.8, 1.7]
hallucination_values = [23.5, 28.3, 3.3]

rects1 = plt.bar(x - width/2, violation_values, width, label="Tỷ lệ vi phạm cự ly (% Violation)", color="#e74c3c")
rects2 = plt.bar(x + width/2, hallucination_values, width, label="Tỷ lệ ảo giác (% Hallucination)", color="#e67e22")

plt.ylabel("Tỷ lệ phần trăm (%) - Càng thấp càng tốt", fontsize=11)
plt.title("Độ tin cậy Không gian & Khả năng Kiểm soát Ảo giác", fontsize=12, fontweight="bold", pad=12)
plt.xticks(x, methods, fontsize=10)
plt.ylim(0, 48)
plt.legend(loc="upper right", frameon=True, facecolor="white", framealpha=0.92)
plt.grid(axis="y", linestyle="--", alpha=0.5)

for rect in list(rects1) + list(rects2):
    h = rect.get_height()
    plt.annotate(f"{fmt_vi(h)}%", xy=(rect.get_x() + rect.get_width() / 2, h),
                 xytext=(0, 3), textcoords="offset points", ha="center", va="bottom", fontweight="bold")

# Subplot 2: Average Distance (km) vs Dish Alignment Rate (%)
plt.subplot(1, 2, 2)
dist_values = [22.2, 42.3, 1.2]
align_values = [56.9, 56.2, 62.5]

ax1 = plt.gca()
ax2 = ax1.twinx()

bar_dist = ax1.bar(x - width/2, dist_values, width, label="Cự ly trung bình (km - Trục trái)", color="#3498db")
bar_align = ax2.bar(x + width/2, align_values, width, label="Độ khớp món ăn (% - Trục phải)", color="#2ecc71")

ax1.set_ylabel("Cự ly trung bình (km)", fontsize=11, color="#2980b9")
ax2.set_ylabel("Khớp món ăn (%) - Càng cao càng tốt", fontsize=11, color="#27ae60")
ax1.set_ylim(0, 56)
ax2.set_ylim(0, 80)
plt.title("Cự ly Di chuyển Thực tế & Độ khớp Món ăn", fontsize=12, fontweight="bold", pad=12)
plt.xticks(x, methods, fontsize=10)
ax1.grid(axis="y", linestyle="--", alpha=0.5)

lines1, labels1 = ax1.get_legend_handles_labels()
lines2, labels2 = ax2.get_legend_handles_labels()
ax1.legend(lines1 + lines2, labels1 + labels2, loc="upper left", frameon=True, facecolor="white", framealpha=0.92)

for rect in bar_dist:
    h = rect.get_height()
    ax1.annotate(f"{fmt_vi(h)} km", xy=(rect.get_x() + rect.get_width() / 2, h),
                 xytext=(0, 3), textcoords="offset points", ha="center", va="bottom", fontweight="bold", color="#2980b9")
for rect in bar_align:
    h = rect.get_height()
    ax2.annotate(f"{fmt_vi(h)}%", xy=(rect.get_x() + rect.get_width() / 2, h),
                 xytext=(0, 3), textcoords="offset points", ha="center", va="bottom", fontweight="bold", color="#27ae60")

plt.tight_layout()
out_docs.parent.mkdir(parents=True, exist_ok=True)
out_tex.parent.mkdir(parents=True, exist_ok=True)
plt.savefig(out_docs, dpi=220, bbox_inches="tight")
shutil.copy2(out_docs, out_tex)
print("Saved:", out_docs, "and", out_tex)
