# -*- coding: utf-8 -*-
"""
VECTOR RETRIEVER (BỘ TRUY XUẤT VECTOR TỪ CHROMADB)
Khóa luận: Hệ thống Hỏi đáp và Gợi ý Lịch trình Du lịch Thông minh
- Quản lý kết nối ChromaDB `vietnam_reviews`
- Mô hình nhúng: SentenceTransformer ('paraphrase-multilingual-MiniLM-L12-v2')
- Tính toán điểm tin cậy (Relevance/Confidence Score) dựa trên khoảng cách Cosine
"""

import os
import sys
import torch
from typing import List, Dict, Any, Optional, Tuple
import chromadb
from sentence_transformers import SentenceTransformer

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(BASE_DIR, "..", ".."))
CHROMA_DIR = os.path.join(PROJECT_ROOT, "data", "processed", "chroma_db")


def get_ascii_safe_path(path: str) -> str:
    """Chuyển đường dẫn có dấu tiếng Việt sang dạng ASCII-safe (8.3 short path hoặc relative path) trên Windows để C++ hnswlib không bị lỗi mở file."""
    if not path:
        return path
    try:
        path.encode("ascii")
        return path
    except UnicodeEncodeError:
        pass
    try:
        rel = os.path.relpath(path)
        rel.encode("ascii")
        if not rel.startswith(".."):
            return rel
    except Exception:
        pass
    if os.name == "nt" and os.path.exists(path):
        try:
            import ctypes
            buf = ctypes.create_unicode_buffer(1024)
            if ctypes.windll.kernel32.GetShortPathNameW(path, buf, 1024) > 0:
                return buf.value
        except Exception:
            pass
    return path


def load_sentence_transformer_fast(model_name: str, device: str) -> SentenceTransformer:
    """Ưu tiên nạp SentenceTransformer từ bộ nhớ đệm cục bộ (local_files_only=True) để tránh độ trễ kiểm tra mạng HuggingFace; tự động tải mạng nếu chưa có cache hoặc tự phục hồi nếu cache bị hỏng header."""
    try:
        return SentenceTransformer(model_name, device=device, local_files_only=True)
    except Exception as e_local:
        err_msg = str(e_local).lower()
        if "deserializing header" in err_msg or "header too large" in err_msg:
            import shutil
            from pathlib import Path
            for base_cache in [os.environ.get("HF_HOME", ""), str(Path.home() / ".cache" / "huggingface")]:
                if base_cache and os.path.exists(base_cache):
                    for p in Path(base_cache).rglob("*paraphrase-multilingual-MiniLM*"):
                        if p.is_dir():
                            shutil.rmtree(p, ignore_errors=True)
                        elif p.is_file():
                            try:
                                p.unlink(missing_ok=True)
                            except Exception:
                                pass
            return SentenceTransformer(model_name, device=device, force_download=True)
        try:
            return SentenceTransformer(model_name, device=device)
        except Exception as e_remote:
            if "deserializing header" in str(e_remote).lower() or "header too large" in str(e_remote).lower():
                return SentenceTransformer(model_name, device=device, force_download=True)
            raise e_remote


def clean_incomplete_hnsw_segments(chroma_dir: str):
    """Dọn dẹp các file index_metadata.pickle mồ côi khi segment chưa hoàn tất để tránh lỗi Rust HNSW segment reader."""
    if not os.path.exists(chroma_dir):
        return
    for item in os.listdir(chroma_dir):
        sub = os.path.join(chroma_dir, item)
        if os.path.isdir(sub):
            files = os.listdir(sub)
            bin_files = [f for f in files if f.endswith(".bin")]
            if "index_metadata.pickle" in files and len(bin_files) == 0:
                try:
                    os.remove(os.path.join(sub, "index_metadata.pickle"))
                except Exception:
                    pass


