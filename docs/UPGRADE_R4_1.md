# VÁ AN TOÀN R4 → R4.1

1. **Thoát hẳn HungPV AI Movie Studio R4**. Không chạy tool trong lúc vá.
2. Giải nén gói bản vá vào thư mục riêng (không giải nén trực tiếp vào source R4).
3. Nhấp đúp **APPLY_R4_1_SAFE.bat**; nhập đường dẫn thư mục source R4 đang dùng (ví dụ `D:\HungPV_AI_Movie_R4`).
4. Script tính SHA-256 của `app/ui.py` và `app/storage.py`. **Chỉ vá nếu chúng đúng byte bản R4 Preview gốc**. Nếu bạn/Codex đã sửa mã, script sẽ từ chối ghi đè. Hãy dùng FULL source ở thư mục mới hoặc đối chiếu diff, không bỏ qua kiểm tra.
5. Tool tạo bản backup source trước khi ghi các file thay đổi tại `source_backups/before_R4_1_patch_.../`.
6. Bật `START_WINDOWS.bat`, mở Tab 06, chọn tài khoản Muse đã đồng bộ và thử lại TEST PROXY, LẤY DANH SÁCH MUSE.
7. Khi mở với SQLite cũ, R4.1 tự sao lưu dữ liệu một lần vào `backups/before_upgrade_r4_1/` trong thư mục dữ liệu ứng dụng.

Không mất Profile, Proxy Windows Credential Manager, tài khoản Muse2API, lịch sử dự án/Scene/Shot/media. Patch KHÔNG thay thư mục dữ liệu.

## Các kiểm tra nhanh
- Username proxy tự lấy từ ĐĂNG NHẬP MUSE, password **không hiển thị** và không cần nhập lại khi TEST/LƯU với account đã liên kết.
- Sau TEST proxy đã lưu `exit_ip` xuất hiện ngay, có mốc `Kiểm tra lúc`; refresh/tắt mở vẫn hiển thị IP kiểm tra gần nhất.
- Proxy mới chưa test hoặc test lỗi không giữ IP/OK cũ như thể vẫn hoạt động.

R4.1 là Preview; GUI trên Windows và tạo video Muse thật cần kiểm thử. Chi tiết tại `docs/CHANGELOG_R4_1.md`.
