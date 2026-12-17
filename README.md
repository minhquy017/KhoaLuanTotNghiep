<div align="center">
  <img src="thesis-latex/img/logo-huet-300x300.png" alt="Logo Trường Kỹ thuật và Công nghệ - Đại học Huế (HUET)" width="92" />
  <h1>🇻🇳 Spatial GraphRAG Tourism System</h1>
  <p>
    <b>Ứng dụng đồ thị tri thức không gian và mô hình ngôn ngữ lớn trong xây dựng hệ thống hỏi đáp và gợi ý lịch trình du lịch thông minh tại thành phố Huế</b><br>
    <i>Applying Spatial Knowledge Graphs and Large Language Models to Build a Smart Tourism Q&amp;A and Itinerary Recommendation System in Hue City</i>
  </p>

  <p>
    <img src="https://img.shields.io/badge/Python-3.10%2B-blue?style=for-the-badge&logo=python&logoColor=white" alt="Python Version" />
    <img src="https://img.shields.io/badge/Framework-FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white" alt="FastAPI" />
    <img src="https://img.shields.io/badge/VLM-Qwen2.5--VL--7B-orange?style=for-the-badge" alt="Qwen2.5-VL-7B" />
    <img src="https://img.shields.io/badge/Vision-CLIP%20ViT--B%2F32-teal?style=for-the-badge" alt="CLIP ViT-B/32" />
    <img src="https://img.shields.io/badge/VectorDB-ChromaDB-purple?style=for-the-badge" alt="ChromaDB" />
    <img src="https://img.shields.io/badge/Orchestrator-LangGraph-darkgreen?style=for-the-badge" alt="LangGraph" />
    <img src="https://img.shields.io/badge/Frontend-Vite%208%20%7C%20Leaflet-blueviolet?style=for-the-badge&logo=vite&logoColor=white" alt="Vite Leaflet" />
    <img src="https://img.shields.io/badge/Tests-93%20cases-brightgreen?style=for-the-badge" alt="Tests 93 cases" />
    <img src="https://img.shields.io/badge/Thesis-108%20pages%20(HUET)-darkred?style=for-the-badge&logo=latex&logoColor=white" alt="Thesis 108 pages" />
    <img src="https://img.shields.io/badge/License-MIT-lightgrey?style=for-the-badge" alt="MIT License" />
  </p>

  <p>
    <a href="#-giao-diện-thực-nghiệm-web-showcase">Giao diện Demo</a> ·
    <a href="#-kết-quả-thực-nghiệm-nổi-bật">Kết quả Benchmark</a> ·
    <a href="#-kiến-trúc-hệ-thống-4-tầng">Kiến trúc 4 Tầng</a> ·
    <a href="#-hướng-dẫn-cài-đặt--khởi-chạy">Cài đặt &amp; Chạy</a> ·
    <a href="#-tổng-quan-api-endpoints-fastapi">API Endpoints</a> ·
    <a href="#-biên-dịch-báo-cáo-khóa-luận--đồng-bộ-word">Khóa luận LaTeX</a>
  </p>
</div>

---

## 📌 Giới thiệu Tổng quan

Đề tài giải quyết vấn đề **Ảo giác Thực thể (Entity Hallucination)** và **Vi phạm Không gian (Spatial Violation)** vốn là điểm yếu phổ biến của Zero-shot LLM và Naive Vector RAG khi ứng dụng vào bài toán hỏi đáp, gợi ý ẩm thực và lập lịch trình du lịch tại đô thị di sản có địa hình chia cắt tự nhiên như Thành phố Huế.

Hệ thống kết hợp **Đồ thị Tri thức Không gian (Spatial Knowledge Graph)** với **máy trạng thái LangGraph**, **nhận diện thị giác đa phương thức (CLIP ViT-B/32 + Qwen2.5-VL:7B)**, **định tuyến đường bộ OSRM** và **giao diện bản đồ Web GIS tương tác** để đạt **0,0% vi phạm không gian** và **100,0% tỷ lệ câu hợp lệ về thực thể & cự ly** trên bộ chuẩn kiểm thử 100 kịch bản tại Huế.

