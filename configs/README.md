# `configs/` — Cấu Hình Tập Trung & Từ Điển Chuẩn Hóa

## 1. Vai trò thư mục
Lưu trữ toàn bộ tham số nghiệp vụ, danh mục nguồn dữ liệu, luật lọc miền CNTT, từ điển chuẩn hóa 6 ngôn ngữ (`EN / VI / ZH / JA / KO / DE`), nhãn hiển thị Tiếng Việt, bộ mẫu Canary kiểm toán và quy chuẩn thẩm mỹ biểu đồ. Mọi file `.py` trong `src/` và `pipeline/` bắt buộc đọc từ đây, không được hardcode.

## 2. Input → Output / Schema
- **Input:** Không có input động; được duy trì có kiểm soát theo Git.
- **Output (cung cấp cho `src/` & `pipeline/`):**
  - `countries_benchmark.yaml`: Danh sách 10 quốc gia chuẩn ISO-2, phân vùng, thành phố trọng tâm & tên bản địa.
  - `sources_registry.yaml`: Sổ đăng ký toàn bộ nguồn Luồng 1 & Luồng 2 (loại truy cập, `priority_tier`, `is_remote_only_source`, `sector_bias`, `status`).
  - `so_schema_map.yaml`: Bản đồ đồng nhất tên cột Stack Overflow Developer Survey 2021–2026 chống Schema Drift.
  - `it_filter_rules.yaml`: Quy tắc phân loại 3 trạng thái `it_confirmed | non_it | ambiguous` đa ngôn ngữ.
  - `taxonomy_roles.yaml`: Bộ quy tắc ánh xạ về 14 nhóm chức danh CNTT + `software_other`.
  - `taxonomy_skills.yaml`: Từ điển chuẩn hóa công nghệ kèm quy tắc chống trùng từ và lookaround CJK.
  - `taxonomy_seniority.yaml`: Từ điển chuẩn hóa `seniority` và `work_mode` cho 6 ngôn ngữ.
  - `labels_vi.yaml`: Từ điển ánh xạ duy nhất từ mã khóa chuẩn sang nhãn Tiếng Việt cho Mart & Biểu đồ.
  - `canary_ids.yaml`: Bộ 25–30 bản ghi kiểm toán cố định theo dõi xuyên suốt Bước 01 → 06.
  - `viz_style.py`: Bảng màu (VN nổi bật `#D62828`), typography Tiếng Việt, kích thước xuất bản 300 DPI.

## 3. File được phép vs. Cấm sửa
- **Được phép sửa:** Tất cả các file YAML và `viz_style.py` khi tinh chỉnh từ điển, bổ sung nguồn mới hoặc cập nhật trạng thái `blocked` (kèm commit rõ lý do).
- **Cấm sửa bừa bãi:** Không xóa mã khóa chuẩn trong `taxonomy_roles.yaml` hay `labels_vi.yaml` khi đã có mart phụ thuộc mà chưa cập nhật đồng bộ unit test.

## 4. Lệnh chạy & kiểm tra
```powershell
.\.venv\Scripts\ruff check configs/
.\.venv\Scripts\ruff format --check configs/
.\.venv\Scripts\python -c "import yaml, pathlib; [yaml.safe_load(p.read_text(encoding='utf-8')) for p in pathlib.Path('configs').glob('*.yaml')]; print('YAML OK')"
```
