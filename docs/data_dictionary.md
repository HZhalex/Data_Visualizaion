# Từ Điển Dữ Liệu (Data Dictionary)

Tham chiếu nhanh schema thực tế của **Luồng 1**, **Luồng 2 (Unified Schema Contract)** và **9 bảng CSV Marts** (số dòng khớp [outputs/dataset_manifest.json](../outputs/dataset_manifest.json), `mode: live`).

---

## 1. Luồng 1 — Bảng Staging (`data/02_staging/track1_*.parquet`)

| File Staging | Số dòng | Nguồn gốc | Phạm vi & Ghi chú |
|---|---:|---|---|
| `track1_stackoverflow.parquet` | **391.422** | Stack Overflow Developer Survey (ODbL 1.0) | Đủ 6 năm **2021–2026**, đã chuẩn hóa đổi tên cột năm 2025–2026 qua `configs/so_schema_map.yaml`; loại toàn bộ cột `comp/salary/currency/ai*/llm*` |
| `track1_github_languages.parquet` | **37.382** | GitHub Innovation Graph (`languages.csv`) | 2021–2026 Q2, lọc 10 nước benchmark |
| `track1_indeed_software.parquet` | **17.312** | Indeed Hiring Lab (CC BY 4.0) | Chuỗi chỉ số Software Development cho `US, GB, DE, AU` |
| `track1_layoffs.parquet` | **3.684** | Layoffs.fyi mirror CSV | Các đợt cắt giảm toàn cầu từ 2021 đến 03/2026 |
| `track1_github_developers.parquet` | **220** | GitHub Innovation Graph (`developers.csv`) | 10 nước benchmark, theo quý đến 2026 Q2 |
| `track1_vn_history.parquet` | **4** | *TopDev Vietnam IT Market Report* (2021–2024/2025) | Bắt buộc đủ 7 cột truy vết: `year`, `metric`, `value`, `unit`, `source_name`, `source_url`, `accessed_at` |

> Dữ liệu gốc `eurostat_ict/` (3 file SDMX-CSV, 2,75 MB) và `world_bank_ict/` (2 file JSON, 0,03 MB) đã lưu bất biến tại `data/01_raw/external/` để làm đối chứng vĩ mô bổ trợ.

---

## 2. Luồng 2 — Unified Schema Contract (`jobs_staged.parquet` → `jobs_processed.parquet`)

| Nhóm | Cột | Kiểu / Miền giá trị | Quy tắc |
|---|---|---|---|
| **Định danh & Truy vết** | `record_id`, `source_id`, `source_layer`, `run_id`, `scraped_at` | `str` (UTC ISO-8601) | 100% không null; `record_id = {source_id}__{country}__{run_id}__{sha256_8}` |
| **Cốt lõi** | `job_url`, `title`, `company`, `country`, `date_posted`, `posted_at_raw`, `expires` | `str` (`country`: ISO-2 hoặc `"UNKNOWN"`) | `job_url`, `title`, `country` không null; chuẩn hóa Unicode NFC |
| **Nội dung & Bối cảnh** | `location_raw`, `city_norm`, `work_model_raw`, `employment_type`, `description`, `description_len`, `description_truncated`, `skills_raw`, `role_type_raw`, `experience_level_raw` | văn bản gốc đã gỡ HTML, `int`, `bool`, `list[str]` | Không dịch máy JD; `city_norm` chuẩn hóa ở Bước 02 trước khi khử trùng Bước 03 |
| **Cờ kiểm soát** | `is_remote_only_source`, `has_full_description`, `sector_tag` | `bool`, `bool`, `str` | `is_remote_only_source=True` với `jobicy`, `himalayas`, `remoteok`, `remotive` |
| **Đặc trưng (Bước 03–05)** | `is_url_dup`, `is_fp_dup`, `fp_key`, `it_status`, `role_family`, `seniority`, `work_mode`, `technologies` | `bool`, `str` (`sha256`), `list[str]` | `it_status`: `it_confirmed \| non_it \| ambiguous`; 14 nhóm chức danh + `software_other`; `technologies` không trùng trong 1 dòng |

---

## 3. Từ Điển 9 Bảng Mart CSV (`data/05_marts/`)

Toàn bộ file xuất mã hóa UTF-8-SIG, dùng nhãn Tiếng Việt từ `configs/labels_vi.yaml`, luôn có `sample_size_n` và `source_list`, và **tuyệt đối không có cột `salary` hay `ai_adoption`**.

| File CSV | Số dòng (live) | Cột chính xác | Mẫu số & Điều kiện lọc bắt buộc |
|---|---:|---|---|
| `mart_t1_dev_growth_2021_2026.csv` | **60** | `country, country_vi, region_vi, year, quarter, developers, base100_index, sample_size_n, source_list` | Base-100 lấy quý mới nhất mỗi năm, mốc 2021 = 100 |
| `mart_t1_layoffs_2021_2026.csv` | **21** | `year, quarter, period_label, total_laid_off, event_count, sample_size_n, source_list` | Tổng hợp sự kiện cắt giảm toàn cầu theo quý (2021-Q1 → 2026-Q1) |
| `mart_t1_tech_trends_2021_2026.csv` | **360** | `metric_source, country_group, country_group_vi, year, technology, mention_count, sample_size_n, adoption_pct, rank, source_list` | Stack Overflow chia đúng **tổng người trả lời hợp lệ** (loại `NA`/`nan`), không chia cho tổng lượt tích chọn |
| `mart_t1_workmode_2021_2026.csv` | **30** | `country_group, country_group_vi, year, work_mode, work_mode_vi, respondent_count, share_pct, sample_size_n, source_list` | Chỉ tính phản hồi `remote/hybrid/onsite` hợp lệ (2022–2026) |
| `mart_t2_roles_by_country.csv` | **144** | `country, country_vi, role_family, role_family_vi, job_count, share_pct, sample_size_n, low_n_flag, source_list` | `it_confirmed`, `is_fp_dup=False`, 10 nước benchmark, loại `public_sector` |
| `mart_t2_seniority_by_country.csv` | **69** | `country, country_vi, seniority, seniority_vi, job_count, share_pct, sample_size_n, low_n_flag, source_list` | `it_confirmed`, `is_fp_dup=False`, 7 bậc chuẩn gồm `unspecified` |
| `mart_t2_tech_cooccurrence.csv` | **600** | `market_group, market_group_vi, tech_a, tech_b, co_count, co_pct, sample_size_n, source_list` | **Chỉ tính `has_full_description=True`** (`VN`: `n=432`, `INTL`: `n=7.403`) |
| `mart_t2_workmode_by_country.csv` | **40** | `country, country_vi, work_mode, work_mode_vi, job_count, share_pct, known_share_pct, sample_size_n, known_sample_n, low_n_flag, source_list` | **Bắt buộc loại `is_remote_only_source=True`**; `known_share_pct` chia trên tin có nêu rõ hình thức |
| `mart_t2_vn_cities_and_history.csv` | **14** | `record_type, city_norm, city_vi, year, metric, value, share_pct, unit, sample_size_n, source_list` | Phân tách rõ `record_type = vn_city_2026` vs. `vn_history_yearly` |
