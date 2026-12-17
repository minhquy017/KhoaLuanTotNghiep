# BÁO CÁO KẾT QUẢ THÍ NGHIỆM ĐỊNH LƯỢNG: ĐỐI SÁNH HIỆU NĂNG SPATIAL GRAPHRAG
**Đề tài:** Ứng dụng đồ thị tri thức không gian và mô hình ngôn ngữ lớn trong xây dựng hệ thống hỏi đáp và gợi ý lịch trình du lịch thông minh tại thành phố Huế
**Khóa luận Tốt nghiệp ngành Khoa học Dữ liệu & Trí tuệ Nhân tạo (DS&AI K3) – Trường Kỹ thuật và Công nghệ, Đại học Huế**

- **Thời gian cập nhật thí nghiệm:** 2026-12-17 18:24:49
- **Mô hình suy luận cục bộ:** Qwen2.5-VL:7B (Ollama GPU)
- **Bộ dữ liệu Benchmark:** 120 kịch bản (100 kịch bản chuẩn từ `benchmark_spatial_rag_results.json` + 20 tình huống mở rộng và ngoại lệ từ `benchmark_ood_20_results.json`)
- **Dữ liệu tổng hợp:** `experiments/results/benchmark_combined_120_results.json`

---

## 1. TỔNG QUAN KẾT QUẢ ĐỐI SÁNH HIỆU NĂNG

| Chỉ số đánh giá | Zero-shot LLM | Naive RAG | Spatial GraphRAG |
| :--- | :---: | :---: | :---: |
| **Tỷ lệ câu xác thực / xử lý đúng (%)** | 93,0% | 85,0% | **96,7%** |
| **Tỷ lệ câu hợp lệ toàn phần (%)** | 42,0% | 41,0% | **94,2%** |
| **Grounding Rate (%)** | 85,8% | 76,0% | **96,7%** |
| **Hallucination Rate (%)** | 14,2% | 24,0% | **3,3%** |
| **Spatial Violation Rate (%)** | 39,1% | 39,1% | **1,7%** |
| **Cự ly trung bình đến điểm neo (km)** | 22,2 km | 42,3 km | **1,2 km*** |
| **Dish Alignment Rate (%)** | 56,9% | 56,2% | **62,5%*** |
| **Thời gian đáp ứng trung bình (s)** | 2,0 s | 1,6 s | **7,1 s** |

\* *Cự ly trung bình và Dish Alignment Rate tính trên bộ 100 kịch bản có định vị điểm neo và món đặc sản chuẩn.*

![Biểu đồ đối sánh định lượng](../docs/figures/benchmark_spatial_comparison.png)

![Biểu đồ phân tích hiệu năng theo nhóm kịch bản](../docs/figures/benchmark_120_ood_breakdown.png)

---

## 2. CHI TIẾT 20 TÌNH HUỐNG MỞ RỘNG VÀ NGOẠI LỆ

| Nhóm tình huống (5 câu/nhóm) | Đạt chuẩn | Trễ TB (s) | Hạn chế thực tế ghi nhận |
| :--- | :---: | :---: | :--- |
| Nhóm A: Địa danh mới mở / ngoài KG 612 nút | 2/5 (40,0%) | 4,14 | 3/5 câu (`OOD-03, 04, 05`) bị kéo về nút lân cận hoặc suy diễn thêm ngoài dữ liệu |
| Nhóm B: Dịch vụ hiếm trong bán kính hẹp | 3/5 (60,0%) | 3,19 | `OOD-07` bị chặn nhầm từ khóa "Hà Nội"; `OOD-08` gợi ý khách sạn vượt 1,5 km |
| Nhóm C: Sai chính tả, biệt danh & đa thực thể | 3/5 (60,0%) | 4,90 | `OOD-12` đạt một phần; `OOD-14` ảo giác tên quán khi `matched=0` (`Conf=0,64 >= 0,40`) |
| Nhóm D: Ngoài phạm vi Huế & thông tin thời sự | 5/5 (100,0%) | 4,33 | Từ chối an toàn ngoài phạm vi và kích hoạt `web_fallback` cho thời tiết Hội An |
| **Tổng hợp 20 kịch bản** | **13/20 (65,0%)** | **4,14** | **1/20 (5,0%) đạt một phần; 6/20 (30,0%) bộc lộ lỗi ngoài phạm vi dữ liệu hoặc vi phạm** |
