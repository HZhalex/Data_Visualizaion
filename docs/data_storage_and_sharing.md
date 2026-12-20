# Hướng Dẫn Lưu Trữ, Upload & Chia Sẻ Dữ Liệu

Tài liệu này trả lời trực tiếp câu hỏi **"Up dữ liệu lên đâu?"** cho repo `Data_Visualizaion` (`https://github.com/HZhalex/Data_Visualizaion.git`), dựa trên dung lượng thực tế của đợt chạy live (`2026-12-18`), giới hạn GitHub, và yêu cầu bản quyền/ToS của từng nguồn dữ liệu.

---

## 1. Tại sao KHÔNG push toàn bộ `data/` trực tiếp lên GitHub?

1. **Giới hạn kỹ thuật của GitHub:** GitHub chặn cứng mọi file đơn lẻ **> 100 MB** và khuyến nghị dung lượng repo **< 1 GB**. Riêng thư mục `data/01_raw/external/stackoverflow_survey/` đã chiếm **735,65 MB** (6 file CSV, trong đó 5 file > 100 MB).
2. **Bản quyền & điều khoản sử dụng (ToS):** Nội dung mô tả công việc đầy đủ (`description`) thu thập từ các sàn tuyển dụng thương mại (`vietnamworks`, `glints`, `kr_boards`, `jp_boards`, `himalayas`, `jobicy`, `arbeitnow`...) **không được phép phát tán công khai** ra repo public, Kaggle hay Hugging Face Datasets.
3. **Bảo vệ thông tin nhạy cảm:** `.gitignore` hiện đã chặn toàn bộ `data/*` (trừ `README.md` và `.gitkeep`), `outputs/audit_logs/*`, `outputs/figures/*`, `outputs/dry_run/`, và `.env*` để tránh lộ API key hoặc profile đăng nhập trình duyệt.

---

## 2. Bản Đồ Lưu Trữ: Mỗi Nhóm Dữ Liệu Upload Lên Đâu?

| Nhóm dữ liệu / thư mục | Dung lượng thực | Đẩy lên đâu? | Quyền truy cập | Lý do |
|---|---:|---|---|---|
| Code, `configs/*.yaml`, `pipeline/`, `src/`, `tests/`, `docs/`, `AGENT.md`, `outputs/dataset_manifest.json` | ~nhẹ (< 5 MB) | **GitHub repo (`main`)** | Theo repo nhóm | Mã nguồn + cấu hình + mã băm SHA-256 giúp tái lập 100% pipeline |
| `data/05_marts/*.csv` (9 file tổng hợp) + `outputs/figures/*` (8 PNG + 8 SVG) + `outputs/audit_logs/*` | **~4,54 MB** (`0,17 + 4,32 + 0,05`) | **Khuyến nghị: GitHub Releases (asset `.zip`)** *hoặc* commit có chủ đích nếu nhóm/giảng viên muốn xem ngay trên GitHub | Nội bộ nhóm / repo | Nhẹ, chỉ là số liệu tổng hợp & biểu đồ, không chứa JD thô của sàn |
| `data/01_raw/crawl/` (**9.846 tin thô**) + `data/04_processed/` (**8.655 tin sạch**) + `data/03_quarantine/` | **~73,78 MB** (`53,37 + 18,66 + 1,75`) | **Google Drive / OneDrive (thư mục chia sẻ giới hạn)** *hoặc* GitHub Private Release | **Chỉ thành viên nhóm / giảng viên (Restricted)** | Không re-crawl mất ~1 giờ, đồng thời tuân thủ ToS không phát tán JD thô công khai |
| `data/02_staging/` (Parquet trung gian) | **93,10 MB** | **Không bắt buộc upload** (tùy chọn đưa vào Drive backup) | Nội bộ | Tái tạo lại hoàn toàn chỉ trong ~2 phút bằng `python main.py --step all` |
| `data/01_raw/external/` (**Stack Overflow 735,65 MB**, Indeed 47,02 MB, GitHub 9,53 MB, Eurostat 2,75 MB, Layoffs 0,72 MB, World Bank 0,03 MB) | **795,70 MB** | **Không cần upload lên GitHub!** Tái tải từ nguồn gốc qua URL lưu trong từng `download_meta.json` (hoặc lưu 1 bản dự phòng trên Google Drive chung để tránh link thay đổi) | Theo giấy phép gốc (ODbL, CC BY 4.0...) | File gốc công khai, dung lượng lớn; mỗi thành viên tải 1 lần bằng script |
| `data/01_raw/external/vn_history/` (bảng chỉ số TopDev 4 dòng) | **< 0,01 MB** | Có thể giữ trên Drive cùng bundle (hoặc lưu trữ nội bộ có trích dẫn URL) | Nội bộ / trích dẫn học thuật | Chỉ gồm con số tổng hợp công khai kèm cột `source_name`, `source_url`, `accessed_at` |
| `.env.local`, cookie/profile trình duyệt (`data/browser/`) | — | **CẤM TUYỆT ĐỐI upload đi bất kỳ đâu** | Chỉ trên máy cá nhân | Chứa khóa API & phiên đăng nhập |

