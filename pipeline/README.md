# `pipeline/` — Tầng Điều Phối Xử Lý 8 Bước

## 1. Vai trò thư mục
Chứa 8 script điều phối đánh số tuần tự từ `01` đến `08`. Mỗi script chỉ làm nhiệm vụ: đọc cấu hình từ `configs/`, gọi các hàm xử lý từ `src/`, ghi output idempotent, và xuất báo cáo kiểm chứng vào `outputs/audit_logs/`. Các script trong `pipeline/` tuyệt đối không import lẫn nhau.

## 2. Input → Output / Schema

| Bước | Script | Input chính | Output chính | Cổng kiểm soát (Gate) |
|---|---|---|---|---|
| 01 | `01_ingest_and_stage.py` | `data/01_raw/crawl/*/*.jsonl`, `data/01_raw/external/*` | `data/02_staging/jobs_staged.parquet`, `track1_*.parquet`, `01_staging_summary.md` | Unified Schema 100%, Provenance 100% |
| 02 | `02_clean_technical.py` | `data/02_staging/jobs_staged.parquet` | `data/02_staging/jobs_cleaned.parquet`, `03_quarantine/step02_technical.parquet` | Bảo toàn `= 0`, gỡ HTML, NFC, `date_posted`, `city_norm` |
| 03 | `03_dedupe_and_fingerprint.py` | `data/02_staging/jobs_cleaned.parquet` | `data/02_staging/jobs_deduped.parquet`, `03_quarantine/step03_url_dups.parquet`, `03_dedupe_report.md` | Bảo toàn `= 0`, `sha256` fingerprint, ma trận trùng chéo |
| 04 | `04_filter_it_domain.py` | `data/02_staging/jobs_deduped.parquet` | `data/02_staging/jobs_it.parquet`, `03_quarantine/step04_non_it.parquet`, `04_ambiguous_sample.csv`, `04_qc_sample_200.csv` | Bảo toàn `= 0`, mục tiêu Precision/Recall ≥ 92% |
| 05 | `05_extract_features.py` | `data/02_staging/jobs_it.parquet` | `data/04_processed/jobs_processed.parquet` | Regex lookaround CJK, 14 role families, 6 ngôn ngữ |
| 06 | `06_audit_and_validate.py` | `02_staging`, `03_quarantine`, `04_processed` | `outputs/audit_logs/pipeline_audit_report.md` | 5 phép kiểm tra + 25–30 Canary + `LOW_N` (`n < 200`) + Control-Source |
| 07 | `07_build_marts.py` | `data/02_staging/track1_*.parquet`, `data/04_processed/jobs_processed.parquet` | 9 file `data/05_marts/mart_*.csv` | Tách 2 luồng, loại `REMOTE_ONLY` & snippet sai phạm vi, nhãn `*_vi` |
| 08 | `08_render_charts.py` | `data/05_marts/mart_*.csv` | 8 biểu đồ PNG 300 DPI + SVG tại `outputs/figures/` | Action Title, Subtitle, Footer đủ nguồn & `n`, màu VN `#D62828` |

## 3. File được phép vs. Cấm sửa
- **Được phép sửa:** Các script `01..08_*.py` theo đúng Phase triển khai (Phase 3 cho 01–06, Phase 4 cho 07–08).
- **Cấm:** Không viết logic xử lý nặng trực tiếp trong `pipeline/` (đưa về `src/`); không cho script bước sau import script bước trước; không chạy logic ở import time.

## 4. Lệnh chạy & kiểm tra
```powershell
# Chạy từng bước riêng lẻ (từ Phase 3-4)
.\.venv\Scripts\python pipeline/01_ingest_and_stage.py

# Hoặc chạy toàn bộ qua CLI thống nhất (từ Phase 5)
.\.venv\Scripts\python main.py --step all
.\.venv\Scripts\python main.py --dry-run
```