* **Loại hình:** Khóa luận Tốt nghiệp Đại học — Ngành Khoa học Dữ liệu và Trí tuệ Nhân tạo (`AI-K3`, 2022–2026)
* **Đơn vị:** Trường Kỹ thuật và Công nghệ — Đại học Huế (HUET)
* **Sinh viên thực hiện:** **Lê Hoàng Minh Quý** (MSSV: `22E1020018`)
* **Giảng viên hướng dẫn:** **TS. Hồ Quốc Dũng**
* **Phạm vi dữ liệu:** Đồ thị tri thức không gian chuyên biệt tại **Thành phố Huế** (`612` địa điểm, `570` món đặc sản, `1.183` nút thực thể, `6.527` cạnh quan hệ, `44.355` bài đánh giá TripAdvisor, `3.528` ảnh thực địa phục vụ CLIP).

---

## 🖥️ Giao diện Thực nghiệm (Web Showcase)

<p align="center">
  <img src="thesis-latex/img/web_main_interface.png" alt="Giao diện chính Adaptive Web Studio Spatial GraphRAG Cố đô Huế" width="100%" />
  <br>
  <em><b>Adaptive Web Studio:</b> Bản đồ GIS tương tác (Leaflet), Trợ lý Hỏi đáp AI và Tiện ích Khí tượng Du lịch Huế thời gian thực.</em>
</p>

<table>
  <tr>
    <td width="50%" align="center">
      <img src="thesis-latex/img/web_chat_spatial_rag.png" alt="Luồng suy luận Agentic Spatial GraphRAG và XAI" width="100%" />
      <br>
      <b>Hỏi đáp Spatial GraphRAG & Giải trình XAI</b><br>
      <sub>Hiển thị trực quan 4 bước suy luận LangGraph + lọc bán kính không gian và độ tin cậy 94%.</sub>
    </td>
    <td width="50%" align="center">
      <img src="thesis-latex/img/web_route_itinerary_map.png" alt="Điều hướng tuyến tour tối ưu trên bản đồ OSRM" width="100%" />
      <br>
      <b>Định tuyến Tour Thông minh qua OSRM</b><br>
      <sub>Vẽ tuyến đường thực tế qua từng điểm dừng (<code>A → 2 → 3 → 4</code>) bám sát mạng đường bộ & cầu sông Hương.</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="thesis-latex/img/web_trip_budget.png" alt="Bảng dự toán ngân sách chuyến đi và vé tuyến gộp" width="100%" />
      <br>
      <b>Dự toán Ngân sách & Vé Tuyến Gộp Di tích</b><br>
      <sub>Tự động khớp vé tuyến gộp ưu đãi (tiết kiệm 80.000–120.000 đ), bóc tách chi phí và xuất PDF A4.</sub>
    </td>
    <td width="50%" align="center">
      <img src="thesis-latex/img/web_heritage_passport.png" alt="Sổ tay Du lịch và Hộ chiếu Khám phá Di sản" width="100%" />
      <br>
      <b>Sổ tay Du lịch & Hộ chiếu Khám phá Di sản</b><br>
      <sub>Theo dõi tiến độ check-in di sản theo cấp bậc và đồng bộ địa điểm yêu thích trên Cloud Firestore.</sub>
    </td>
  </tr>
</table>

---

## 🚀 Kết quả Thực nghiệm Nổi bật

### 1. Đối sánh Định lượng trên 100 Kịch bản Du lịch Huế (GPU NVIDIA Tesla T4 16GB)