---

## 3. Lựa Chọn Thực Tế Khuyến Nghị Cho Đồ Án Môn Học

### Phương án A — Nhanh, miễn phí, an toàn nhất (Khuyến nghị mặc định)
1. **GitHub (`HZhalex/Data_Visualizaion`):** Push toàn bộ code, `configs/`, `docs/`, `tests/`, và `outputs/dataset_manifest.json`.
2. **Google Drive / OneDrive (chế độ *Restricted* cho nhóm & giảng viên):** Tạo thư mục `Data_Visualization_IT_Workforce_2026/` gồm 3 thư mục con:
   - `01_crawl_and_processed/` — gói zip chứa `data/01_raw/crawl/`, `data/03_quarantine/`, `data/04_processed/`, `data/05_marts/`.
   - `02_external_backup/` — bản dự phòng `data/01_raw/external/` (~796 MB, đặc biệt Stack Overflow 2021–2026 phòng khi URL thay đổi).
   - `03_deliverables_v1/` — `outputs/figures/` (PNG 300 DPI + SVG), `outputs/audit_logs/`, `outputs/dataset_manifest.json`.
3. **GitHub Releases (tùy chọn khi nộp mốc):** Đính kèm bản zip chỉ gồm **sản phẩm tổng hợp** (`data/05_marts/` + `outputs/figures/` + `outputs/audit_logs/` + `outputs/dataset_manifest.json`, ~4,5 MB) vào tag ví dụ `v0.1.0-live`.

### Phương án B — Khi nhóm làm việc dài hạn, muốn version dữ liệu tự động
- Dùng **DVC (`dvc init`)** kết hợp remote miễn phí như **Google Drive** hoặc **Cloudflare R2** (10 GB miễn phí/tháng). Repo Git chỉ lưu file con trỏ `.dvc`, còn file Parquet/CSV nặng nằm trên remote.

---

## 4. Lệnh PowerShell Đóng Gói & Kiểm Chứng Trước Khi Upload

Chạy tại thư mục gốc repo `c:\Users\ASUS\Videos\Data_Visualizaion`:

```powershell
# 1. Tạo thư mục tạm đóng gói ngoài repo (không làm bẩn git status)
$pkg = Join-Path $env:TEMP "dv_it_workforce_bundle_20261218"
New-Item -ItemType Directory -Force -Path $pkg | Out-Null

# 2. Đóng gói Luồng 2 (crawl thô + quarantine + processed + marts) -> upload Google Drive (Restricted)
Compress-Archive -Force `
  -Path "data\01_raw\crawl", "data\03_quarantine", "data\04_processed", "data\05_marts" `
  -DestinationPath "$pkg\track2_data_private.zip"

# 3. Đóng gói sản phẩm tổng hợp (~4.5 MB) -> đính kèm GitHub Release hoặc nộp giảng viên
Compress-Archive -Force `
  -Path "data\05_marts", "outputs\figures", "outputs\audit_logs", "outputs\dataset_manifest.json" `
  -DestinationPath "$pkg\deliverables_marts_and_figures.zip"

# 4. Đóng gói dự phòng Luồng 1 (~796 MB, tùy chọn) -> upload Google Drive backup
Compress-Archive -Force `
  -Path "data\01_raw\external" `
  -DestinationPath "$pkg\track1_external_backup.zip"

# 5. Tính SHA-256 kiểm chứng file nén
Get-FileHash "$pkg\*.zip" -Algorithm SHA256 | Format-Table -AutoSize
```

> **Lưu ý khi chia sẻ cho thành viên mới:** Sau khi giải nén `track2_data_private.zip` (và `track1_external_backup.zip`) vào `data/`, chạy `.\.venv\Scripts\python.exe main.py --step all` rồi so sánh SHA-256 của 9 file CSV trong `data/05_marts/` với [outputs/dataset_manifest.json](../outputs/dataset_manifest.json) để xác nhận toàn vẹn 100%.

---

## 5. Checklist An Toàn Trước Khi Share / Push

- [ ] `git status --short` **không** hiện file nào trong `data/01_raw/` đến `data/05_marts/`, `.env.local`, hay `data/browser/`.
- [ ] Link Google Drive đặt quyền **Chỉ người có quyền truy cập / giảng viên** (không bật *Public index*).
- [ ] Không đẩy full JD thương mại (`vietnamworks`, `glints`, `kr_boards`, `jp_boards`, ...) lên Kaggle, Hugging Face hoặc repo public.
- [ ] Khi trích dẫn **Stack Overflow Survey** (ODbL 1.0) và **Indeed Hiring Lab** (CC BY 4.0) trong báo cáo, ghi đầy đủ nguồn và ngày snapshot (`download_meta.json`).
