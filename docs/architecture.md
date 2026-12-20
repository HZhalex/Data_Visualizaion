# Kiến Trúc Hệ Thống & Đường Ống Xử Lý 8 Bước

## 1. Nguyên Tắc Thiết Kế Cốt Lõi

1. **Tách bạch 2 Luồng dữ liệu (Chống lỗi trộn mẫu số Apples-to-Oranges):**
   - **Luồng 1 (`track1_longitudinal`, 2021–2026):** Cung, cộng đồng & vĩ mô (Stack Overflow Survey, GitHub Innovation Graph, Indeed Hiring Lab, Layoffs.fyi, Eurostat ICT, World Bank ICT, lịch sử CNTT Việt Nam trích dẫn công khai).
   - **Luồng 2 (`track2_job_postings`, 2026):** Cầu thị trường từ tin tuyển dụng thực tế trên 10 quốc gia đại diện (`VN, SG, CN, JP, KR, IN, AU, US, DE, GB`).
   - **Cầu nối hợp lệ duy nhất:** Dùng chung bộ từ điển chuẩn hóa `configs/taxonomy_*.yaml` và nhãn hiển thị `configs/labels_vi.yaml` để **đối chiếu chéo** — tuyệt đối không cộng gộp mẫu số giữa 2 luồng.
2. **Loại bỏ hoàn toàn khỏi phạm vi:** Không phân tích Lương (`salary`) và Mức độ áp dụng AI (`ai_adoption`).
3. **Lưu trữ 100% cục bộ 5 tầng:** `JSONL` (Raw bất biến) → `Parquet` (Staging / Quarantine / Processed) → `CSV` (Marts). Không dùng MinIO hay MongoDB.
4. **3 Tầng Ngôn Ngữ & Regex CJK:**
   - `01_raw` / `02_staging`: Giữ nguyên ngôn ngữ gốc (`EN / VI / ZH / JA / KO / DE`), **cấm dịch máy JD**.
   - `04_processed`: Dùng từ điển đa ngôn ngữ 6 thứ tiếng trong `configs/taxonomy_*.yaml`; với tên công nghệ Latinh dùng **ASCII lookaround** `(?<![A-Za-z0-9_+#])...(?![A-Za-z0-9_+#])(?!(?:\.[A-Za-z0-9_]))` thay cho `\b` để bắt đúng chuỗi CJK viết liền (`熟悉Python开发`, `React経験者`) và không bỏ sót token cuối câu (`AWS.`).
   - `05_marts` / `outputs/figures/`: Ánh xạ 100% nhãn hiển thị Tiếng Việt qua `configs/labels_vi.yaml`.

---

## 2. Sơ Đồ Luồng Dữ Liệu End-to-End

```mermaid
flowchart TD
    T1Raw["Luồng 1 Raw: data/01_raw/external/ (7 nguồn mở, 2020-2026)"] --> S1["Bước 01: 01_ingest_and_stage.py"]
    T2Raw["Luồng 2 Raw: data/01_raw/crawl/{run_id}/ (16 nguồn JSONL)"] --> S1
    S1 --> Stg["data/02_staging/ (track1_*.parquet + jobs_staged.parquet)"]
    Stg --> S2["Bước 02: 02_clean_technical.py"]
    S2 --> Q2["data/03_quarantine/step02_technical.parquet"]
    S2 --> S3["Bước 03: 03_dedupe_and_fingerprint.py"]
    S3 --> Q3["data/03_quarantine/step03_url_dups.parquet"]
    S3 --> S4["Bước 04: 04_filter_it_domain.py"]
    S4 --> Q4["data/03_quarantine/step04_non_it.parquet"]
    S4 --> S5["Bước 05: 05_extract_features.py"]
    S5 --> Proc["data/04_processed/jobs_processed.parquet"]
    Proc --> S6["Bước 06: 06_audit_and_validate.py"]
    S6 --> Aud["outputs/audit_logs/pipeline_audit_report.md"]
    Proc --> S7["Bước 07: 07_build_marts.py"]
    Stg --> S7
    S7 --> Marts["data/05_marts/ (9 file CSV Tiếng Việt)"]
    Marts --> S8["Bước 08: 08_render_charts.py"]
    S8 --> Figs["outputs/figures/ (8 PNG 300 DPI + 8 SVG)"]
    Marts --> Man["outputs/dataset_manifest.json (SHA-256)"]
    Figs --> Man
```