| Chỉ số Đánh giá | Zero-shot LLM | Naive RAG (Vector) | Spatial GraphRAG (Đề xuất) | Ý nghĩa Thực nghiệm |
| :--- | :---: | :---: | :---: | :--- |
| **Tỷ lệ câu có thực thể xác thực (%)** $\uparrow$ | 93,0% | 85,0% | **100,0%** | Mọi câu hỏi đều trả về ít nhất 1 địa điểm xác thực trên đồ thị |
| **Tỷ lệ câu hợp lệ cả thực thể & cự ly (%)** $\uparrow$ | 42,0% | 41,0% | **100,0%** | Đồng thời xác thực thực thể và tuân thủ bán kính không gian |
| **Grounding Rate (%)** $\uparrow$ | 85,8% | 76,0% | **100,0%** | Khóa tập ứng viên đầu ra theo nút xác thực trên đồ thị Huế |
| **Hallucination Rate (%)** $\downarrow$ | 14,2% | 24,0% | **0,0%** | Ngăn phát sinh địa danh ngoài cơ sở dữ liệu trong phạm vi đồ thị |
| **Spatial Violation Rate (%)** $\downarrow$ | 39,1% | 39,1% | **0,0%** | Lọc cứng cạnh `NEAR_BY` ($d \le 1,5$ km), tránh vượt cầu chéo tuyến |
| **Cự ly trung bình đến điểm neo** $\downarrow$ | 22,2 km | 42,3 km | **1,2 km** | Giảm ~94,6% so với Zero-shot LLM và ~97,2% so với Naive RAG |
| **Dish Alignment Rate (%)** $\uparrow$ | 56,9% | 56,2% | **62,5%** | Khớp nối thực đơn ngầm `SERVES` ($\text{Conf} \ge 0,70$); ghi nhận đánh đổi cự ly ở 25/40 câu ngoại ô |
| **Thời gian đáp ứng trung bình** $\downarrow$ | 2,0 s | 1,6 s | **7,7 s** | Chi phí suy luận đa bước LangGraph + Qwen2.5-VL:7B 4-bit |

<p align="center">
  <img src="thesis-latex/img/benchmark_spatial_comparison.png" alt="Biểu đồ đối sánh định lượng trên bộ Benchmark 100 kịch bản Huế" width="95%" />
  <br>
  <em>Biểu đồ đối sánh 4 nhóm chỉ số hiệu năng giữa Zero-shot LLM, Naive RAG (Vector) và Spatial GraphRAG.</em>
</p>

### 2. Nhận diện Điểm mốc Thị giác Đa phương thức (1.388 ảnh LOOCV & 102 ảnh Ngoài mẫu)

* **LOOCV mở rộng (1.388 ảnh / 95 di tích & làng nghề đã chuẩn hóa nhãn trùng):** Top-1 **60,3%** · Top-3 **69,5%** · Cosine TB **0,871** · **42,5 ms/ảnh**
* **Kiểm thử Ngoài mẫu (102 ảnh mới / 17 di tích):** CLIP đơn lẻ đạt Top-1 **41,2%**, Top-3 **54,9%** (`42,7 ms/ảnh`); kết hợp song song **CLIP + Qwen2.5-VL:7B** (trên 34 ảnh phân tầng) nâng tỷ lệ nhận diện đúng trong câu trả lời lên **47,1%** (so với **29,4%** khi chỉ neo theo CLIP).

> [!NOTE]
> Chi tiết thiết lập thí nghiệm, phân tích từng ca đối chứng và toàn văn 100 kịch bản kiểm thử xem tại [Báo cáo Khóa luận (PDF)](thesis-latex/main.pdf) và [Báo cáo Benchmark](docs/BAO_CAO_THI_NGHIEM_BENCHMARK.md).

---

## 🏗️ Kiến trúc Hệ thống 4 Tầng

