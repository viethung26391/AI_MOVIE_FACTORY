# R7 CANVAS 2.0 HOTFIX01 — STARTUP FIX
Sửa AttributeError tại install_canvas_workspace: QScrollArea.layout() trả None. Nút đổi theme được tạo trực tiếp trong layout nội dung ở make_settings, trước khi bọc QScrollArea. Giữ nguyên các chức năng, Python 3.12 x64, Workflow, DB và gateway.

Sau UPDATE_WINDOWS.bat, chạy START_WINDOWS.bat. Có thể chạy RUN_STARTUP_GUI_TEST_WINDOWS.bat trước (không cần pytest, dùng SQLite tạm, chặn HTTP requests, kiểm tra khởi tạo khi DB rỗng và có dự án, 4 tab, 10 màn hình cũ, theme, Canvas/Storyboard/Thư viện). Không thay thế nghiệm thu Muse hoặc giao diện Windows thực tế.

Bản vá dùng SHA-256 của bản CANVAS 2.0 FULL SOURCE đã bàn giao. Nếu có sửa source trên máy, dừng an toàn. Backup + rollback chỉ source. Không sửa các chức năng khác ngoài lỗi khởi động và kiểm thử liên quan.

Kiểm thử tại môi trường build: 114 passed, 4 skipped (Qt không có); kiểm tra cú pháp Python 3.12 bằng AST, không phải chạy Python 3.12 Windows thực tế.
