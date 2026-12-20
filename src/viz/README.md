# `src/viz/` — Tầng Trực Quan Hóa Chuẩn Xuất Bản Tiếng Việt

## 1. Vai trò thư mục
Vẽ toàn bộ 8 biểu đồ phân tích cốt lõi tuân thủ 3 nền tảng học thuật (Cleveland & McGill 1984, Tamara Munzner What–Why–How, Edward Tufte Data-Ink Ratio), dùng hệ màu nhấn nhất quán cho Việt Nam (`#D62828`) và xuất đồng thời `PNG` (300 DPI) + `SVG`.

## 2. Input → Output / Schema
- **Input:** **Chỉ đọc** các file CSV đã chuẩn hóa Tiếng Việt tại `data/05_marts/mart_*.csv` và style từ `configs/viz_style.py`.
- **Các module dự kiến (Phase 4):**
  - `plot_market.py`: Biểu đồ `01_dev_growth_base100` và `02_global_layoffs_vs_vn_volume`.
  - `plot_roles.py`: Biểu đồ `04_roles_structure_comparison`.
  - `plot_seniority.py`: Biểu đồ `05_seniority_gap_comparison`.
  - `plot_tech_workmode.py`: Biểu đồ `03_tech_rank_bump_2021_2026`, `06_tech_cooccurrence_heatmap`, `07_workmode_trends_and_snapshot`, `08_vn_geographic_concentration`.
- **Output:** `outputs/figures/01_*.png` & `.svg` đến `08_*.png` & `.svg`.

## 3. File được phép vs. Cấm sửa
- **Được phép sửa:** Các module trong `src/viz/`.
- **Cấm:** Không hardcode màu sắc/font trong `src/viz/` (đọc từ `configs/viz_style.py`); không dùng Pie Chart, 3D Chart, Dual-axis lệch tỷ lệ, Word Cloud; không đọc trực tiếp `01_raw` hay `04_processed`.

## 4. Lệnh chạy & kiểm tra
```powershell
.\.venv\Scripts\ruff check src/viz/
.\.venv\Scripts\python pipeline/08_render_charts.py
```
