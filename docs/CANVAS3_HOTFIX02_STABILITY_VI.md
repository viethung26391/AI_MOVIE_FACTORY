# R7 CANVAS 3.0 HOTFIX02 — CANVAS STABILITY (Preview)

Baseline: CANVAS 3.0 HOTFIX01 SMART ASSET REUSE. Không thay Python 3.12 x64, Muse2API, Workflow V7 Asset Reuse, dữ liệu sản xuất hoặc thiết lập.

## Sửa lỗi nghi vấn treo/thoát khi mở Canvas
- Không gọi `asset_reuse.sync` trong refresh. Một worker đọc SQLite riêng (mode=ro, query_only; không gọi constructor Store có migration/recovery), xác minh file/hash/ảnh và tạo bản sao lưu trước khi đề xuất liên kết.
- Một writer trên UI kiểm tra lại owner, Asset ID, slot, job và dấu vết file trước giao dịch ngắn. Không ghi đè slot khóa; không tạo job Muse. Native vẫn kiểm SHA-256 thật khi chuẩn bị reference. Có thể chờ vài giây để trạng thái chuyển sang đã khóa.
- Quét nền khi Canvas hiển thị, giới hạn một lượt, debounce 2s, dữ liệu không đổi kiểm tra nhẹ sau 30s; cache lần kiểm tra ảnh không hợp lệ, làm mới thủ công cho phép thử lại.
- Không rebuild QGraphicsScene nếu topology không đổi; tránh làm mới trong menu/modal, kéo chuột, thao tác đang chạy. Deferred click/double-click/menu để không hủy item đang xử lý sự kiện. Chỉ dựng danh sách khi ở Storyboard/Thư viện. Giữ bố cục/zoom.
- Hai worker giải mã thumbnail bằng Pillow, tối đa 8 yêu cầu tồn đọng, ảnh xem trước 600x450, giới hạn 40 triệu pixel; QPixmap chỉ tạo trên UI. Không thay đổi ảnh gốc. Ảnh rất lớn/hỏng có thể không hiện thumbnail, nhưng dữ liệu vẫn nguyên.
- Tự ghi sự kiện an toàn và faulthandler cục bộ; watchdog dump stack khi UI không phản hồi 30s (chỉ quan sát, không tự kill).

## Kiểm tra Windows
1. Đóng Studio, chờ job Muse kết thúc, chạy SAFE UPDATE.
2. Chạy RUN_STARTUP_GUI_TEST_WINDOWS.bat và RUN_CANVAS_HF02_GUI_TEST_WINDOWS.bat. Bài test GUI dùng DB/ảnh tạm, không HTTP/Muse. Chạy RUN_CANVAS3_GUI_TEST_WINDOWS.bat nếu muốn nghiệm thu nút sản xuất mô phỏng.
3. START_WINDOWS.bat, mở dự án thật, chờ trạng thái Master cập nhật; không bấm tạo lại CHAR/LOC. Kiểm tra Canvas, Storyboard, Thư viện, zoom, nút sản xuất.
4. Nếu vẫn treo, mở bằng START_CANVAS_SAFE_WINDOWS.bat để cô lập phần quét nền, thumbnail và refresh định kỳ Canvas; không dùng chế độ này để sản xuất. Có thể kiểm tra Cài đặt và xuất ZIP chẩn đoán. Sau đó dùng START_WINDOWS.bat để trở lại bình thường.
5. Nhật ký tại thư mục data `diagnostics/canvas_crash.log` và `diagnostics/canvas_events.jsonl`. Với home mặc định: `%USERPROFILE%\Documents\HungPV_AI_Movie_Studio_R1\diagnostics`. Gửi ZIP chẩn đoán an toàn trong Cài đặt (có canvas_events.json), hoặc gửi crash log sau khi kiểm tra/che đường dẫn và nội dung riêng tư. Không gửi cookie/key/proxy. Crash log thô không tự xuất vào ZIP.

## Giới hạn
Chưa có crash dump của lần lỗi trên máy người dùng nên chưa xác định được nguyên nhân native chính xác. Kiểm thử offline không đồng nghĩa nghiệm thu GUI thực tế. Các thao tác xác minh chủ động (duyệt, xuất request, submit, dialog kỹ thuật) vẫn sử dụng cơ chế kiểm tra đầy đủ hiện có. Không chuyển mọi truy vấn hoặc màn hình cũ sang worker. Không đổi Workflow, không khắc phục các hạng mục ngoài phạm vi stability.
