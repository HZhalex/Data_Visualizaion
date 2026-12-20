# `outputs/` — Báo Cáo Kiểm Toán, Biểu Đồ Xuất Bản & Manifest

## 1. Vai trò thư mục
Lưu trữ toàn bộ sản phẩm đầu ra có thể kiểm chứng của pipeline: nhật ký kiểm toán từng bước, danh sách sự cố nguồn crawl, 8 biểu đồ xuất bản (PNG 300 DPI + SVG), và file `dataset_manifest.json` truy vết phiên bản dữ liệu.

## 2. Input → Output / Schema
- `audit_logs/`:
  - `source_issues.md`: Ghi rõ mọi nguồn bị `403`, `429`, đổi DOM hoặc yêu cầu CAPTCHA/đăng nhập.
  - `01_staging_summary.md`, `03_dedupe_report.md`, `04_ambiguous_sample.csv`, `04_qc_sample_200.csv`.
  - `pipeline_audit_report.md`: Tổng hợp 5 phép kiểm tra, bảng đối chiếu 25–30 Canary Samples, cảnh báo `LOW_N` (`n < 200`), và Control-Source Check.
- `figures/`:
  - `01_dev_growth_base100.{png,svg}` … `08_vn_geographic_concentration.{png,svg}`.
- `dataset_manifest.json` (Phase 5): Sinh tự động gồm `version`, `generated_at_utc`, `git_commit`, số dòng từng tầng, mã băm SHA-256 các mart CSV.

## 3. File được phép vs. Cấm sửa
- **Được phép ghi đè tự động:** Toàn bộ artifact sinh bởi `pipeline/` và `main.py`.
- **Cấm:** Không sửa tay số liệu trong `pipeline_audit_report.md` hay `dataset_manifest.json`; mọi thay đổi phải chạy lại từ pipeline.

## 4. Lệnh chạy & kiểm tra
```powershell
Get-ChildItem -Path "outputs" -Recurse -File
```
