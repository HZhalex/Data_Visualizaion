# Phương Pháp Luận, Kiểm Soát Chất Lượng & Hạn Chế Nguồn

Tài liệu tổng hợp căn cứ khoa học cho mục **Phương pháp luận & Hạn chế nghiên cứu** trong báo cáo cuối kỳ môn Trực quan hóa dữ liệu.

---

## 1. Kiểm Toán Phương Trình Bảo Toàn & Toàn Vẹn Dữ Liệu

Trong đợt chạy dữ liệu thật (`mode: live`, [dataset_manifest.json](../outputs/dataset_manifest.json)):

- **Phương trình bảo toàn (`Đầu vào = Giữ lại + Quarantine + Loại trùng`):**
  - `9.846` (Staging) → `9.842` sau Bước 02 (`4` lỗi kỹ thuật) → `9.171` sau Bước 03 (`671` trùng URL) → `8.655` sau Bước 04 (`516` phi CNTT) → `8.655` sau Bước 05.
  - **Sai lệch = `0`** trên cả từng bước lẫn tổng thể End-to-End (`8.655 + 520 + 671 = 9.846`).
- **Khử trùng chéo đa sàn Tầng 2:** Gắn cờ `is_fp_dup = True` cho `234` tin trùng chéo giữa nhiều sàn (ví dụ `arbeitnow × ashby`, `arbeitnow × greenhouse`, `arbeitnow × jobicy`), thu được **`8.007` tin CNTT duy nhất hợp lệ** trên 10 quốc gia đại diện (`n = 8.011` tính cả 4 tin ngoài nhóm 10 nước là `NL/BR/MY` đã lọc khỏi mart).
- **Kiểm tra tách nguồn nhạy cảm:**
  - `0%` tin từ nguồn `REMOTE_ONLY` (`jobicy`, `himalayas`, `remoteok`, `remotive`) lọt vào `mart_t2_workmode_by_country.csv`.
  - `0%` tin thiếu JD đầy đủ (`glints`, `jp_boards`...) lọt vào `mart_t2_tech_cooccurrence.csv`.
  - `0` cột `salary` hoặc `ai_adoption` xuất hiện trong bất kỳ mart CSV nào.
- **Bộ Canary 28 mẫu đa ngôn ngữ (`EN/VI/ZH/JA/KO/DE`):** Đạt **28/28 PASS** trong chế độ `--dry-run`, kiểm chứng riêng regex CJK (`熟悉Python开发`, `React経験者`), phân tách `Java` vs. `JavaScript`, `C` vs. `C++`/`C#`, `SQL` vs. `SQL Server`, và ngưỡng full JD riêng cho CJK (`>= 120` ký tự vs. `>= 250` ký tự Latinh).

---

## 2. Cơ Sở Lý Thuyết Trực Quan Hóa (8 Biểu Đồ)

Mọi biểu đồ trong `outputs/figures/` tuân thủ:
1. **Cleveland & McGill (1984):** Ưu tiên mã hóa bằng vị trí trên trục chung (line chart, horizontal bar, bump chart, small multiples) và cường độ màu cho ma trận heatmap; **cấm Pie Chart, 3D Chart, Word Cloud, và Dual-axis lệch tỷ lệ**.
2. **Tamara Munzner (What–Why–How):** Mỗi biểu đồ phục vụ 1 câu hỏi phân tích rõ ràng trên đúng 1 luồng (hoặc tách 2 panel độc lập như Biểu đồ 02 và 07).
3. **Edward Tufte (Data-Ink Ratio):** Tắt viền trên/phải, lưới mảnh (`alpha=0.25`), màu nhấn duy nhất cho Việt Nam (`#D62828`) nổi bật trên nền trung tính của 9 thị trường đối chiếu, bắt buộc có **Action Title + Subtitle + Footer ghi rõ nguồn & cỡ mẫu `n`**.

---

## 3. Hạn Chế Nguồn & Độ Lệch Chọn Mẫu (Báo Cáo Minh Bạch)

| Hạng mục | Thực trạng ghi nhận | Cách xử lý trong phân tích |
|---|---|---|
| `us_themuse` (Mỹ) | HTTP `404` khi probe thực tế (`2026-12-18`) — endpoint công khai ngừng hoạt động | Đánh dấu `status: blocked` trong `configs/sources_registry.yaml`, ghi nhật ký tại `outputs/audit_logs/source_issues.md`; không tự tạo endpoint giả |
| `world_bank_ict` | Lần tải đầu bị `ReadTimeout` (đã ghi `source_issues.md`), **thử lại thành công** và đã lưu 2 file JSON (`0,03 MB`) | Giữ nguyên log lịch sử trong `source_issues.md`, xác nhận dữ liệu có sẵn tại `data/01_raw/external/world_bank_ict/` |
| **Úc (`AU`) & Trung Quốc (`CN`) — Luồng 2** | `AU` đạt `n = 186` (thiếu 14 tin chạm mốc 200); `CN` đạt `n = 94` (các sàn lớn nội địa yêu cầu đăng nhập/chống bot) | Giữ nguyên cả 10 nước theo yêu cầu so sánh, gắn cờ cảnh báo `* [WARN: LOW_N]` trực tiếp trên biểu đồ 04, 05 và footer |
| **Nhật Bản (`JP`) — `jp_boards`** | Nguồn `JapanDev/TokyoDev` thiên về kỹ sư nói tiếng Anh; trang listing không có full JD (`has_full_description = False`) | Ghi chú thiên lệch trong `labels_vi.yaml` và loại khỏi mart đồng xuất hiện kỹ năng |
| **Việt Nam (`VN`) — `glints` & sàn nội địa** | `glints` chỉ trả listing không JD; chưa chạy trình duyệt thủ công `itviec`/`topcv` | Loại `glints` khỏi mart co-occurrence (`VN` còn `n = 432` full JD từ `vietnamworks` + ATS quốc tế) |
| **Stack Overflow 2025–2026** | Quy mô khảo sát toàn cầu thu hẹp mạnh so với 2021–2023 nên mẫu năm 2026 của `VN/SG/KR/JP/CN` `< 200` (riêng `VN 2026` có `n = 43` phản hồi câu hỏi ngôn ngữ) | Hiển thị chính xác `n` trên footer Biểu đồ 03 và diễn giải kết hợp với **GitHub Innovation Graph** (`VN` có `3,24 triệu` tài khoản hoạt động Q2/2026) |
| **Chấm tay Precision/Recall bộ lọc CNTT** | Đã xuất sẵn 200 mẫu cân bằng (`100 it_confirmed` + `100 non_it`) tại `outputs/audit_logs/04_qc_sample_200.csv` và `100` mẫu `ambiguous` tại `04_ambiguous_sample.csv` | Cần điền cột `manual_label` trước khi công bố chỉ số Precision/Recall định lượng (mục tiêu ≥ 92%) trong báo cáo |
