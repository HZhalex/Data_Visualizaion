# `src/crawlers/` — Tầng Thu Thập Dữ Liệu Đa Thị Trường & Nạp Dữ Liệu Lịch Sử

## 1. Vai trò thư mục
Chứa các bộ thu thập tin tuyển dụng thực tế (Luồng 2) cho 10 quốc gia đại diện — ưu tiên nguồn không cần API key (Public ATS JSON & API công khai quốc gia) trước nguồn có key — cùng module nạp dữ liệu vĩ mô/khảo sát đa năm (Luồng 1) từ `data/01_raw/external/`.

## 2. Input → Output / Schema
- **Input:**
  - Cấu hình nguồn từ `configs/sources_registry.yaml`, quốc gia/thành phố từ `configs/countries_benchmark.yaml`, bảng ánh xạ SO từ `configs/so_schema_map.yaml`.
  - Danh sách 11.449 company boards từ `src/crawlers/boards.txt` (và mở rộng thêm SmartRecruiters/Workable/Recruitee ở Phase 2).
  - API key tùy chọn (nếu dùng Adzuna/Reed/Jooble/USAJOBS) từ `data/.env.local`.
- **Output:**
  - Luồng 2: `data/01_raw/crawl/{run_id}/{source}-{country}.jsonl` kèm `run_meta.json` (mọi record bắt buộc gắn `run_id` và `scraped_at` ISO-8601 UTC).
  - Luồng 1: Đọc từ `data/01_raw/external/*` và chuẩn hóa schema đầu vào cho Bước 01.
  - Sự cố nguồn (403/429/CAPTCHA/đổi DOM): Ghi rõ vào `outputs/audit_logs/source_issues.md`.

## 3. File được phép vs. Cấm sửa
- **Được phép sửa/mở rộng (Phase 2):** `base.py`, `crawl.py`, `places.py`, `sources.py`, `bulk.py`, `companies.py`, `itviec.py`, `topcv.py`, `topdev.py`, `vietnamworks.py`, `linkedin.py`, và bổ sung `fetch_details.py`, các crawler quốc gia (`de_arbeitsagentur.py`, `sg_mcf.py`, `glints.py`, `us_themuse.py`, `us_usajobs.py`, `gb_reed.py`, `jp_boards.py`, `kr_boards.py`, `cn_boards.py`, `ats_extra.py`) và `historical.py`.
- **Cấm sửa tay:** `country_names.py` (CLDR auto-generated).
- **Cấm:** Không tự ý vượt CAPTCHA, không ghi đè file cũ trong `data/01_raw/`, không thêm lại MinIO/MongoDB.

## 4. Lệnh chạy & kiểm tra
```powershell
.\.venv\Scripts\python src/crawl.py --list-sources
.\.venv\Scripts\pytest tests/test_crawler.py tests/test_sources_keyless.py tests/test_bulk.py
```
