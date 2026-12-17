# -*- coding: utf-8 -*-
"""
Sinh minh chứng Mục 3.8 [P1/P2] và Mục 3.4 [P1]:
1. Thống kê chính xác 648 nút hoạt động vs nút ORIGINATED_FROM trong đồ thị NetworkX thực tế.
2. Xuất hình trực quan đồ thị con thực tế từ NetworkX (docs/figures/hue_kg_real_subgraph.png).
3. Xuất bảng 25 cạnh SERVES tại Huế để kiểm tra thủ công (experiments/results/serves_audit_25_edges.json).
4. Thu thập đầu ra thực tế từ API Spatial GraphRAG cho TC-02, TC-04 (ca thất bại khớp món), TC-41.
"""
import json
import shutil
import sys
import urllib.request
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import networkx as nx

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.graph.graph_retriever import get_graph_retriever

gr = get_graph_retriever()
G = gr.G

# 1. Xác định chính xác tập nút Huế qua cạnh LOCATED_IN -> prov_Thành phố Huế (hoặc thuộc tính locality)
hue_prov_nodes = [n for n, d in G.nodes(data=True) if d.get("node_type") == "Province" and "huế" in str(d.get("name", "")).lower()]
hue_prov = hue_prov_nodes[0] if hue_prov_nodes else None

hue_places = set()
for u, v, d in G.edges(data=True):
    if d.get("relation") == "LOCATED_IN" and v == hue_prov:
        hue_places.add(u)

all_dishes = {n for n, d in G.nodes(data=True) if d.get("node_type") == "Dish"}
serves_hue = [(u, v, d) for u, v, d in G.edges(data=True) if d.get("relation") == "SERVES" and u in hue_places]
orig_hue = [(u, v, d) for u, v, d in G.edges(data=True) if d.get("relation") == "ORIGINATED_FROM" and v == hue_prov]
nearby_hue = [(u, v, d) for u, v, d in G.edges(data=True) if d.get("relation") == "NEAR_BY" and u in hue_places and v in hue_places]

serves_dishes = {v for _, v, _ in serves_hue}
orig_dishes = {u for u, _, _ in orig_hue}
active_nodes_count = len(hue_places) + len(serves_dishes) + (1 if hue_prov else 0)

print(f"Hue Province node: {hue_prov}")
print(f"Hue Places (LOCATED_IN Hue): {len(hue_places)}")
print(f"Hue NEAR_BY edges: {len(nearby_hue)}")
print(f"Hue SERVES edges: {len(serves_hue)} across {len(serves_dishes)} unique dishes")
print(f"Hue ORIGINATED_FROM edges: {len(orig_hue)} across {len(orig_dishes)} unique dishes")
print(f"Active nodes (Places + SERVES dishes + Hue Province) = {len(hue_places)} + {len(serves_dishes)} + 1 = {active_nodes_count}")
print(f"Overlap (SERVES & Hue ORIGINATED_FROM): {len(serves_dishes & orig_dishes)}")
print(f"Hue ORIGINATED_FROM only (no SERVES): {len(orig_dishes - serves_dishes)}")
print(f"Other VN dictionary dishes (no Hue SERVES / no Hue ORIG): {len(all_dishes - serves_dishes - orig_dishes)}")

# 2. Lưu 25 cạnh SERVES hàng đầu để kiểm tra thủ công (Mục 3.8 P2)
serves_sorted = sorted(serves_hue, key=lambda x: (x[2].get("mention_count", 0), x[2].get("avg_rating", 0)), reverse=True)
audit_25 = []
for idx, (u, v, d) in enumerate(serves_sorted[:25], 1):
    audit_25.append({
        "stt": idx,
        "place_id": u,
        "place_name": G.nodes[u].get("name", u),
        "dish_id": v,
        "dish_name": G.nodes[v].get("name", v),
        "mention_count": d.get("mention_count", 0),
        "avg_rating": round(float(d.get("avg_rating", 0.0)), 2),
        "confidence": round(float(d.get("avg_rating", 0.0)) / 5.0, 2),
    })

out_audit = ROOT / "experiments" / "results" / "serves_audit_25_edges.json"
with open(out_audit, "w", encoding="utf-8") as f:
    json.dump({
        "kg_active_summary": {
            "hue_places": len(hue_places),
            "serves_dishes": len(serves_dishes),
            "hue_province": 1,
            "active_nodes": active_nodes_count,
            "serves_edges": len(serves_hue),
            "originated_from_hue_edges": len(orig_hue),
            "originated_only_dishes": len(orig_dishes - serves_dishes),
            "total_dictionary_dishes": len(all_dishes),
        },
        "top_25_serves_edges": audit_25,
    }, f, ensure_ascii=False, indent=2)
print(f"[OK] Saved 25 SERVES edges audit to {out_audit}")

# 3. Trực quan hóa đồ thị con thực tế từ NetworkX quanh cụm Đại Nội / Bờ Bắc & món ăn SERVES
top_rests = []
seen_r = set()
for u, v, d in serves_sorted:
    if u not in seen_r and len(top_rests) < 8:
        seen_r.add(u)
        top_rests.append(u)

sub_nodes = set(top_rests)
sub_dishes = set()
for u, v, d in serves_sorted:
    if u in sub_nodes and len(sub_dishes) < 10:
        sub_dishes.add(v)
sub_nodes |= sub_dishes

# Thêm 4 di tích tiêu biểu có cạnh NEAR_BY tới các quán trên (hoặc Đại Nội/Chùa Thiên Mụ)
attractions = [n for n in hue_places if G.nodes[n].get("node_type") == "Attraction"]
key_attrs = [n for n in attractions if any(k in str(G.nodes[n].get("name", "")).lower() for k in ["đại nội", "thiên mụ", "trường tiền", "đông ba"])][:4]
sub_nodes |= set(key_attrs)

