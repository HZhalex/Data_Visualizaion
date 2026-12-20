# `data/01_raw/` — Kho Dữ Liệu Thô Bất Biến (Immutable)

## 1. Vai trò thư mục
Lưu trữ nguyên trạng 100% dữ liệu gốc thu thập từ crawler (`crawl/`) và các bộ dữ liệu lịch sử/vĩ mô bên ngoài (`external/`) làm nguồn sự thật duy nhất (Single Source of Truth) cho toàn bộ pipeline.

## 2. Input → Output / Schema
- **Input:**
  - `crawl/{run_id}/{source}-{country}.jsonl` + `crawl/{run_id}/run_meta.json`: Output nguyên gốc từ `src/crawl.py` và `src/crawlers/fetch_details.py`, mỗi bản ghi có `run_id` và `scraped_at` (ISO-8601 UTC).
  - `external/{source_id}/`: File CSV/TSV/JSON gốc tải về kèm file `README_source.txt` hoặc metadata ghi nguồn, ngày tải, phiên bản.
  - `external/vn_history/`: Bảng tổng hợp lịch sử Việt Nam 2021–2026 kèm nguồn trích dẫn công khai.
- **Output:** Là đầu vào chỉ-đọc cho `pipeline/01_ingest_and_stage.py`.

## 3. File được phép vs. Cấm sửa
- **Được phép:** Chỉ thêm thư mục đợt chạy mới (`crawl/{run_id}/`) hoặc bộ dữ liệu ngoài mới (`external/{source_id}/`).
- **CẤM TUYỆT ĐỐI:** Không chỉnh sửa tay, không dịch máy, không ghi đè, không xóa bất kỳ file dữ liệu nào đã lưu trong `01_raw/`. Không đưa dữ liệu synthetic vào đây.

## 4. Lệnh chạy & kiểm tra
```powershell
# Kiểm kê tệp hiện có trong 01_raw
Get-ChildItem -Path "data\01_raw" -Recurse -File
```