<p align="center">
  <img src="thesis-latex/img/system_architecture.png" alt="Kiến trúc 4 Tầng Hệ thống Spatial GraphRAG" width="100%" />
  <br>
  <em>Kiến trúc tổng thể 4 tầng: Lưu trữ Đa nguồn → Tri thức & Chỉ mục Không gian → Điều phối LangGraph/VLM → Ứng dụng Web & API.</em>
</p>

<details>
<summary><b>🔍 Xem chi tiết các Sơ đồ Chuyên sâu (Đồ thị Tri thức, LangGraph 5 Nút & Thị giác Đa phương thức)</b></summary>
<br>

<p align="center">
  <img src="thesis-latex/img/spatial_kg_schema.png" alt="Lược đồ cấu trúc Đồ thị Tri thức Không gian Huế" width="95%" />
  <br>
  <em><b>1. Lược đồ Đồ thị Tri thức Không gian:</b> 5 lớp thực thể (Attraction, Restaurant, Hotel, Dish, Locality) và 4 loại cạnh ngữ nghĩa–không gian.</em>
</p>

<p align="center">
  <img src="thesis-latex/img/langgraph_architecture.png" alt="Cơ chế điều phối Đồ thị trạng thái LangGraph 5 nút" width="95%" />
  <br>
  <em><b>2. Máy trạng thái LangGraph (CRAG):</b> Kiểm soát miền, truy vấn KG/Vector, chấm điểm tin cậy và rẽ nhánh Web Fallback.</em>
</p>

<p align="center">
  <img src="thesis-latex/img/visual_processing_pipeline.png" alt="Quy trình xử lý ảnh 2 pha CLIP kết hợp Qwen2.5-VL" width="95%" />
  <br>
  <em><b>3. Nhận diện Điểm mốc Thị giác 2 pha:</b> Tiền xử lý 3.528 ảnh mẫu + đối sánh HNSW CLIP ViT-B/32 và dự phòng suy luận Qwen2.5-VL:7B.</em>
</p>

</details>

---

## 📂 Cấu trúc Kho Lưu trữ

```text
.
├── src/                         # Mã nguồn hệ thống AI Core & Backend
│   ├── preprocessing/           # Làm sạch dữ liệu, chuẩn hóa tọa độ WGS84, nạp SQLite
│   ├── mining/                  # Bộ từ điển 570 món ăn & khai phá thực đơn ngầm (Conf >= 0,70)
│   ├── graph/                   # Xây dựng NetworkX Spatial KG & cKDTree Haversine
│   ├── rag/                     # Agentic GraphRAG (LangGraph, CLIP, MiniLM, Qwen2.5-VL, Weather)
│   ├── planner/                 # Thuật toán phân cụm bờ sông Hương & định tuyến OSRM
│   ├── visualization/           # Vẽ biểu đồ phân tích dữ liệu & thực nghiệm
│   └── app/                     # FastAPI Gateway (main.py, routes/, schemas/)
│
├── frontend/                    # Web Studio tương tác (Vite 8 + Leaflet + Firebase)
│   ├── index.html               # Giao diện Adaptive Studio (bản đồ GIS, chat, hộ chiếu, dự toán)
│   └── src/                     # main.js, map.js, api.js, auth.js, userStore.js,
│                                # budgetEstimator.js, weather.js, firebase.js, i18n.js
│
├── data/                        # Dữ liệu thô và dữ liệu đã xử lý
│   ├── raw/                     # Dữ liệu crawl địa điểm & 44.355+ bài nhận xét thực tế
│   ├── processed/               # knowledge_graph.pkl/.graphml, tourism_vietnam.db,
│   │                            # chroma_db/, chroma_hue_clean/, visual_database/, gazetteer
│   └── exports/                 # Tập dữ liệu xuất parquet (hue_reviews.parquet)
│
├── experiments/                 # 100 kịch bản Benchmark & script đối sánh định lượng
├── tests/                       # 12 module kiểm thử (93 test cases); run_all_tests.py (55 ca chuẩn)
├── scripts/                     # Script build đồ thị, visual index, hình vẽ, Colab & sync DOCX
│   ├── colab_backend_server.ipynb
│   ├── build_visual_index.py
│   ├── build_presentation.py
│   └── sync_latex_to_docx.py    # Đồng bộ toàn văn LaTeX sang Word (.docx)
│
├── thesis-latex/                # Toàn văn Khóa luận & Slide bảo vệ chuẩn HUET
│   ├── main.tex                 # File biên dịch chính (pdfLaTeX + BibTeX, 116 trang)
│   ├── thong-tin.tex            # Khai báo tập trung tên đề tài, tác giả, GVHD
│   ├── references.bib           # 33 tài liệu tham khảo chuẩn IEEE
│   ├── noi-dung/                # Phần I–V & Phụ lục A–C
│   ├── slide/                   # Slide bảo vệ Beamer 16:9 theo nhận diện HUET
│   └── main.pdf                 # Bản PDF hoàn chỉnh đã biên dịch
│
├── docs/                        # Toàn văn Word (.docx), báo cáo benchmark & sổ tay phản biện
├── start_demo.bat               # Khởi chạy nhanh Ollama + FastAPI + Vite Frontend trên Windows
├── stop_demo.bat                # Tắt an toàn các tiến trình demo
├── requirements.txt             # Danh sách phụ thuộc Python
└── LICENSE                      # Giấy phép MIT
```