SG = nx.DiGraph()
for n in sub_nodes:
    nd = G.nodes[n]
    SG.add_node(n, label=nd.get("name", n)[:24], ntype=nd.get("node_type", "Place"))

for u, v, d in G.edges(data=True):
    if u in sub_nodes and v in sub_nodes and d.get("relation") in ("SERVES", "NEAR_BY"):
        SG.add_edge(u, v, relation=d.get("relation"))

plt.figure(figsize=(13, 8))
pos = nx.spring_layout(SG, k=1.15, seed=42)

color_map = {"Attraction": "#e74c3c", "Restaurant": "#3498db", "Cafe": "#1abc9c", "Hotel": "#9b59b6", "Dish": "#f39c12"}
node_colors = [color_map.get(SG.nodes[n]["ntype"], "#7f8c8d") for n in SG.nodes()]
node_sizes = [1100 if SG.nodes[n]["ntype"] == "Attraction" else (850 if SG.nodes[n]["ntype"] == "Dish" else 900) for n in SG.nodes()]

serves_e = [(u, v) for u, v, d in SG.edges(data=True) if d["relation"] == "SERVES"]
nearby_e = [(u, v) for u, v, d in SG.edges(data=True) if d["relation"] == "NEAR_BY"]

nx.draw_networkx_edges(SG, pos, edgelist=nearby_e, edge_color="#7f8c8d", style="dashed", alpha=0.65, width=1.4, arrows=False)
nx.draw_networkx_edges(SG, pos, edgelist=serves_e, edge_color="#d35400", width=1.8, alpha=0.85, arrows=True, arrowsize=14)
nx.draw_networkx_nodes(SG, pos, node_color=node_colors, node_size=node_sizes, edgecolors="#2c3e50", linewidths=1.2)
labels = {n: SG.nodes[n]["label"] for n in SG.nodes()}
nx.draw_networkx_labels(SG, pos, labels=labels, font_size=8.5, font_weight="bold")

from matplotlib.lines import Line2D
legend_elems = [
    Line2D([0], [0], marker="o", color="w", label="Di tích / Điểm tham quan (Attraction)", markerfacecolor="#e74c3c", markersize=10),
    Line2D([0], [0], marker="o", color="w", label="Nhà hàng / Quán ăn (Restaurant)", markerfacecolor="#3498db", markersize=10),
    Line2D([0], [0], marker="o", color="w", label="Món đặc sản (Dish)", markerfacecolor="#f39c12", markersize=10),
    Line2D([0], [0], color="#d35400", lw=2, label="Quan hệ phục vụ món (SERVES)"),
    Line2D([0], [0], color="#7f8c8d", lw=1.5, ls="--", label="Quan hệ lân cận không gian (NEAR_BY)"),
]
plt.legend(handles=legend_elems, loc="upper left", frameon=True, facecolor="white", framealpha=0.92, fontsize=9)
plt.title(f"Đồ thị con thực tế trích xuất từ NetworkX ({SG.number_of_nodes()} nút, {SG.number_of_edges()} cạnh SERVES & NEAR_BY tại Huế)", fontsize=12, fontweight="bold", pad=12)
plt.axis("off")
plt.tight_layout()

fig_docs = ROOT / "docs" / "figures" / "hue_kg_real_subgraph.png"
fig_tex = ROOT / "thesis-latex" / "img" / "hue_kg_real_subgraph.png"
plt.savefig(fig_docs, dpi=220, bbox_inches="tight")
shutil.copy2(fig_docs, fig_tex)
plt.close()
print(f"[OK] Saved real NetworkX subgraph to {fig_docs} and {fig_tex}")

# 4. Thử gọi API Colab lấy câu trả lời thực tế của Spatial GraphRAG cho TC-02, TC-04, TC-41
API_URL = "https://finale-armful-cameo.ngrok-free.dev/api/v1/chat"
sample_qs = [
    ("TC-02", "Sau khi tham quan Chùa Thiên Mụ, gần đó có quán bánh ướt thịt nướng nào ngon không?"),
    ("TC-04", "Gần lăng Tự Đức có quán bánh bèo, bánh nậm nào ngon chuẩn vị?"),
    ("TC-41", "Sau khi tham quan Đại Nội thì nên đi đâu tiếp gần đó trong bán kính 1,5 km?"),
]
sample_outputs = {}
for qid, qtext in sample_qs:
    try:
        payload = json.dumps({"query": qtext, "locality": "Thành phố Huế"}).encode("utf-8")
        req = urllib.request.Request(API_URL, data=payload, headers={"Content-Type": "application/json", "ngrok-skip-browser-warning": "true"}, method="POST")
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        sample_outputs[qid] = {
            "query": qtext,
            "route_taken": body.get("route_taken"),
            "confidence_score": body.get("confidence_score"),
            "matched_places": [p.get("name") for p in (body.get("matched_places") or [])[:5]],
            "answer": (body.get("answer") or "")[:360].replace("\n", " "),
        }
        print(f"[API OK] {qid}: matched={sample_outputs[qid]['matched_places']} | ans={sample_outputs[qid]['answer'][:140]}")
    except Exception as e:
        print(f"[API SKIP] {qid}: {e}")

if sample_outputs:
    with open(ROOT / "experiments" / "results" / "sample_case_outputs.json", "w", encoding="utf-8") as f:
        json.dump(sample_outputs, f, ensure_ascii=False, indent=2)

