# `data/` — Lưu Trữ Dữ Liệu Cục Bộ 5 Tầng & Data Contract

## 1. Vai trò thư mục
Lưu trữ toàn bộ dữ liệu dự án 100% cục bộ (không dùng MinIO/MongoDB), phân tách rõ 5 tầng xử lý và tách biệt hoàn toàn 2 Luồng dữ liệu để tránh trộn thước đo (Apples-to-Oranges). Toàn bộ dữ liệu thô/trung gian bị chặn bởi `.gitignore`, chỉ giữ lại `README.md` và `.gitkeep`.

## 2. Input → Output / Schema

### 2.1. Dòng chảy 5 tầng
- `01_raw/` **(Bất biến)**:
  - `01_raw/crawl/{run_id}/{source}-{country}.jsonl` + `run_meta.json` (Luồng 2 — tin tự crawl).
  - `01_raw/external/{source}/...` (Luồng 1 — CSV/TSV/JSON tải từ GitHub Innovation Graph, Indeed Hiring Lab, Stack Overflow, JetBrains, Eurostat, Layoffs.fyi, BLS, World Bank).
  - `01_raw/external/vn_history/` (Bảng tổng hợp số liệu lịch sử VN 2021–2026 có trích nguồn công khai rõ ràng; bắt buộc có cột `year`, `metric`, `value`, `unit`, `source_name`, `source_url`, `accessed_at`).
- `02_staging/`: `jobs_staged.parquet` (Luồng 2) và `track1_*.parquet` (Luồng 1) đã chuẩn hóa schema.
- `03_quarantine/`: Dòng bị loại ở từng bước kèm cột `drop_reason` (`step02_technical.parquet`, `step03_url_dups.parquet`, `step04_non_it.parquet`) để đảm bảo phương trình bảo toàn `Input = Kept + Quarantine + Dup`.
- `04_processed/`: `jobs_processed.parquet` sạch, đã trích xuất đầy đủ đặc trưng đa ngôn ngữ.
- `05_marts/`: 9 file CSV nhẹ phục vụ trực tiếp tầng trực quan hóa (`mart_t1_*.csv`, `mart_t2_*.csv`).

### 2.2. Unified Schema Contract (Luồng 2 — `02_staging/jobs_staged.parquet`)
| Nhóm cột | Tên cột & Kiểu dữ liệu | Quy tắc bắt buộc |
|---|---|---|
| Định danh & Truy vết | `record_id: str`, `source_id: str`, `source_layer: str`, `run_id: str`, `scraped_at: str` | 100% không null. `record_id = {source_id}__{country}__{run_id}__{sha256_8}` |
| Trường cốt lõi | `job_url: str`, `title: str`, `company: str \| None`, `country: str`, `date_posted: str \| None`, `posted_at_raw: str \| None`, `expires: str \| None` | `job_url`, `title`, `country` không null; `country` là mã ISO-2 hoặc `"UNKNOWN"` |
| Nội dung & Bối cảnh | `location_raw: str \| None`, `city_norm: str \| None`, `work_model_raw: str \| None`, `employment_type: str \| None`, `description: str \| None`, `description_len: int`, `description_truncated: bool`, `skills_raw: list[str]`, `role_type_raw: str \| None`, `experience_level_raw: str \| None` | `city_norm` được chuẩn hóa ngay tại Bước 02 trước khi chạy khử trùng Bước 03 |
| Cờ kiểm soát chất lượng | `is_remote_only_source: bool`, `has_full_description: bool`, `sector_tag: str` | `has_full_description` đánh giá ở **cấp từng bản ghi** (`not description_truncated` và `description_len >= ngưỡng`) kết hợp metadata nguồn |
| Đặc trưng sinh ra (Bước 03–05) | `is_url_dup: bool`, `is_fp_dup: bool`, `fp_key: str`, `it_status: str`, `role_family: str`, `seniority: str`, `work_mode: str`, `technologies: list[str]` | `fp_key` dùng `hashlib.sha256`; `technologies` không trùng lặp trong cùng 1 dòng |

### 2.3. Quy tắc 2 Luồng Độc Lập
- Tuyệt đối không cộng gộp mẫu số giữa Luồng 1 (Cung / Khảo sát / Vĩ mô) và Luồng 2 (Cầu / Tin tuyển dụng).
- Mọi mart tỷ lệ Remote/Hybrid/Onsite bắt buộc loại `is_remote_only_source == True`.
- Mọi mart đồng xuất hiện kỹ năng (co-occurrence) bắt buộc lọc `has_full_description == True`.

## 3. File được phép vs. Cấm sửa
- **Cấm tuyệt đối sửa/xóa:** Mọi file dữ liệu trong `data/01_raw/` (chỉ được phép thêm đợt chạy mới `{run_id}` hoặc bộ external mới).
- **Được phép ghi đè tự động (Idempotent):** Các tầng `02_staging/`, `03_quarantine/`, `04_processed/`, `05_marts/` được pipeline tái tạo sạch mỗi lần chạy.

## 4. Lệnh chạy & kiểm tra
```powershell
# Kiểm tra toàn bộ đường ống kiểm toán dữ liệu (từ Phase 3)
.\.venv\Scripts\python pipeline/06_audit_and_validate.py
```
