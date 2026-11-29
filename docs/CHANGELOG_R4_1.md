# R4.1 — Đồng bộ Proxy & sửa IP/Trạng thái Account Pool (24/11/2026)

## Đã sửa

1. **Không nhập lại HTTP proxy username/password ở ACCOUNT POOL** sau khi đăng nhập Muse.
   - Liên kết Account Pool qua `gateway_account_id` của Muse Login.
   - Khi chọn account: tự điền đúng server + username của profile liên kết.
   - Password vẫn **không hiện lên màn hình**; chỉ được đọc khi TEST/LƯU, theo Account ID, từ Windows Credential Manager.
   - Nếu thay server hoặc username thì **không tự dùng lại mật khẩu cũ**; yêu cầu nhập password mới.
   - Nếu account chưa được liên kết hoặc nhiều profile trùng mapping, từ chối tự gán mật khẩu để tránh nhầm proxy giữa 10–20 Muse.

2. **IP/Trạng thái và Tình trạng cập nhật ngay sau TEST PROXY**.
   - Nếu Muse2API trả `proxy_reachable=true`, `exit_ip`, `tested_saved_proxy=true`, tool lưu **riêng kết quả không nhạy cảm** vào SQLite theo Account ID, hiển thị IP và nhãn `(test gần nhất)`.
   - `LẤY DANH SÁCH MUSE` vẫn hiện IP lần TEST gần nhất nếu endpoint `/admin/accounts` chưa trả `exit_ip`.
   - Khi tắt/mở lại tool, thông tin kiểm tra gần nhất vẫn hiện (kèm cột **Kiểm tra lúc** theo giờ Việt Nam).
   - Nếu `proxy_reachable=false` cho **proxy đã lưu**, IP cũ bị bỏ và Tình trạng đổi thành `Proxy lỗi`.
   - Nếu TEST proxy mới **chưa lưu**, hiển thị `(proxy thử, chưa lưu)`, không coi là proxy chính thức của tài khoản.
   - Sau khi LƯU proxy mới, bảng hiện `Chưa kiểm tra (proxy vừa lưu)` và không dùng IP/OK cũ, kể cả endpoint gateway giữ dữ liệu cũ.
   - `TEST PHIÊN MUSE` cập nhật cột **Tình trạng** ngay khi gateway xác nhận `ok=true/false`.

3. **An toàn dữ liệu**
   - Backup SQLite trước lần mở R4.1 với database có sẵn: `backups/before_upgrade_r4_1/`.
   - Thêm bảng `muse_proxy_checks` (chỉ account ID, địa chỉ proxy không có mật khẩu, IP, tình trạng, thời điểm); không di chuyển hay sửa các dự án/Scene/Shot/media cũ.
   - Mật khẩu proxy, cookie Muse, API key không lưu trong bảng mới, kết quả ZIP hay log chẩn đoán.

## Kiểm thử

- 44 bài kiểm thử offline đạt; 1 test giao diện PySide6 bị skip do môi trường chạy kiểm thử không có PySide6.
- Kiểm thử gồm: mapping theo Account ID, kho mật khẩu giả, đổi proxy đòi mật khẩu mới, cache IP qua lần khởi động lại, proxy lỗi loại bỏ IP cũ, lưu proxy mới làm mất hiệu lực OK cũ, không lẫn Account ID, không hiển thị mật khẩu.
- **Chưa nghiệm thu** GUI Windows thực tế, Muse2API trên Windows, proxy và video Muse thật.

## Cách cập nhật

**Khuyên dùng bản vá an toàn** nếu bạn đang sử dụng source R4 gốc. Giải nén `HUNGPV_R4_TO_R4_1_SAFE_PATCH.zip`, chạy `APPLY_R4_1_SAFE.ps1` với đường dẫn thư mục source R4. Script kiểm tra SHA-256 của hai file sẽ sửa; nếu source đã khác R4 gốc, script **từ chối ghi đè** để bảo vệ những sửa đổi bạn có thể đã thực hiện.

Hoặc giải nén bản **R4.1 FULL PREVIEW** ra thư mục mới (không ghi đè source hiện tại). Dữ liệu của tool mặc định lưu ở `Documents\\HungPV_AI_Movie_Studio_R1`, độc lập thư mục source.

## Các bước nghiệm thu trên Windows

1. Mở R4.1 → Tab 06 → ĐĂNG NHẬP MUSE, xác nhận tài khoản MUSE 01 và proxy cũ vẫn có.
2. Tại ACCOUNT POOL, chọn MUSE 01 đã đồng bộ. Server và Username tự điền; ô Password vẫn trống/che, nhưng hiển thị dòng giải thích sẽ tự đọc từ Windows khi TEST/LƯU.
3. Không nhập lại password, bấm TEST PROXY. Với kết quả `proxy_reachable=true, exit_ip=206.125.175.10, session_ok=true, tested_saved_proxy=true`, bảng phải hiện `206.125.175.10 (test gần nhất)` và `OK`, cột thời gian kiểm tra có giá trị.
4. Bấm LẤY DANH SÁCH MUSE, kiểm tra IP vẫn hiện. Tắt/mở tool, IP gần nhất vẫn còn với nhãn rõ ràng.
5. Khi TEST proxy bị lỗi, bảo đảm bảng đổi `Không kết nối` / `Proxy lỗi`, không giữ IP/OK cũ; chỉ thử với cấu hình không gây rủi ro cho tài khoản.
6. Sau khi LƯU proxy khác, bảng phải về `Chưa kiểm tra (proxy vừa lưu)` cho đến khi test lại.

**Không** coi các bài kiểm thử offline là bằng chứng khả năng tạo video thật. Chỉ nghiệm thu sản xuất sau khi một job Muse qua tài khoản/proxy thực tế hoàn thành và MP4 được tải đúng Shot.
