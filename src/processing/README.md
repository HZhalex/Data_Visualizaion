# `src/processing/` — Tầng Làm Sạch, Khử Trùng, Trích Xuất Đặc Trưng & Tổng Hợp Mart

## 1. Vai trò thư mục
Chứa toàn bộ logic biến đổi dữ liệu thuần túy (pure/testable functions) cho các Bước 01–05 và Bước 07 của pipeline: làm sạch kỹ thuật, chuẩn hóa địa lý `city_norm`, khử trùng 2 tầng, lọc miền CNTT, trích xuất đa ngôn ngữ (`EN / VI / ZH / JA / KO / DE`) bằng regex lookaround chống lỗi CJK, và tổng hợp CSV marts.

## 2. Input → Output / Schema
- **Input:** DataFrame / file Parquet từ `data/02_staging/` hoặc `data/04_processed/` + bộ từ điển trong `configs/*.yaml`.
- **Các module dự kiến (Phase 3–4):**
  - `clean.py`: Gỡ HTML, Unicode NFC, quy đổi ngày đăng tương đối 6 ngôn ngữ, chuẩn hóa `city_norm` & `country`, đánh cờ `has_full_description` cấp bản ghi.
  - `dedupe.py`: Tầng 1 URL canonical dedup + Tầng 2 Cross-Platform Fingerprint dùng `hashlib.sha256` (tất định).
  - `it_filter.py`: Phân loại `it_confirmed | non_it | ambiguous` theo `configs/it_filter_rules.yaml`.
  - `taxonomy.py`: Trích xuất `technologies` (ASCII lookaround), `role_family` (14 nhóm + `software_other`), `seniority`, `work_mode` cho 6 ngôn ngữ.
  - `marts.py`: Tổng hợp 9 file `data/05_marts/mart_*.csv` kèm cột `sample_size_n`, `source_list`, nhãn `*_vi`, đảm bảo tách 2 luồng và lọc sạch `REMOTE_ONLY` / snippet sai phạm vi.

## 3. File được phép vs. Cấm sửa
- **Được phép sửa:** Toàn bộ module trong `src/processing/` (phải đạt 100% docstring Google, type annotations, `ruff` pass).
- **Cấm:** Không hardcode từ khóa, tên thành phố hay đường dẫn bên trong `.py`; không ghi trực tiếp vào `data/01_raw/`.

## 4. Lệnh chạy & kiểm tra
```powershell
.\.venv\Scripts\ruff check src/processing/
.\.venv\Scripts\pytest tests/test_taxonomy.py tests/test_conservation.py
```
