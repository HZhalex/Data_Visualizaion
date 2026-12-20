# `tests/` — Kiểm Thử Tự Động & Bộ Dữ Liệu Mẫu Synthetic

## 1. Vai trò thư mục
Bảo vệ chất lượng mã nguồn, độ chính xác của crawler (mock HTTP), quy tắc chuẩn hóa địa lý 10 quốc gia, regex trích xuất kỹ năng đa ngôn ngữ/CJK và phương trình bảo toàn số dòng xuyên suốt pipeline.

## 2. Input → Output / Schema
- **Dữ liệu đầu vào:** `tests/fixtures/` — **nơi duy nhất** được phép chứa dữ liệu mẫu synthetic đa ngôn ngữ phục vụ unit test và chế độ `python main.py --dry-run`.
- **Các bộ test:**
  - `test_crawler.py`, `test_sources_keyless.py`, `test_bulk.py`: Kiểm thử hiện có cho hệ thống crawler và chuẩn hóa quốc gia.
  - `test_places.py` (Phase 2): Kiểm thử mở rộng thành phố cấp 1–2 & tên bản địa cho 10 quốc gia.
  - `test_taxonomy.py` (Phase 3): Kiểm thử lookaround CJK (`熟悉Python开发`, `React経験者`), phân biệt `Java/JavaScript`, `C/C++/C#`, từ điển 6 ngôn ngữ.
  - `test_conservation.py` (Phase 3): Kiểm thử `Input == Kept + Quarantine + Dup` và Data Contract 2 luồng.

## 3. File được phép vs. Cấm sửa
- **Được phép:** Thêm test mới và fixture mới để tăng độ phủ.
- **Cấm tuyệt đối:** Không xóa hoặc làm yếu các assertion của unit test có sẵn chỉ để ép `pytest` pass.

## 4. Lệnh chạy & kiểm tra
```powershell
.\.venv\Scripts\pytest
.\.venv\Scripts\pytest -v
```
