# `src/` — Mã Nguồn Tái Sử Dụng Cốt Lõi

## 1. Vai trò thư mục
Chứa toàn bộ logic nghiệp vụ tái sử dụng của dự án, chia làm 4 gói độc lập có hướng phụ thuộc chặt chẽ để tránh vòng lặp import và giữ kiến trúc sạch.

## 2. Input → Output / Schema & Sơ đồ phụ thuộc

```text
configs/*.yaml & configs/viz_style.py
          │
          ▼
┌─────────────────────┐
│   src/crawlers/     │  → Ghi data/01_raw/crawl/{run_id}/ & nạp 01_raw/external/
└─────────────────────┘
          │ (chỉ giao tiếp qua file ở data/)
          ▼
┌─────────────────────┐      ┌──────────────────────┐
│  src/processing/    │ ───► │   src/validation/    │  → Kiểm chứng 5 tiêu chí & audit_logs/
└─────────────────────┘      └──────────────────────┘
          │ (ghi data/05_marts/*.csv)
          ▼
┌─────────────────────┐
│     src/viz/        │  → Đọc duy nhất data/05_marts/*.csv → outputs/figures/
└─────────────────────┘
```

**Quy tắc import giữa các gói:**
- `src/crawlers/` **chỉ** import chuẩn Python, thư viện mạng/parsing, nội bộ `src/crawlers/` và đọc `configs/`.
- `src/processing/` được import tiện ích địa lý từ `src/crawlers/places.py` (nếu cần) và đọc `configs/*.yaml`; **không** import `src/viz/` hay `pipeline/`.
- `src/validation/` được đọc `configs/canary_ids.yaml`, `configs/sources_registry.yaml` và nhận DataFrame từ `pipeline/` hoặc `src/processing/`; **không** import `src/crawlers/` hay `src/viz/`.
- `src/viz/` **chỉ** import `configs/viz_style.py`, đọc CSV từ `data/05_marts/` và xuất hình sang `outputs/figures/`; **không** import `src/crawlers/` hay `src/processing/`.

## 3. File được phép vs. Cấm sửa
- **Được phép sửa:** Mọi module trong `src/` theo từng Phase (tuân chuẩn `pyproject.toml`).
- **Cấm sửa tay:** `src/crawlers/country_names.py` (tệp sinh tự động từ CLDR).
- **Đã xóa vĩnh viễn:** `src/crawlers/storage.py` (MinIO/MongoDB).

## 4. Lệnh chạy & kiểm tra
```powershell
.\.venv\Scripts\ruff check src/
.\.venv\Scripts\ruff format --check src/
.\.venv\Scripts\pytest
```
