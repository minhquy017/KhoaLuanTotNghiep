# -*- coding: utf-8 -*-
import os, sys, json, time, hashlib, io
import urllib.request, urllib.parse
from pathlib import Path
from PIL import Image

ROOT = Path(r"d:\Khóa luận")
INDEX_PATH = ROOT / "data" / "processed" / "visual_database" / "landmark_image_index.json"
OUT_DIR = ROOT / "data" / "processed" / "visual_oos_100"
OUT_DIR.mkdir(parents=True, exist_ok=True)
MANIFEST_PATH = OUT_DIR / "oos_manifest.json"

TARGETS = [
    ("place_8875", "Đại Nội Huế", "Kinh thành", ["Imperial City Hue", "Meridian Gate Hue", "Ngo Mon Hue"]),
    ("place_8884", "Điện Thái Hòa", "Kinh thành", ["Thai Hoa Palace", "Dien Thai Hoa"]),
    ("place_8876", "Chùa Thiên Mụ", "Cổ tự", ["Thien Mu Pagoda Hue", "Thien Mu"]),
    ("place_8880", "Lăng Tự Đức", "Lăng tẩm", ["Tomb of Tu Duc", "Lang Tu Duc"]),
    ("place_8879", "Lăng Khải Định", "Lăng tẩm", ["Tomb of Khai Dinh", "Lang Khai Dinh"]),
    ("place_8878", "Lăng Minh Mạng", "Lăng tẩm", ["Tomb of Minh Mang", "Lang Minh Mang"]),
    ("custom_attr_01", "Lăng Gia Long", "Lăng tẩm", ["Tomb of Gia Long", "Lang Gia Long"]),
    ("place_9906", "Lăng Thiệu Trị", "Lăng tẩm", ["Tomb of Thieu Tri", "Lang Thieu Tri"]),
    ("place_8881", "Lăng Đồng Khánh", "Lăng tẩm", ["Tomb of Dong Khanh", "Lang Dong Khanh"]),
    ("custom_local_31", "Cung An Định", "Kinh thành", ["An Dinh Palace", "Cung An Dinh"]),
    ("place_8919", "Cầu Trường Tiền", "Thắng cảnh", ["Truong Tien Bridge", "Trang Tien Bridge"]),
    ("place_9910", "Đàn Nam Giao", "Lăng tẩm", ["Nam Giao Esplanade", "Dan Nam Giao"]),
    ("place_8922", "Văn Miếu Huế", "Cổ tự", ["Temple of Literature Hue", "Van Mieu Hue"]),
    ("arch_truong_quoc_hoc", "Quốc Học Huế", "Thắng cảnh", ["Quoc Hoc Hue", "Quoc Hoc High School"]),
    ("place_8920", "Chợ Đông Ba", "Thắng cảnh", ["Dong Ba Market", "Cho Dong Ba"]),
    ("place_8886", "Chùa Từ Hiếu", "Cổ tự", ["Tu Hieu Pagoda", "Chua Tu Hieu"]),
    ("place_8885", "Cầu ngói Thanh Toàn", "Thắng cảnh", ["Thanh Toan Bridge", "Cau ngoi Thanh Toan"]),
    ("custom_attr_04", "Điện Hòn Chén", "Cổ tự", ["Hon Chen Temple", "Dien Hon Chen"]),
    ("custom_attr_02", "Đồi Vọng Cảnh", "Thắng cảnh", ["Vong Canh Hill", "Doi Vong Canh"]),
    ("place_8918", "Phá Tam Giang", "Thắng cảnh", ["Tam Giang Lagoon", "Pha Tam Giang"]),
    ("custom_attr_hotinhtam", "Hồ Tịnh Tâm", "Kinh thành", ["Tinh Tam Lake", "Ho Tinh Tam"]),
    ("arch_ben_thuyen_van_lau", "Phu Văn Lâu & Nghinh Lương Đình", "Kinh thành", ["Phu Van Lau", "Nghinh Luong Dinh"]),
]

HEADERS = {"User-Agent": "HueSmartTourismThesisBot/1.0 (https://github.com/minhquy017/KhoaLuanTotNghiep)"}

def md5_bytes(b: bytes) -> str:
    return hashlib.md5(b).hexdigest()

