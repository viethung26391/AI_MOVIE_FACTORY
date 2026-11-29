# R7 CANVAS 3.0 HOTFIX01 — SMART ASSET REUSE
Baseline: R7 CANVAS3 DIRECT PREVIEW. Python 3.12 x64. Không đổi schema ZIP (3.0 / V7.0), Gateway hay môi trường Python.

- Khi mở Canvas, xuất REQUEST, duyệt Master hoặc chuẩn bị tạo Master, tự kiểm tra Slot còn trống của CHAR/LOC cùng project. Chỉ liên kết ảnh có owner APPROVED, asset APPROVED, đường dẫn Master trùng bản ghi, SHA-256 đúng và ảnh đọc được. Không dựng attempt giả, không gọi Muse, không thay ảnh đã khóa, không đổi project revision vì chỉ phục hồi liên kết.
- Không tự liên kết nếu Slot có dependency, job chưa kết thúc (kể cả UNKNOWN), có khóa khác hoặc ảnh thiếu/hỏng. Hiện lý do chờ; không tự tạo lại ảnh đã duyệt. Candidate cũ vẫn giữ nguyên. Master không đăng ký trong asset_library cần người dùng xác nhận ảnh thật để đăng ký/duyệt.
- Một ảnh vật lý dùng nhiều Slot logic theo request; Canvas gộp Slot Master vào Node CHAR/LOC, giữ riêng storyboard/keyframe. Mỗi tập dùng đúng request và dependency. Không thay ID của Scene/Shot/Asset.
- REQUEST V7 xuất shared_resource_inventory và locked_assets; kết quả mới chặn khai báo trùng tên chính xác đã chuẩn hóa của CHAR/LOC cũ nếu không có existing_id. Không tự gộp owner khác ID; chưa có matching ngữ nghĩa hoặc quản lý nhiều biến thể Master cùng owner.
- Trước lần tự liên kết đầu tiên, sao lưu SQLite nhất quán tại data-home/backups/before_master_reuse/<project_id>.sqlite3 (backup chứa toàn DB, không gửi ra ngoài). Sửa link runtime có audit event MASTER_REUSED. Rollback source không tự phục hồi DB; backup DB chỉ dùng sau khi sao lưu dữ liệu mới và kiểm tra với người dùng.

## Nghiệm thu Windows
1. Đóng Studio và hoàn thành job đang chạy. Chạy UPDATE_WINDOWS.bat; nếu baseline lệch không ghi đè thủ công.
2. Chạy RUN_STARTUP_GUI_TEST_WINDOWS.bat và RUN_CANVAS3_GUI_TEST_WINDOWS.bat (dữ liệu tạm).
3. Chạy START_WINDOWS.bat. Mở dự án cũ có ảnh Master đã duyệt. Kiểm tra Node CHAR/LOC và trạng thái đã khóa; mở Shot, kiểm tra không còn Node Master trùng. Không bấm tạo Master nếu đã duyệt.
4. Nếu còn chờ, xem job đang chạy, đường dẫn và SHA-256. Không tự đổi khóa hoặc xóa lịch sử. Xuất ZIP chẩn đoán nếu cần.
5. Khi xuất REQUEST mới cho tập tiếp theo, cập nhật Project Instructions và các file Workflow. Kiểm tra gói GPT không có image job Master đã có. Không cần tạo lại phim cũ hoặc nhập lại proposal đã áp dụng.
6. Test Muse thật một storyboard/keyframe mới: kiểm tra đường dẫn reference trùng Master hiện có. Chưa nghiệm thu Muse thật/GUI Windows tại môi trường xây dựng gói này.
