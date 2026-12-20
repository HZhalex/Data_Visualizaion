# `src/validation/` — Tầng Kiểm Toán Bảo Toàn, Canary & Data Contract

## 1. Vai trò thư mục
Thực thi tự động 5 phép kiểm tra bắt buộc sau mọi bước biến đổi dữ liệu để đảm bảo không rò rỉ dữ liệu, không sai lệch mẫu số, không vi phạm hợp đồng 2 luồng và kiểm soát chặt chất lượng trích xuất đa ngôn ngữ.

## 2. Input → Output / Schema
- **Input:** Dữ liệu trước/sau mỗi bước (`02_staging`, `03_quarantine`, `04_processed`, `05_marts`) + `configs/canary_ids.yaml` + `configs/sources_registry.yaml`.
- **Các module dự kiến (Phase 3):**
  - `conservation.py`: Kiểm tra phương trình bảo toàn `Input == Kept + Quarantine + Dup` (sai lệch `= 0` trên tổng thể và từng `source_id`), tính bảng Diff `% null`, phân vị `description_len` (`p10/p50/p90`).
  - `canary.py`: Theo dõi 25–30 bản ghi mẫu cố định đủ 6 ngôn ngữ và các ca biên (`Java/JavaScript`, `C/C++/C#`, `熟悉Python开发`, `React経験者`, `REMOTE_ONLY`, `non_it`).
  - `audit.py`: Kiểm tra Data Contract, Provenance 100%, ngưỡng cỡ mẫu tối thiểu (`n >= 200`, gắn cờ `[WARN: LOW_N]`), Control-Source Check (Survey vs. Jobs), và sinh `outputs/audit_logs/pipeline_audit_report.md`.

## 3. File được phép vs. Cấm sửa
- **Được phép sửa:** Mọi module kiểm chứng trong `src/validation/` (100% Google docstring, type annotations, `ruff` pass).
- **Cấm:** Không tắt hoặc hạ ngưỡng kiểm tra bảo toàn (`sai lệch != 0` bắt buộc raise lỗi).

## 4. Lệnh chạy & kiểm tra
```powershell
.\.venv\Scripts\ruff check src/validation/
.\.venv\Scripts\pytest tests/test_conservation.py
```
