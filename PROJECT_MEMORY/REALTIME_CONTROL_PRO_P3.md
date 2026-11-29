# P3 — GITHUB REALTIME SOURCE SYNC PRO

## Trạng thái
Đã triển khai bản ứng viên trên nhánh gpt/smart-auto-update-pro, PR #2. Không thay đổi main hay máy Windows. P3 bổ sung cho P2 và P1, không phải bộ cập nhật hoàn chỉnh.

## Chức năng
- So sánh HEAD của Git checkout tại máy với main trên repository private đã xác thực; phân biệt SOURCE_DIRTY, SYNCED, DIVERGED_OR_AHEAD_BEHIND.
- Agent tự kiểm tra theo chu kỳ đã cấu hình, lưu sự kiện SOURCE_SYNC_STATUS vào SQLite outbox khi trạng thái thay đổi; task SOURCE_SYNC_STATUS cho phép yêu cầu kiểm tra ngay. Không suy diễn ahead/behind cụ thể từ hai SHA khác nhau.
- Chế độ plan lập danh sách file và SHA-256, chỉ áp dụng cho checkout sạch có đúng một commit con trực tiếp của main hiện tại.
- Chế độ publish chỉ chạy với phê duyệt SHA-256 kế hoạch từ người dùng tại máy; tạo nhánh sync/windows-review/<commit>-<digest> bằng GitHub API, không push hoặc merge main. Kiểm tra tree SHA trùng với local commit, đối soát ref khi receipt không chắc chắn, không force push.
- Chỉ đưa file source text thuộc allowlist; chặn các path nghi ngờ chứa bí mật, binary, file xóa, symlink, file lớn và nội dung khớp mẫu bí mật. Đây là lọc theo heuristic, không bảo đảm phát hiện mọi bí mật; bắt buộc người dùng rà soát diff trước khi duyệt.
- Không đưa DB, phim, ảnh, cookie, credential, proxy hoặc cấu hình runtime lên GitHub.
- Ghi sự kiện bắt đầu, kết quả hoặc blocked vào journal để Agent chuyển báo cáo #3. Không tuyên bố báo cáo đã gửi nếu Agent chưa kết nối.

## Kiểm thử
8/8 test nguồn P3 PASS với Git repository cục bộ thật và GitHub API giả lập; Git blob SHA khớp hai file đã kiểm thử:
- tools/source_sync.py: 790b834fbc0b5720abc9dab9f2492018eed82edb
- tests/test_source_sync.py: f900ef48ecd089e60f3fcc77d2fa1237b9afa285
Đã thêm 2 test tích hợp P2/P3 (chưa chạy). Windows, API GitHub thực và toàn bộ regression chưa nghiệm thu.

## Thử nghiệm sau khi chuẩn bị môi trường riêng
SOURCE_SYNC_WINDOWS.bat status --root "<Git checkout đã được người dùng chọn>"
SOURCE_SYNC_WINDOWS.bat plan --root "<Git checkout đã được người dùng chọn>"
SOURCE_SYNC_WINDOWS.bat publish --root "<Git checkout đã được người dùng chọn>" --approve-sha256 "<SHA-256 kế hoạch sau khi xem diff>"
Không yêu cầu chạy các lệnh này khi đang cập nhật production.

## Việc tiếp theo
- Tích hợp P1 tải bản phát hành đã duyệt và P3 thành luồng version/release độc lập.
- Đối chiếu checkout thực tế với runtime trên Windows (không mặc định hai thư mục giống nhau).
- Tự động upload có kiểm soát sau khi có cấu hình phạm vi và cơ chế xét duyệt an toàn; hỗ trợ nhiều commit, phát hiện xung đột thật, không ghi đè.
- Bootstrap một lần, xác thực GitHub CLI quyền tối thiểu, giám sát GUI, log delivery, kiểm thử Windows.
- Task Router cho kiểm thử và cập nhật đã duyệt, backup/rollback/khôi phục sau mất điện, safe shutdown toàn bộ worker và gateway.
- ChatGPT Work/event trigger chỉ tích hợp khi kiểm tra tính khả dụng thực tế. Không cam kết tự chèn báo cáo vào chat thường.
- Telegram Delivery lưu riêng tại Issue #4, không triển khai trong P3.
