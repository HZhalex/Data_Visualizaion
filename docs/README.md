# `docs/` — Tài Liệu Kiến Trúc, Lưu Trữ Dữ Liệu & Phương Pháp Luận

## 1. Vai trò thư mục
Lưu trữ toàn bộ tài liệu kỹ thuật, hướng dẫn lưu trữ/chia sẻ dữ liệu giữa các thành viên nhóm, từ điển dữ liệu (Data Dictionary), và tài liệu phương pháp luận phục vụ viết báo cáo môn học **Trực quan hóa dữ liệu (2021–2026)**.

## 2. Input → Output / Schema

| Tài liệu | Nội dung chính | Đối tượng đọc |
|---|---|---|
| [data_storage_and_sharing.md](data_storage_and_sharing.md) | Hướng dẫn **upload/sao lưu dữ liệu đi đâu** (GitHub vs. Google Drive/OneDrive vs. GitHub Releases vs. DVC), quy định bản quyền/ToS, lệnh nén & đối soát SHA-256 | Cả nhóm & nộp bài |
| [architecture.md](architecture.md) | Sơ đồ kiến trúc 2 luồng độc lập, lưu trữ 5 tầng cục bộ, 3 tầng ngôn ngữ & regex CJK, bảng ánh xạ Bước 01 → 08 | Kỹ thuật & bảo vệ đồ án |
| [data_dictionary.md](data_dictionary.md) | Từ điển cột đầy đủ cho Unified Schema Contract (Luồng 2), các bảng Luồng 1, và 9 file CSV mart tại `data/05_marts/` | Phân tích & trực quan hóa |
| [methodology_and_limitations.md](methodology_and_limitations.md) | Quy trình kiểm toán bảo toàn, nguyên tắc trực quan hóa (Cleveland & McGill, Munzner, Tufte), các hạn chế nguồn & cảnh báo `LOW_N` thực tế | Báo cáo cuối kỳ |

> Các số liệu dòng, dung lượng và mã băm SHA-256 trong `docs/` được đối chiếu trực tiếp từ [outputs/dataset_manifest.json](../outputs/dataset_manifest.json) (phiên bản `mode: live`, sinh lúc `2026-12-18T11:31:02Z`) và [outputs/audit_logs/pipeline_audit_report.md](../outputs/audit_logs/pipeline_audit_report.md).

## 3. File được phép vs. Cấm sửa
- **Được phép:** Cập nhật tài liệu Markdown khi thêm nguồn dữ liệu, đổi schema, đổi chính sách chia sẻ hoặc cập nhật kết quả đợt chạy live mới.
- **Cấm:** Không lưu dữ liệu thô (`*.csv`, `*.parquet`, `*.jsonl`), file nén (`*.zip`), file bí mật (`.env*`) hoặc bản sao PDF báo cáo thương mại vào `docs/`. Không sửa tay số liệu mâu thuẫn với `outputs/dataset_manifest.json`.

## 4. Lệnh chạy & kiểm tra
```powershell
# Liệt kê tài liệu trong docs/
Get-ChildItem -Path "docs" -File

# Kiểm tra repo sau khi cập nhật tài liệu
.\.venv\Scripts\ruff check .
git status --short
```