---

## ⚡ Hướng dẫn Cài đặt & Khởi chạy

### 1. Yêu cầu Tiên quyết

* **Python** `3.10+` (khuyến nghị tạo môi trường ảo `.venv` khớp với `start_demo.bat`)
* **Node.js** `18+` & `npm`
* **Ollama** chạy cục bộ (`Qwen2.5-VL:7b`) hoặc GPU Backend trên Google Colab qua [colab_backend_server.ipynb](scripts/colab_backend_server.ipynb)
* *(Tùy chọn biên dịch báo cáo)* **MiKTeX / TeX Live** hỗ trợ `pdflatex`, `bibtex`, gói tiếng Việt `vntex` (`T5`) và `xurl`

> [!TIP]
> Nếu máy cá nhân không có GPU rời (>= 6 GB VRAM), bạn có thể mở [scripts/colab_backend_server.ipynb](scripts/colab_backend_server.ipynb) trên Google Colab (GPU T4 miễn phí) để chạy `Ollama + Qwen2.5-VL:7B` và trỏ endpoint về máy qua Ngrok tunnel.

### 2. Cài đặt Môi trường

```bash
# Clone kho lưu trữ
git clone https://github.com/minhquy017/KhoaLuanTotNghiep.git
cd KhoaLuanTotNghiep

# Tạo và kích hoạt môi trường ảo Python (.venv)
python -m venv .venv
.venv\Scripts\activate      # Windows (Linux/macOS: source .venv/bin/activate)
pip install -r requirements.txt

# Cài đặt thư viện Frontend
cd frontend
npm install
cd ..
```

### 3. Khởi chạy Hệ thống

**Cách 1 — Khởi chạy nhanh 1-click trên Windows:**

```cmd
start_demo.bat
```

Script sẽ tự kiểm tra Ollama, khởi chạy FastAPI Gateway tại cổng `8000` và Vite Web Studio tại cổng `5173`. Dùng `stop_demo.bat` để dừng toàn bộ dịch vụ.

**Cách 2 — Khởi chạy thủ công từng thành phần:**

```bash
# Terminal 1: Khởi chạy FastAPI Backend
.venv\Scripts\python.exe -m src.app.main
# Tài liệu OpenAPI (Swagger): http://localhost:8000/docs

# Terminal 2: Khởi chạy Frontend Web Studio
cd frontend
npm run dev
# Giao diện Web: http://localhost:5173
```

### 4. Kiểm thử Tự động

