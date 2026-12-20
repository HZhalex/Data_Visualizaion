# AGENT.md — Luật Tối Cao & Kiến Trúc Dự Án `Data_Visualizaion`

Tài liệu này là hợp đồng vận hành bắt buộc cho mọi AI Agent và thành viên phát triển trên repo
**Phân tích xu hướng phát triển nhân lực ngành CNTT Việt Nam & Toàn cầu (2021–2026)**.

---

## 1. Luật Khóa Cứng (Hard Guardrails)

### 1.1. Quy trình thực thi
1. **Đọc trước — Thiết kế — Làm từng Phase — Dừng chờ duyệt:**
   - Đọc đầy đủ cấu trúc và file liên quan trước khi sửa bất kỳ mã nguồn nào.
   - Không làm gộp nhiều Phase trong cùng một lượt. Kết thúc mỗi Phase phải chạy đủ kiểm chứng,
     nộp Báo cáo Bàn giao 5 mục và dừng chờ xác nhận trước khi sang Phase tiếp theo.
2. **Cấm đoán mò & Cấm trộn dữ liệu giả:**
   - Nếu API/website trả `403`, `429`, đổi cấu trúc HTML, cần đăng nhập hoặc CAPTCHA: ghi rõ vào
     `outputs/audit_logs/source_issues.md`, đánh dấu `status: blocked` trong `configs/sources_registry.yaml`
     và báo cáo trung thực.
   - Tuyệt đối không bịa endpoint, không sinh dữ liệu giả đưa vào `data/01_raw/`.
   - Dữ liệu synthetic chỉ được đặt trong `tests/fixtures/` cho unit test và chế độ `--dry-run`.
3. **Luật Bất Biến & Không Phá Hoại:**
   - **Cấm tuyệt đối** sửa tay, ghi đè hoặc xóa bất kỳ file dữ liệu nào trong `data/01_raw/`.
   - **Cấm** xóa hoặc làm yếu unit test có sẵn để ép `pytest` pass.
   - **Cấm** lách linter bằng `# noqa` hoặc `# type: ignore` trừ trường hợp bất khả kháng có chú thích lý do kỹ thuật ngay trên dòng đó.
   - **Cấm hardcode** đường dẫn, từ khóa công nghệ, ánh xạ vai trò, tên thành phố, mã nước, màu biểu đồ hay ngưỡng lọc trong `.py` — toàn bộ đặt trong `configs/*.yaml` hoặc `configs/viz_style.py`.
   - **Cấm** dùng dữ liệu Lương (`salary`) hoặc Mức độ áp dụng AI (`ai_adoption`) trong phân tích và biểu đồ.
   - **Cấm** MinIO / MongoDB — lưu trữ 100% dạng file cục bộ (`JSONL` → `Parquet` → `CSV`).

### 1.2. Hợp đồng Báo cáo Bàn giao cuối mỗi Phase (Đủ 5 mục)
1. Danh sách chính xác các file đã tạo / sửa / xóa kèm mô tả 1 dòng.
2. Kết quả thực chạy của `.venv/Scripts/ruff check .`, `.venv/Scripts/ruff format --check .`, `.venv/Scripts/pytest` (và script audit nếu có).
3. Xác nhận tuân thủ Data Contract & Phương trình bảo toàn (số liệu trước → sau).
4. Các điểm rủi ro, giả định kỹ thuật hoặc nguồn bị chặn (nếu có).
5. Câu hỏi xác nhận để duyệt trước khi sang Phase tiếp theo.

---

## 2. Tiêu Chuẩn Mã Nguồn (`pyproject.toml` + `ruff`)

- **100% Python — không dùng Jupyter Notebook (`.ipynb`).**
- **Môi trường cục bộ:** Luôn chạy qua `.venv` trong thư mục dự án, không dùng Python global.
- **Docstring:** Mọi module, class, function trong code mới (`src/processing/`, `src/validation/`, `src/viz/`, `pipeline/`, `configs/viz_style.py`, `main.py`) phải có Google-style docstring (`Summary`, `Args:`, `Returns:` / `Yields:`, `Raises:`).
- **Type Annotation 100%:** Khai báo đầy đủ tham số và kiểu trả về (kể cả `-> None`); dùng kiểu tường minh (`list[dict[str, Any]]`, `dict[str, int]`).
- **Ngưỡng độ phức tạp thực tế (đã thống nhất):**
  - `max-complexity <= 10`, `max-branches <= 10`, `max-statements <= 45`, `max-args <= 7`.
  - Code crawler kế thừa (`src/crawl.py`, `src/crawlers/*.py`) được miễn tạm ở Phase 1 qua `per-file-ignores` và siết dần trong Phase 2.
