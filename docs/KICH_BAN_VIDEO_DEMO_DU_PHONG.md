# Kịch bản Quay Video Demo Dự phòng (2–3 phút) — Bảo vệ Khóa luận Spatial GraphRAG

> **Mục đích:** Dự phòng trường hợp mạng phòng bảo vệ chập chờn hoặc Google Colab ngắt kết nối GPU. Quay màn hình Full HD (1920×1080, 30fps) bằng OBS Studio hoặc Xbox Game Bar (`Win + G`), không cần thu tiếng (tự thuyết minh trực tiếp trước Hội đồng).

---

## Chuẩn bị trước khi bấm quay (2 phút)
1. Mở sẵn backend GPU trên Google Colab (`qwen2.5vl:7b` đã warm-up) và frontend web ở chế độ toàn màn hình (ẩn thanh bookmark trình duyệt).
2. Chuẩn bị sẵn 1 ảnh chụp di tích rõ nét (ví dụ: *Ngọ Môn – Đại Nội Huế* hoặc *Tháp Phước Duyên – Chùa Thiên Mụ*) trên Desktop để tải lên nhanh.
3. Kiểm tra góc trên giao diện hiển thị thời tiết Huế thời gian thực (Open-Meteo) và bản đồ Leaflet đã nạp đủ cụm điểm.

---

## 4 Phân cảnh Demo cốt lõi (~2 phút 30 giây)

### Cảnh 1: Hỏi đáp ẩm thực có ràng buộc không gian (0:00 – 0:40)
- **Thao tác:** Gõ câu hỏi: `Ăn bún bò ở đâu ngon và gần Đại Nội Huế nhất?`
- **Điểm nhấn cần giữ trên màn hình 5–8 giây:**
  - Phản hồi truyền luồng (SSE) liệt kê quán xác thực trong bán kính $d \le 1{,}5\text{ km}$ cùng bờ Bắc sông Hương (không gợi ý vượt cầu sang bờ Nam).
  - Nhấp vào 1 thẻ địa điểm gợi ý $\rightarrow$ Bản đồ tự động bay (`flyTo`) tới đúng vị trí quán, mở ngăn kéo thông tin chi tiết kèm điểm sao và nhận xét.
- **Lời thuyết minh gợi ý:** *"Khác với LLM thông thường dễ bịa tên quán hoặc gợi ý sang bờ Nam, Spatial GraphRAG lọc cứng qua cạnh `NEAR_BY` ($d \le 1{,}5\text{ km}$) và thực đơn ngầm `SERVES` nên 100% địa điểm đều có tọa độ thật trên bản đồ."*

### Cảnh 2: Hỏi tiếp đa lượt với Trí nhớ ngữ cảnh (0:40 – 1:10)
- **Thao tác:** Gõ tiếp câu nối (có đại từ đồng tham chiếu): `Quanh đó có quán cà phê nào yên tĩnh không?`
- **Điểm nhấn:** Hệ thống tự phân giải đại từ *"quanh đó"* về điểm neo *Đại Nội Huế* trong $< 1\text{ ms}$ và gợi ý quán cà phê lân cận ngay khu vực Kinh thành.

### Cảnh 3: Nhận diện điểm mốc thị giác đa phương thức (1:10 – 1:45)
- **Thao tác:** Nhấn biểu tượng tải ảnh $\rightarrow$ chọn ảnh *Chùa Thiên Mụ* (hoặc *Ngọ Môn*), gõ kèm `Đây là đâu và gần đó ăn gì ngon?`
- **Điểm nhấn:**
  - Nhánh CLIP ViT-B/32 đối sánh trên kho 3.528 ảnh (`hue_landmarks_visual`) kết hợp Qwen2.5-VL nhận diện đúng tên di tích, khóa nút neo trên đồ thị và gợi ý luôn món ăn lân cận.

### Cảnh 4: Lập lịch trình phân cụm 2 bờ sông Hương, định tuyến OSRM & Dự toán ngân sách (1:45 – 2:30)
- **Thao tác:** Gõ: `Lập lịch trình 2 ngày khám phá di sản và ẩm thực Huế cho 2 người`
- **Điểm nhấn:**
  - Hiển thị lịch trình tách bạch Ngày 1 (bờ Bắc: Kinh thành, Chùa Thiên Mụ) – Ngày 2 (bờ Nam: Lăng Tự Đức, Lăng Khải Định), vẽ tuyến đường bộ OSRM bám sát cầu và đường phố trên bản đồ.
  - Mở **Bảng dự toán ngân sách** $\rightarrow$ chỉ rõ hệ thống tự động áp dụng **vé gộp tuyến 3 điểm (420.000 VNĐ/người)** tiết kiệm 80.000 VNĐ so với mua vé lẻ, và nút xuất PDF khổ A4.

---

## Mẹo chốt hạ khi trình chiếu video
- Đặt tên file rõ ràng `Demo_SpatialGraphRAG_Hue_Backup.mp4`, lưu sẵn trong cùng thư mục với file Slide `BaoVe_KhoaLuan_SpatialGraphRAG_20phut.pptx` và chép thêm 1 bản vào USB dự phòng.