```bash
# Chạy bộ kiểm thử tổng hợp 7 phân hệ cốt lõi (55 test cases)
.venv\Scripts\python.exe tests/run_all_tests.py

# Hoặc chạy toàn bộ 12 module kiểm thử (93 test cases)
.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py"
```

---

## 📡 Tổng quan API Endpoints (FastAPI)

| Phương thức | Đường dẫn | Chức năng chính |
| :---: | :--- | :--- |
| `POST` | `/api/v1/chat` | Hỏi đáp du lịch đa lượt qua LangGraph, hỗ trợ ảnh Base64 (CLIP + Qwen2.5-VL) |
| `POST` | `/api/v1/chat/stream` | Truyền phát câu trả lời và tiến trình suy luận theo luồng Server-Sent Events (SSE) |
| `POST` | `/api/v1/itinerary` | Lập lịch trình đa ngày phân cụm không gian 2 bờ sông Hương & tối ưu đường bộ OSRM |
| `GET` | `/api/v1/kg/places/nearby` | Tra cứu địa điểm du lịch, ăn uống, lưu trú trong bán kính Haversine quanh tọa độ |
| `GET` | `/api/v1/kg/dishes/search` | Tìm quán ăn phục vụ món đặc sản đã bảo chứng qua cạnh `SERVES` trên KG |
| `GET` | `/api/v1/kg/places/detail` | Truy xuất hồ sơ thuộc tính bản thể học và đánh giá thực địa của một địa điểm |
| `GET` | `/health`, `/api/v1/health` | Kiểm tra trạng thái sống và kết nối KG, ChromaDB, LLM Backend |

Chi tiết schema request/response xem trực tiếp tại `http://localhost:8000/docs`.

---

## 🎓 Biên dịch Báo cáo Khóa luận & Đồng bộ Word

Báo cáo khóa luận tuân thủ quy chuẩn trình bày của Đại học Huế (*Văn bản số 1967/HD-ĐHH*), soạn thảo bằng **pdfLaTeX** (`inputenc` + `T5` + `mathptmx`) tại thư mục [thesis-latex/](thesis-latex/):

```bash
cd thesis-latex
pdflatex -interaction=nonstopmode main.tex
bibtex main
pdflatex -interaction=nonstopmode main.tex
pdflatex -interaction=nonstopmode main.tex
```

* PDF đầu ra: [thesis-latex/main.pdf](thesis-latex/main.pdf) (116 trang).
* Đồng bộ toàn văn LaTeX sang Word chuẩn HUET:

```bash
python -X utf8 scripts/sync_latex_to_docx.py
```

File Word cập nhật sẽ được xuất tại [docs/KHOA_LUAN_TOT_NGHIEP_TOAN_VAN.docx](docs/KHOA_LUAN_TOT_NGHIEP_TOAN_VAN.docx).

---

## 📜 Giấy phép & Trích dẫn

Dự án được phát hành theo giấy phép **MIT License** ([LICENSE](LICENSE)). Nếu bạn sử dụng mã nguồn, bộ dữ liệu hoặc phương pháp nghiên cứu, vui lòng trích dẫn:

```bibtex
@misc{quy2026spatialgraphrag,
  author       = {Lê Hoàng Minh Quý},
  title        = {Hệ thống Hỏi đáp và Gợi ý Lịch trình Du lịch Thông minh dựa trên Đồ thị Tri thức Không gian và Mô hình Ngôn ngữ Lớn},
  year         = {2026},
  howpublished = {Khóa luận Tốt nghiệp Đại học, Trường Kỹ thuật và Công nghệ, Đại học Huế},
  address      = {Thành phố Huế, Việt Nam}
}
```

---

<p align="center">
  <b>Trường Kỹ thuật và Công nghệ — Đại học Huế (HUET)</b><br>
  <i>Ngành Khoa học Dữ liệu và Trí tuệ Nhân tạo · Niên khóa 2022–2026</i>
</p>