- **Tách tầng logic & tầng điều phối:**
  - Mọi hàm tái sử dụng nằm trong `src/`.
  - Các script trong `pipeline/01..08_*.py` chỉ điều phối, **không import lẫn nhau**.
  - Không chạy logic ở import time; dùng `if __name__ == "__main__": main()`.
- **Đường dẫn:** 100% dùng `pathlib.Path`, cấm `os.path` và `glob`.
- **Idempotent:** Dùng băm tất định (`hashlib.sha256`), không dùng `hash()` mặc định của Python.

---

## 3. Kiến Trúc Dữ Liệu 2 Luồng & 3 Tầng Ngôn Ngữ

### 3.1. Nguyên tắc 2 Luồng Độc Lập (Không cộng gộp mẫu số)
- **Luồng 1 (`track1_longitudinal`):** Chuỗi thời gian đa năm 2021–2026 (GitHub Innovation Graph, Indeed Hiring Lab, Stack Overflow Survey, JetBrains Developer Ecosystem, Eurostat ICT, Layoffs.fyi, BLS Open Data, World Bank, VN History trích dẫn công khai).
- **Luồng 2 (`track2_job_postings`):** Tin tuyển dụng thực tế 2026 đa quốc gia (ưu tiên nguồn không cần API key trước: Public ATS JSON Greenhouse/Lever/Ashby/SmartRecruiters/Workable/Recruitee + API công khai theo quốc gia + 4 sàn VN + các nguồn keyed tùy chọn).
- **Cầu nối hợp lệ duy nhất:** Dùng chung bộ từ điển `configs/taxonomy_*.yaml` và nhãn hiển thị `configs/labels_vi.yaml` để **đối chiếu chéo**, không trộn mẫu số.

### 3.2. Nguyên tắc 3 Tầng Ngôn Ngữ & Regex CJK
1. `01_raw` / `02_staging`: Giữ nguyên 100% ngôn ngữ gốc (`EN / VI / ZH / JA / KO / DE`), **cấm dịch máy JD**.
2. `04_processed`: Dùng từ điển 6 ngôn ngữ và **ASCII lookaround regex** `(?<![A-Za-z0-9_+#.])...(?![A-Za-z0-9_+#.])` (cấm `\b` cho tên công nghệ Latinh để tránh bắt trượt chuỗi CJK viết liền như `熟悉Python开发`, `React経験者`).
3. `05_marts` / `outputs/figures`: Ánh xạ duy nhất qua `configs/labels_vi.yaml` sang Tiếng Việt chuẩn.

### 3.3. Thứ tự Pipeline Chuẩn (Đã chuẩn hóa phụ thuộc)
- Bước 01 (`01_ingest_and_stage.py`): Gom `01_raw` → `02_staging` theo Unified Schema + đánh cờ `has_full_description` theo từng bản ghi.
- Bước 02 (`02_clean_technical.py`): Gỡ HTML, chuẩn hóa Unicode NFC, quy đổi ngày đăng, **chuẩn hóa `city_norm`** & `country`, lọc tin hết hạn/lỗi kỹ thuật → Quarantine.
- Bước 03 (`03_dedupe_and_fingerprint.py`): Khử trùng 2 tầng (URL + Cross-Platform Fingerprint dùng `sha256` dựa trên `city_norm` đã chuẩn hóa ở Bước 02).
- Bước 04 (`04_filter_it_domain.py`): Lọc miền CNTT 3 nhãn (`it_confirmed | non_it | ambiguous`) + xuất mẫu QC 200 dòng.
- Bước 05 (`05_extract_features.py`): Trích xuất `technologies`, `role_family` (14 nhóm + `software_other`), `seniority`, `work_mode` đa ngôn ngữ → `04_processed`.
- Bước 06 (`06_audit_and_validate.py`): 5 phép kiểm tra (Bảo toàn `= 0`, Diff, Canary 25–30 mẫu, Contract, Provenance) + cảnh báo `LOW_N` (`n < 200`).
- Bước 07 (`07_build_marts.py`): Tạo 9 CSV marts tại `data/05_marts/`.
- Bước 08 (`08_render_charts.py`): Xuất 8 biểu đồ PNG 300 DPI + SVG tại `outputs/figures/`.

---

## 4. Lệnh Chuẩn Trong `.venv` (Windows PowerShell)

```powershell
# Kiểm tra lint & format
.\.venv\Scripts\ruff check .
.\.venv\Scripts\ruff format --check .

# Chạy toàn bộ unit test
.\.venv\Scripts\pytest

# Chạy pipeline (từ Phase 5)
.\.venv\Scripts\python main.py --dry-run
```