class VectorRetriever:
    _instance = None

    def __init__(self, chroma_dir: str = CHROMA_DIR, 
                 model_name: str = "paraphrase-multilingual-MiniLM-L12-v2"):
        self.chroma_dir = get_ascii_safe_path(chroma_dir)
        self.model_name = model_name
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        
        self.chroma_client = None
        self.collection = None
        self.model = None
        self._initialize()

    def _initialize(self):
        if not os.path.exists(self.chroma_dir):
            print(f"⚠️ [VectorRetriever] Chưa phát hiện ChromaDB tại: {self.chroma_dir}. Chạy chế độ dự phòng (fallback).")
            return

        try:
            clean_incomplete_hnsw_segments(self.chroma_dir)
            self.chroma_client = chromadb.PersistentClient(path=self.chroma_dir)
            try:
                self.collection = self.chroma_client.get_collection(name="hue_reviews")
                print("✅ [VectorRetriever] Đã kết nối ChromaDB chuyên biệt Huế (hue_reviews)!")
            except Exception:
                self.collection = self.chroma_client.get_collection(name="vietnam_reviews")
            try:
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
                self.model = load_sentence_transformer_fast(self.model_name, self.device)
            except Exception as e_model:
                if self.device != "cpu":
                    print(f"⚠️ [VectorRetriever] Fallback SentenceTransformer sang CPU do: {e_model}")
                    self.device = "cpu"
                    self.model = load_sentence_transformer_fast(self.model_name, "cpu")
                else:
                    raise e_model
            print(f"✅ [VectorRetriever] Đã kết nối ChromaDB thành công ({self.collection.count()} reviews)!")
        except Exception as e:
            print(f"⚠️ [VectorRetriever] Không thể tải ChromaDB: {e}")

    def query_reviews(self, query_text: str, n_results: int = 5, 
                      place_urls: Optional[List[str]] = None) -> Tuple[List[Dict[str, Any]], float]:
        """
        Truy vấn các review liên quan nhất.
        Trả về:
            - Danh sách reviews (kèm rating, trip_type, snippet)
            - max_confidence_score: float trong khoảng [0, 1]
        """
        if not self.collection or not self.model:
            return [], 0.0
        # Encode câu query
        try:
            query_emb = self.model.encode(
                [query_text], 
                normalize_embeddings=True, 
                device=self.device
            ).tolist()
        except Exception as e_enc:
            if self.device != "cpu":
                self.device = "cpu"
                query_emb = self.model.encode(
                    [query_text], 
                    normalize_embeddings=True, 
                    device="cpu"
                ).tolist()
            else:
                raise e_enc

        # Tạo bộ lọc where nếu có danh sách place_urls
        where_filter = None
        if place_urls:
            valid_urls = [u for u in place_urls if u]
            if len(valid_urls) == 1:
                where_filter = {"place_url": valid_urls[0]}
            elif len(valid_urls) > 1:
                where_filter = {"place_url": {"$in": valid_urls[:10]}}

        # Nếu có bộ lọc địa điểm cụ thể từ Knowledge Graph (Graph-Guided Retrieval):
        if where_filter:
            try:
                try:
                    get_res = self.collection.get(
                        where=where_filter,
                        limit=max(n_results * 6, 30),
                        include=["documents", "metadatas", "embeddings"]
                    )
                except Exception:
                    # Một số collection/shard ChromaDB lỗi khi đọc trường embeddings qua .get();
                    # đọc documents + metadatas rồi tự encode fallback bên dưới.
                    get_res = self.collection.get(
                        where=where_filter,
                        limit=max(n_results * 6, 30),
                        include=["documents", "metadatas"]
                    )
                docs = get_res.get("documents", [])
                metas = get_res.get("metadatas", [])
                stored_embs = get_res.get("embeddings", None)
                if docs:
                    import numpy as np
                    if stored_embs is not None and len(stored_embs) == len(docs):
                        doc_embs = np.array(stored_embs, dtype=np.float32)
                        norms = np.linalg.norm(doc_embs, axis=1, keepdims=True)
                        norms[norms == 0] = 1.0
                        doc_embs = doc_embs / norms
                    else:
                        try:
                            doc_embs = self.model.encode(docs, normalize_embeddings=True, device=self.device)
                        except Exception as e_doc:
                            if self.device != "cpu":
                                self.device = "cpu"
                                doc_embs = self.model.encode(docs, normalize_embeddings=True, device="cpu")
                            else:
                                raise e_doc
                    q_arr = np.array(query_emb[0], dtype=np.float32)
                    sims = np.dot(doc_embs, q_arr)
                    # Sắp xếp review theo độ tương đồng giảm dần
                    sorted_indices = np.argsort(sims)[::-1][:n_results]
                    formatted_reviews = []
                    max_conf = 0.0
                    for idx in sorted_indices:
                        s = float(sims[idx])
                        norm_s = max(0.0, min(1.0, s / 1.5 if s > 1.0 else s))
                        if norm_s > max_conf:
                            max_conf = norm_s
                        formatted_reviews.append({
                            "text": docs[idx],
                            "rating": metas[idx].get("rating", 5.0) if metas[idx] else 5.0,
                            "trip_type": metas[idx].get("trip_type", "") if metas[idx] else "",
                            "place_url": metas[idx].get("place_url", "") if metas[idx] else "",
                            "similarity": round(norm_s, 4)
                        })
                    return formatted_reviews, round(max_conf, 4)
            except Exception:
                pass
            return [], 0.0

        try:
            results = self.collection.query(
                query_embeddings=query_emb,
                n_results=n_results,
                include=["documents", "metadatas", "distances"]
            )
        except Exception:
            return [], 0.0

        docs = results.get("documents", [[]])[0]
        metas = results.get("metadatas", [[]])[0]
        dists = results.get("distances", [[]])[0]

        formatted_reviews = []
        max_confidence = 0.0

        for doc, meta, dist in zip(docs, metas, dists):
            # ChromaDB cosine distance d = 1 - cos(theta) in [0, 2] -> cos(theta) = 1 - d
            similarity = max(0.0, min(1.0, 1.0 - float(dist)))
            # Chỉ lấy các review có độ tương đồng tối thiểu để tránh kéo review rác
            if similarity < 0.40:
                continue
            
            if similarity > max_confidence:
                max_confidence = similarity

            formatted_reviews.append({
                "text": doc,
                "rating": meta.get("rating", 0.0),
                "trip_type": meta.get("trip_type", ""),
                "place_url": meta.get("place_url", ""),
                "similarity": round(similarity, 4)
            })

        return formatted_reviews, round(max_confidence, 4)

    def format_reviews_context(self, reviews: List[Dict[str, Any]]) -> str:
        """Định dạng các review thành đoạn trích dẫn cô đọng cho LLM."""
        if not reviews:
            return ""

        lines = ["### [NHẬN XÉT THỰC TẾ CỦA KHÁCH DU LỊCH (THAM KHẢO THÊM)]"]
        for idx, rev in enumerate(reviews, 1):
            rating_star = f"⭐ {rev['rating']}/5" if rev['rating'] > 0 else ""
            snippet = rev['text'].replace('\n', ' ').strip()
            if len(snippet) < 15:
                continue
            lines.append(f"{idx}. {rating_star} \"{snippet[:250]}\"")
        return "\n".join(lines) if len(lines) > 1 else ""


_vector_retriever = None

def get_vector_retriever() -> VectorRetriever:
    global _vector_retriever
    if _vector_retriever is None:
        _vector_retriever = VectorRetriever()
    return _vector_retriever


if __name__ == "__main__":
    v_retriever = get_vector_retriever()
    print(f"✅ Đã nạp Vector Retriever thành công (Device: {v_retriever.device.upper()})")
    
    q = "Bún bò Huế ở đâu ngon đậm đà?"
    revs, score = v_retriever.query_reviews(q, n_results=3)
    print(f"🔍 Truy vấn: '{q}' -> Confidence Score: {score}")
    print(v_retriever.format_reviews_context(revs))