---

## 3. Ánh Xạ Đường Ống (`pipeline/01..08_*.py`)

Mọi script trong `pipeline/` chỉ điều phối (gọi hàm từ `src/processing/`, `src/validation/`, `src/viz/`), **không import lẫn nhau**, và chạy thống nhất qua `main.py`.

| Bước | Script | Đầu vào | Đầu ra chính | Cổng kiểm soát (Gate) |
|---:|---|---|---|---|
| 01 | `01_ingest_and_stage.py` | `data/01_raw/crawl/*/*.jsonl`, `data/01_raw/external/*` | `02_staging/jobs_staged.parquet`, `track1_*.parquet`, `01_staging_summary.md` | Unified Schema Contract, 100% provenance |
| 02 | `02_clean_technical.py` | `02_staging/jobs_staged.parquet` | Bản sạch tạm, `03_quarantine/step02_technical.parquet` | Gỡ HTML, NFC, `city_norm`, `date_posted`, bảo toàn `diff = 0` |
| 03 | `03_dedupe_and_fingerprint.py` | Đầu ra Bước 02 | Cờ `is_fp_dup`, `03_quarantine/step03_url_dups.parquet`, `03_dedupe_report.md` | Exact URL dedup + SHA-256 cross-platform fingerprint |
| 04 | `04_filter_it_domain.py` | Đầu ra Bước 03 | Nhãn `it_status`, `03_quarantine/step04_non_it.parquet`, `04_qc_sample_200.csv`, `04_ambiguous_sample.csv` | 3 trạng thái `it_confirmed / non_it / ambiguous` |
| 05 | `05_extract_features.py` | Đầu ra Bước 04 | `04_processed/jobs_processed.parquet` | Regex CJK lookaround + taxonomy 6 ngôn ngữ |
| 06 | `06_audit_and_validate.py` | Staging + Quarantine + Processed | `outputs/audit_logs/pipeline_audit_report.md` | 5 phép kiểm toán + cảnh báo `LOW_N (n < 200)` + Control-Source |
| 07 | `07_build_marts.py` | `track1_*.parquet` + `jobs_processed.parquet` | 9 CSV trong `data/05_marts/` | Loại `REMOTE_ONLY` khỏi work-mode, lọc `has_full_description` cho co-occurrence, cấm cột `salary`/`ai_adoption` |
| 08 | `08_render_charts.py` | `data/05_marts/*.csv` | 8 PNG (300 DPI) + 8 SVG tại `outputs/figures/` | Style chuẩn `configs/viz_style.py`, không Pie/3D/Dual-axis |

---

## 4. Phân Tầng Module Trong `src/`

- **`src/crawlers/`**: Thu thập dữ liệu Luồng 2 (keyless ưu tiên: ATS JSON, API quốc gia, 4 sàn VN + `fetch_details.py` có resume cache) và bộ tải/chuẩn hóa Luồng 1 (`historical.py`).
- **`src/processing/`**: `config_loader.py`, `clean.py`, `dedupe.py`, `it_filter.py`, `taxonomy.py`, `marts.py`.
- **`src/validation/`**: `conservation.py` (bảo toàn + contract), `canary.py` (28 mẫu đa ngôn ngữ cố định), `audit.py` (báo cáo kiểm toán tổng hợp), `manifest.py` (sinh `outputs/dataset_manifest.json` kèm SHA-256).
- **`src/viz/`**: `plot_market.py` (01–02), `plot_roles.py` (04), `plot_seniority.py` (05), `plot_tech_workmode.py` (03, 06–08).
- **Cấu hình ngoài mã nguồn (`configs/`):** Toàn bộ quốc gia, nguồn, schema drift Stack Overflow, luật lọc CNTT, taxonomy 6 ngôn ngữ, nhãn Tiếng Việt, 28 Canary ID và bảng màu nằm trong `configs/`.
