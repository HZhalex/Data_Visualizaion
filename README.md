# Phân Tích Xu Hướng Phát Triển Nhân Lực Ngành CNTT Việt Nam & Toàn Cầu (2021–2026)

Dự án môn học **Trực quan hóa dữ liệu (Data Visualization)** xây dựng đường ống thu thập, làm sạch, kiểm toán và trực quan hóa dữ liệu nhân lực CNTT Việt Nam đối chiếu với 9 thị trường công nghệ đại diện trên toàn cầu trong giai đoạn **2021–2026**.

## 1. Phạm vi Nghiên cứu

- **10 Quốc gia đại diện (ISO-2):**
  - Đông Nam Á (trọng tâm): `VN` (Việt Nam), `SG` (Singapore)
  - Đông Á: `CN` (Trung Quốc), `JP` (Nhật Bản), `KR` (Hàn Quốc)
  - Nam Á: `IN` (Ấn Độ)
  - Châu Đại Dương: `AU` (Úc)
  - Bắc Mỹ & Châu Âu: `US` (Mỹ), `DE` (Đức), `GB` (Anh)
- **4 Trục phân tích cốt lõi:**
  1. Biến động quy mô nhân lực & chu kỳ thị trường (2021–2026).
  2. Cơ cấu & dịch chuyển **14 nhóm chức danh CNTT** (`role_family`).
  3. Cơ cấu cấp bậc & kinh nghiệm (`seniority`).
  4. Hệ sinh thái công nghệ (`technologies`), hình thức làm việc (`remote / hybrid / onsite`) và phân bố địa lý.
- **Loại bỏ khỏi phạm vi:** Lương (`salary`) và Mức độ áp dụng AI (`ai_adoption`).

## 2. Kiến trúc 2 Luồng Dữ Liệu Độc Lập

- **Luồng 1 (`track1_longitudinal`, 2021–2026):** Dữ liệu chuỗi thời gian và khảo sát đa năm (GitHub Innovation Graph, Indeed Hiring Lab, Stack Overflow Developer Survey, JetBrains Developer Ecosystem, Eurostat ICT, Layoffs.fyi, BLS Open Data, World Bank, và bảng tổng hợp lịch sử Việt Nam có trích nguồn công khai).
- **Luồng 2 (`track2_job_postings`, 2026):** Tin tuyển dụng thực tế đa quốc gia (ưu tiên nguồn không cần API key: Public ATS JSON Greenhouse/Lever/Ashby/SmartRecruiters/Workable/Recruitee, Bundesagentur für Arbeit DE, MyCareersFuture SG, Glints VN/SG, The Muse US, Arbeitnow DE/GB, JapanDev/TokyoDev JP, Jumpit/Wanted KR, V2EX/Eleduck CN, 4 sàn VN VietnamWorks/ITviec/TopDev/TopCV, và các nguồn keyed tùy chọn như Adzuna/Reed/Jooble/USAJOBS).
- **Lưu trữ cục bộ 100%:** `JSONL` (Raw bất biến) → `Parquet` (Staging/Quarantine/Processed) → `CSV` (Marts). Không sử dụng MinIO hay MongoDB.

## 3. Cấu trúc Thư mục

| Thư mục / File | Vai trò |
|---|---|
| `AGENT.md` | Quy chuẩn vận hành, luật khóa cứng và hợp đồng bàn giao |
| `docs/` | Tài liệu kiến trúc, từ điển dữ liệu, phương pháp luận & hướng dẫn lưu trữ/upload dữ liệu |
| `configs/` | Toàn bộ file cấu hình YAML (quốc gia, nguồn, taxonomy 6 ngôn ngữ, nhãn Tiếng Việt, canary) & style biểu đồ |
| `data/` | Dữ liệu cục bộ 5 tầng (`01_raw` bất biến → `05_marts`), xem chi tiết trong `data/README.md` |
| `pipeline/` | 8 script điều phối tuần tự `01_ingest_and_stage.py` → `08_render_charts.py` |
| `src/` | Mã nguồn tái sử dụng chia 4 gói: `crawlers/`, `processing/`, `validation/`, `viz/` |
| `tests/` | Bộ kiểm thử tự động `pytest` và `fixtures/` cho `--dry-run` |
| `outputs/` | Báo cáo kiểm toán (`audit_logs/`), biểu đồ PNG/SVG (`figures/`), và `dataset_manifest.json` |

## 4. Cài đặt & Chạy trên Windows PowerShell

```powershell
# 1. Tạo môi trường ảo cục bộ trong thư mục dự án
python -m venv .venv

# 2. Cài đặt thư viện & công cụ kiểm thử (editable mode)
.\.venv\Scripts\python -m pip install --upgrade pip
.\.venv\Scripts\python -m pip install -e ".[dev]"

# 3. Kiểm tra chất lượng mã nguồn và unit test
.\.venv\Scripts\ruff check .
.\.venv\Scripts\ruff format --check .
.\.venv\Scripts\pytest
```

Xem thêm hướng dẫn cấu hình API key tùy chọn tại `.env.example` và quy tắc từng thư mục trong file `README.md` tương ứng.
