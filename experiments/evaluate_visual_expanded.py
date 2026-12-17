# -*- coding: utf-8 -*-
import os, sys, json
import numpy as np
from collections import Counter, defaultdict

sys.path.insert(0, r"d:\Khóa luận")
from src.rag.visual_retriever import get_visual_retriever

vr = get_visual_retriever()
assert vr.is_ready(), "VisualRetriever not ready!"

data = vr.collection.get(include=["embeddings", "metadatas"])
ids = data["ids"]
embs = np.asarray(data["embeddings"], dtype=np.float32)
# Normalize L2
norms = np.linalg.norm(embs, axis=1, keepdims=True)
norms[norms == 0] = 1.0
embs = embs / norms
metas = data["metadatas"]

print(f"Total embeddings in ChromaDB: {len(ids)}")

# Load index JSON to get category per image_id
idx_list = json.load(open(r"d:\Khóa luận\data\processed\visual_database\landmark_image_index.json", encoding="utf-8"))
cat_by_id = {x["image_id"]: str(x.get("category", "")).lower() for x in idx_list}

# Filter Attraction + CraftVillage where place_id has >= 2 images
pid_counts = Counter(m["place_id"] for i, m in enumerate(metas) if cat_by_id.get(ids[i], "") in ("attraction", "craftvillage"))
eval_indices = [i for i, m in enumerate(metas) if cat_by_id.get(ids[i], "") in ("attraction", "craftvillage") and pid_counts[m["place_id"]] >= 2]

print(f"LOOCV eval images (Attraction + CraftVillage, >=2/place): {len(eval_indices)} across {len([k for k,v in pid_counts.items() if v>=2])} places")

# Compute cosine similarity against ALL 3528 images (excluding self i)
all_pids = [m["place_id"] for m in metas]
sim_matrix = embs[eval_indices] @ embs.T  # shape (N_eval, 3528)

top1_hit = 0
top3_hit = 0
top1_sims = []
group_stats = defaultdict(lambda: {"n": 0, "top1": 0, "top3": 0, "sims": []})

def classify_group(name, cat):
    n = name.lower()
    if cat == "craftvillage" or any(k in n for k in ["làng", "cầu ngói", "đầm chuồn", "tam giang", "rú chá", "vọng cảnh", "trường tiền", "bạch mã", "thuận an"]):
        return "Thắng cảnh, Làng nghề & Đô thị"
    if any(k in n for k in ["lăng ", "đàn nam giao"]):
        return "Hệ thống Lăng tẩm & Đàn tế"
    if any(k in n for k in ["chùa ", "thiền viện", "nhà thờ", "điện hòn chén", "văn miếu", "văn thánh"]):
        return "Danh lam Cổ tự & Tâm linh"
    return "Quần thể Kinh thành & Cung đình"

for row_idx, db_idx in enumerate(eval_indices):
    sims = sim_matrix[row_idx].copy()
    sims[db_idx] = -1e9  # Exclude self (LOOCV)
    top3_idx = np.argsort(sims)[::-1][:3]
    true_pid = metas[db_idx]["place_id"]
    pred_pids = [all_pids[j] for j in top3_idx]
    best_sim = float(sims[top3_idx[0]])
    
    t1 = int(pred_pids[0] == true_pid)
    t3 = int(true_pid in pred_pids)
    top1_hit += t1
    top3_hit += t3
    top1_sims.append(best_sim)
    
    grp = classify_group(metas[db_idx].get("place_name", ""), cat_by_id.get(ids[db_idx], ""))
    group_stats[grp]["n"] += 1
    group_stats[grp]["top1"] += t1
    group_stats[grp]["top3"] += t3
    group_stats[grp]["sims"].append(best_sim)

N = len(eval_indices)
print(f"\n=== EXPANDED LOOCV OVERALL (N={N}) ===")
print(f"Top-1: {top1_hit}/{N} = {top1_hit/N*100:.1f}%")
print(f"Top-3: {top3_hit}/{N} = {top3_hit/N*100:.1f}%")
print(f"Mean Cosine Sim: {np.mean(top1_sims):.3f}")

print("\n=== BY GROUP ===")
for grp, st in group_stats.items():
    n = st["n"]
    print(f"  {grp}: N={n}, Top-1={st['top1']/n*100:.1f}% ({st['top1']}/{n}), Top-3={st['top3']/n*100:.1f}% ({st['top3']}/{n}), Sim={np.mean(st['sims']):.3f}")