def fetch_json(url: str):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode("utf-8"))

def search_commons(query: str, limit: int = 25):
    params = urllib.parse.urlencode({
        "action": "query",
        "generator": "search",
        "gsrsearch": f"{query} filetype:bitmap",
        "gsrnamespace": "6",
        "gsrlimit": str(limit),
        "prop": "imageinfo",
        "iiprop": "url|size|mime",
        "iiurlwidth": "800",
        "format": "json"
    })
    url = f"https://commons.wikimedia.org/w/api.php?{params}"
    data = fetch_json(url)
    pages = data.get("query", {}).get("pages", {})
    results = []
    for _, p in pages.items():
        infos = p.get("imageinfo", [])
        if not infos:
            continue
        info = infos[0]
        dl_url = info.get("thumburl") or info.get("url")
        orig_url = info.get("url")
        mime = info.get("mime", "")
        if dl_url and ("jpeg" in mime or "png" in mime or "webp" in mime):
            results.append((p.get("title", ""), dl_url, orig_url))
    return results

def main():
    idx = json.load(open(INDEX_PATH, encoding="utf-8"))
    existing_urls = set()
    existing_md5 = set()
    for item in idx:
        if item.get("source_url"):
            existing_urls.add(item["source_url"].strip())
        if item.get("source_title"):
            existing_urls.add(item["source_title"].strip())
        fp = ROOT / item.get("file_path", "")
        if fp.exists():
            existing_md5.add(md5_bytes(fp.read_bytes()))
    print(f"Loaded {len(existing_md5)} existing MD5 hashes & {len(existing_urls)} existing URLs/titles.")

    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8")) if MANIFEST_PATH.exists() else []
    seen_new_md5 = {m["md5"] for m in manifest}
    existing_counts = {}
    for m in manifest:
        existing_counts[m["place_id"]] = existing_counts.get(m["place_id"], 0) + 1
    per_target_max = 6

    for pid, pname, grp, queries in TARGETS:
        if len(manifest) >= 105:
            break
        got = existing_counts.get(pid, 0)
        if got >= per_target_max:
            continue
        for q in queries:
            if got >= per_target_max or len(manifest) >= 105:
                break
            time.sleep(1.2)
            try:
                candidates = search_commons(q, limit=25)
            except Exception as e:
                print(f"  [WARN] search failed for {q}: {e}")
                time.sleep(2.5)
                continue
            for title, dl_url, orig_url in candidates:
                if got >= per_target_max:
                    break
                if (orig_url in existing_urls) or (dl_url in existing_urls) or (title in existing_urls):
                    continue
                try:
                    req = urllib.request.Request(dl_url, headers=HEADERS)
                    with urllib.request.urlopen(req, timeout=15) as resp:
                        raw = resp.read()
                    if len(raw) < 8000:
                        continue
                    img = Image.open(io.BytesIO(raw)).convert("RGB")
                    if min(img.size) < 250:
                        continue
                    buf = io.BytesIO()
                    img.save(buf, format="JPEG", quality=88)
                    jpg_bytes = buf.getvalue()
                    h_raw = md5_bytes(raw)
                    h_jpg = md5_bytes(jpg_bytes)
                    if h_raw in existing_md5 or h_jpg in existing_md5 or h_jpg in seen_new_md5:
                        continue
                    seen_new_md5.add(h_jpg)
                    fname = f"oos_{pid}_{got+1:02d}.jpg"
                    out_fp = OUT_DIR / fname
                    out_fp.write_bytes(jpg_bytes)
                    manifest.append({
                        "image_id": fname,
                        "place_id": pid,
                        "place_name": pname,
                        "group": grp,
                        "file_path": str(out_fp.relative_to(ROOT)).replace("\\", "/"),
                        "source_url": orig_url,
                        "title": title,
                        "md5": h_jpg,
                    })
                    got += 1
                except Exception:
                    continue
            time.sleep(0.2)
        print(f"  [{pid}] {pname}: fetched {got} new out-of-sample images (total={len(manifest)})")

    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nDONE! Saved {len(manifest)} out-of-sample images to {OUT_DIR}")

if __name__ == "__main__":
    main()

