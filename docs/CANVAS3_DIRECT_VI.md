# R7 CANVAS 3.0 DIRECT PRODUCTION (Preview)
Baseline: R7 CANVAS 2.0 HOTFIX01. Python 3.12 x64, giữ Workflow V7 Canvas và Muse2API.

## Cách sử dụng
- Menu phân cấp Mùa/Tập/Cảnh; S01E01 là mã tập, không đổi ID của phim. Shot hiển thị thứ tự ngắn.
- Mỗi Node có nút theo trạng thái. Với slot ảnh: tạo đúng slot -> chờ Muse -> tải -> chọn và xem ứng viên -> xác nhận duyệt. Có nhiều ứng viên thì chọn trong bảng bên phải. Không đổi ảnh đã khóa âm thầm.
- Duyệt kịch bản và hình ảnh cảnh vẫn cần người dùng xác nhận. Nút chờ ghi lý do. Khi đủ Gate B, Shot có nút tạo video. Sau tải, xem và duyệt QC; có nút phân tích thoại, báo lỗi và xuất/nhập ZIP sửa Shot.
- Kết nối Muse/tùy chọn: xác nhận driver browser thật sau khi đã test account, tùy chọn reference video (chưa xác minh đầy đủ). Client key vẫn nhập ở Cài đặt. Không tự bỏ tham chiếu.
- Tạo ảnh/video còn thiếu chỉ gửi các slot/Shot đủ điều kiện thuộc phạm vi đang xem, kể cả dependency cần thiết. Giữ Ctrl để chọn nhiều Node. Tối đa theo cấu hình concurrency/batch hiện hành. Các ảnh/video lỗi đã gửi trước đó chỉ tạo lại thủ công; UNKNOWN không gửi trùng.
- Tiếp tục sản xuất: nhập giới hạn số job mới (1–200), xác nhận, tự gửi các việc hợp lệ, theo dõi/tải bằng cơ chế cũ. Không tự duyệt, không tự chạy lại sau restart, dừng khi cần duyệt/không còn việc đủ điều kiện, hết số job, đổi phạm vi hoặc rời Canvas. Dừng gửi mới không hủy job đã gửi. Poll/tải job hiện có tiếp tục theo setting cũ (toàn bộ các dự án).
- Nút Ẩn/hiện chi tiết và Toàn màn hình. Node lớn hơn; mặc định ưu tiên tỷ lệ đọc được; Vừa màn hình có thể thu nhỏ để xem hết. Zoom và phạm vi lưu theo dự án, bố cục cũ không bị ghi đè.

## Giới hạn và nghiệm thu
- Lập lịch mới dùng native slots V6/V7; dự án legacy thiếu storyboard vẫn cần trang kỹ thuật, ảnh Master legacy có nút riêng. Không phá khóa slot hoặc tự thay reference; Shot QC FAIL dùng quy trình Repair ZIP hiện có. Không có hủy job từ xa, không phải timeline editor mới hay full auto duyệt.
- Preview: chưa chạy Qt Windows, Muse thật hay ASR thật tại môi trường đóng gói. Chạy RUN_STARTUP_GUI_TEST_WINDOWS.bat rồi RUN_CANVAS3_GUI_TEST_WINDOWS.bat; test thứ hai bấm nút Node bằng Qt và giả lập submit trên DB tạm, không dùng Muse credits. Sau đó kiểm thử một slot thật, một video thật và QC bằng tài khoản của bạn.
- Giữ backup. Không nâng cấp Python, Gateway hoặc Workflow V7 lần này.
