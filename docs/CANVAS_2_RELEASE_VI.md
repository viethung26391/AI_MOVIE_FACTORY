# R7 CANVAS 2.0 — Visual Workspace (Preview)

## Phạm vi
- Canvas vẽ Node bằng QGraphicsItem/QPainter trong một item duy nhất, tránh chữ/ảnh con phụ thuộc vòng đời wrapper Qt. Node có tên, nhóm, thumbnail, trạng thái. Chưa xác minh lỗi render cũ trên Windows thực tế.
- Zoom 10–300%; clamp sau fitInView, cuộn chuột, +/-/100%, phím Space hoặc chuột giữa để pan; minimap. Tạo layout mới riêng `canvas_layout_v2`, không xóa bố cục cũ. Mở cảnh đầu khi có dữ liệu. Dropdown chọn cảnh; Canvas, Storyboard, Thư viện dùng chung Store. Ảnh gallery thật, không dùng ảnh minh họa tải từ mạng.
- Panel chi tiết, preview ảnh, chọn candidate, phát MP4 trong hộp thoại Qt Multimedia (có nút mở ngoài). Duyệt Master và slot từ ảnh thực, dùng kiểm tra owner/hash/Pillow; khóa native chỉ khi candidate có provenance hợp lệ. Master legacy chưa có native attempt không tự khóa slot; phải tạo và duyệt đúng slot. Không tự thay Master đã khóa. Duyệt kịch bản/hình ảnh, gửi ảnh/video riêng hoặc batch vẫn qua xác nhận và giới hạn cũ.
- Theme sáng/tối cho các trang (Canvas giữ nền tối để dễ đọc). Giữ màn hình kỹ thuật cũ, dựng phim dạng bảng và Workflow V7 Canvas hiện có. Không thay gateway, dependency, schema, Python, hay hợp đồng ZIP.
- Gallery cũ: giữ owner/asset đang chọn qua refresh; duyệt lấy asset ID thay ô đường dẫn trống. Kiểm tra file thật; không bỏ qua hash. Chọn file tay qua nút Chọn ảnh.

## Cập nhật
1. Hoàn thành job đang chạy, đóng Studio. Giải nén gói SAFE UPDATE ở thư mục khác. Chạy UPDATE_WINDOWS.bat, chọn thư mục source R7 Canvas Preview đang chạy. Nếu baseline sai, dừng và gửi log, không ép sửa hash.
2. START_WINDOWS.bat. Không cần cài lại Python 3.12, gateway hoặc tải lại model. Workflow giữ nguyên V7 Canvas.
3. Nghiệm thu với dự án hiện có: chọn Canvas, cảnh đầu phải hiện nhân vật/bối cảnh/Shot, ảnh đã tải hiện trong Node. Thử Vừa màn hình → cuộn thu nhỏ/phóng to → 100%, kéo Node và mở lại. Chuyển Storyboard, Thư viện. Chọn ảnh bối cảnh từ gallery, xác nhận duyệt. Nếu Master V7 chưa có candidate đúng slot, thông báo rõ slot chưa khóa. Không tạo thêm job trả phí nếu chỉ thử giao diện.
4. RUN_CANVAS_GUI_TEST_WINDOWS.bat chạy test trên DB tạm, không sử dụng dữ liệu sản xuất, không gọi Muse; nếu thiếu pytest chạy RUN_TESTS_WINDOWS.bat. File mẫu CANVAS_GUI_TEST_SAMPLE.png là giao diện dữ liệu test cục bộ sau khi test đạt. Có thể gửi ảnh và kết quả test.
5. Rollback source: trong thư mục backup do updater tạo, chạy ROLLBACK_WINDOWS.bat sau khi đóng Studio. Không rollback dữ liệu. Bố cục v2 nằm riêng.

## Kiểm thử và giới hạn
- 113 test offline đạt; 3 module GUI skip do không có PySide6 trong môi trường build, pip không tìm được bản cài tại đây. Chưa chạy Windows/Python 3.12 thực, Qt render, phát video thực tế và Muse thật. Kiểm tra cú pháp theo Python 3.12 bằng AST. Không gọi COMPLETE.
- Chưa hoàn thiện trình dựng kéo thả nhiều track, J/L-Cut, các hạng mục nâng cao khác từ R7 COMPLETE; bản này tập trung lỗi UI. Chưa xác minh nguyên nhân duy nhất Node cũ trống. Không dùng mock để tuyên bố GUI hoạt động. Không tích hợp thư viện Github mới.
- Tiêu chuẩn Python 3.12 x64, PySide6 hiện tại. Không chuyển hoặc sửa môi trường đang chạy.
