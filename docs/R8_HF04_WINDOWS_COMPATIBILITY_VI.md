# R8 HOTFIX04 — WINDOWS COMPATIBILITY PREVIEW

**Baseline bắt buộc:** R8 HOTFIX03 PRODUCTION RELIABILITY PREVIEW nguyên bản. Workflow V7.3.2 giữ nguyên, không cần cập nhật GPT Project lần nữa. Python 3.12 x64, Muse-only.

## Phạm vi sửa
- R8 GUI smoke: dùng cooperative wait, pump Qt events + nhường GIL cho worker; giữ nguyên timeout 25s và các assert tạo/duyệt/tái sử dụng Master; chẩn đoán số job, trạng thái và lỗi nếu timeout. Kết quả trên máy người dùng với cách chờ tương đương đã đạt; bản đóng gói vẫn cần chạy lại.
- Canvas: giữ mọi yêu cầu refresh bị hoãn (kể cả refresh thường), xử lý trước thumbnail/reuse tại tick an toàn. Không bỏ guard thao tác chuột, không sửa logic gửi job/duyệt hay thay ưu tiên Plan. Smoke test hoàn tất double-click bằng release, chờ điều kiện thực tế thay vì giả định 100ms đủ, xác minh cả Node và inspector có đúng Job ID + trạng thái UNKNOWN/running; thêm test refresh bị hoãn khi action_busy, giữ Node/selection, đúng một lượt submit. Đây là sửa có căn cứ từ mã nguồn và log; nguyên nhân chính xác của lỗi Canvas trên Windows chưa được tái hiện trong môi trường đóng gói.
- UTF-8: đọc source bằng encoding UTF-8 trong test AST.
- Gateway test: kiểm tra chuỗi lệnh đúng theo hệ điều hành, gồm xác minh Python 3.12 x64 trước pip; giữ nguyên installer. Thêm hai test mô phỏng nhánh Windows (Python chuẩn và launcher fallback).
- Thêm test SQLite/Plan/graph cho UNKNOWN/running/completed; không gửi trùng. Đổi tên cửa sổ và thông báo smoke sang HF04. Không đổi DB schema, Gateway, Workflow hoặc Skill.

## Cập nhật và nghiệm thu trên Windows
1. Đóng Tool, sao lưu dữ liệu và giữ thư mục backup HF03. Không chạy nếu còn tác vụ đang sản xuất.
2. Giải nén SAFE UPDATE HF03 -> HF04, chạy UPDATE_WINDOWS.bat, chọn thư mục D:\10. AI_Film_Studio\01. Muse Video. Nếu hash lệch, dừng và gửi danh sách; không bypass.
3. Chạy RUN_TESTS_WINDOWS.bat. Mục tiêu 0 FAILED, mọi skip phải có lý do. Tổng test 183 (180 cũ + 3 mới).
4. Chạy RUN_R8_GUI_TEST_WINDOWS.bat và RUN_CANVAS3_GUI_TEST_WINDOWS.bat. Gửi kết quả; nếu timeout báo mới gồm DB action, node action, mouse/selection/pending state. Không tiêu quota Muse; dùng DB tạm.
5. Chỉ sau khi test đạt, START_WINDOWS.bat và nghiệm thu Muse thật trên phim ngắn. Cảnh báo Qt font/offscreen không phải lỗi nếu test kết thúc OK.

## Giới hạn
Linux Python 3.13.5, không có PySide6; 7 test skip (xem pytest -rs nếu cần chi tiết). Chưa chạy bản HF04 trên Windows hoặc Muse thật. Không tuyên bố đã sửa dứt điểm Canvas Windows trước UAT. Bản này chỉ xử lý 4 lỗi Windows đã báo, không bổ sung toàn bộ các hệ thống Hollywood chưa hoàn thiện.
