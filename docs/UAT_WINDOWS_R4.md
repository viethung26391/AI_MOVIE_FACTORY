# UAT Windows — R4 (kiểm thử trực tiếp trước khi sản xuất)

## A. Khởi động / Migration
- [ ] Chạy `START_WINDOWS.bat` thành công, 10 Tab hiển thị và cửa sổ không treo.
- [ ] Nếu dùng DB R3, bản `backups/before_upgrade_r4` được tạo trước khi thêm bảng R4.
- [ ] Dự án R3, Scene/Shot, bản duyệt và file media trước đó không bị ghi đè.

## B. Tab 01
- [ ] Danh sách Phong cách có ít nhất 10 mục, cho phép custom.
- [ ] Ngôn ngữ thoại chọn VI/EN/CN/JP/KR/FR/ES/DE/TH/đa ngôn ngữ/không thoại.
- [ ] Phụ đề dropdown VI+EN/VI/EN/NONE; SQLite lưu mã không phải nhãn.
- [ ] Nút GỢI Ý chọn phong cách theo ý tưởng, user vẫn đổi lại được.
- [ ] Xóa sai ID xác nhận: không xóa. Xóa khi job pending: chặn.
- [ ] Xóa thành công: backup SQLite có dự án trước xóa, DB đã xóa và ảnh/video ngoài đĩa vẫn nguyên.

## C. Muse Login — proxy HTTP user/password
- [ ] Cài/start gateway từ Tab 06, key hợp lệ và gateway bind loopback.
- [ ] Thêm MUSE 01 với HTTP proxy username/password: password không xuất hiện trong SQLite.
- [ ] Nhấp đúp MUSE 01: IP egress là IP proxy. Proxy sai: KHÔNG mở Chrome DIRECT.
- [ ] Chrome mở đúng Profile riêng, nhập Muse bằng thao tác tay.
- [ ] Sau khi login: Muse2API POST /admin/accounts nhận proxy cùng cookie; nhận chính xác account ID; xác minh GET proxy; GUI hiển thị đồng bộ; trình duyệt đóng.
- [ ] Mở lại slot MUSE 01: refresh cookies vào cùng Account ID, không tạo account mới.
- [ ] Hai Muse với hai proxy khác nhau không lẫn phiên/cookie và không mở đè cùng Profile.
- [ ] Test thực tế một ảnh và một video MP4, ghi Job ID và kết quả.

## D. Regression
- [ ] REQUEST.ZIP → RESULT.ZIP → staging → duyệt A/B.
- [ ] Gateway tạo image/video, poll/tải kết quả, QC, dựng bằng FFmpeg, duyệt C.
- [ ] Pause/reopen/chạy lại không gửi trùng job không rõ trạng thái.
- [ ] Log và ZIP không chứa token, cookie, proxy password.

**Chỉ đánh dấu UAT đạt sau khi thao tác thực sự trên máy Windows của người dùng.**

## E. R4.1 — Đồng bộ proxy & sửa hiển thị
- [ ] Chọn tài khoản đã đăng nhập trong Account Pool: đúng proxy server + username xuất hiện, ô password trống nhưng nút TEST tự dùng password đã lưu trong Windows (không cần nhập lại).
- [ ] TEST PROXY saved thành công: IP hiện ngay, trạng thái OK, cột thời điểm theo giờ Việt Nam.
- [ ] LẤY DANH SÁCH MUSE và tắt/mở tool: IP lần TEST gần nhất vẫn hiện, không giả là IP mới nếu chưa kiểm tra lại.
- [ ] TEST PROXY saved lỗi: cột IP đổi Không kết nối, tình trạng đổi Proxy lỗi, không còn IP/OK cũ.
- [ ] LƯU proxy khác: kết quả cũ bị vô hiệu, hiển thị Chưa kiểm tra (proxy vừa lưu).
- [ ] Đổi proxy server hoặc username trước khi TEST: tool KHÔNG tự tái dùng password proxy cũ.
- [ ] Kiểm tra `backups/before_upgrade_r4_1` được tạo khi nâng cấp database đã có, media/Scene/Shot cũ giữ nguyên.
