# MEGA10 B1 — Chuyển giao UI / UX
## Nền và quyết định
- Baseline đang triển khai: main 7666881 (Batch A). Nhánh ứng viên B1 chưa cài, chưa nghiệm thu Windows.
- Không tạo router, gateway hoặc UI engine trùng. Giữ full input hiện có, toàn bộ 9 Production Mode và các khóa owner/checkpoint.
- Live Monitor: source đã dùng stretch cột, minimum section 80, ưu tiên tỷ lệ 7:3 cho bảng tác vụ; cần kiểm tra thực tế ở kích thước màn hình khác nhau. Giữ chi tiết job, account pool, GPT, Muse và mọi route cũ.
- Phiên bản: app/release_identity.py tập trung nhãn candidate và Git HEAD nguồn (không phải chứng minh binary); nếu không có nguồn/commit xác minh, hiển thị SOURCE UNVERIFIED.
- Claude/Gemini: phân biệt key đã lưu, health lịch sử, quyền gửi hiện hành. Claude DIALOGUE ONLY nhưng ngân sách duyệt 0, Gemini CHAT/TEXT ONLY, API trực tiếp khóa. Nút probe phí bị khóa. Flow chưa có connector tự động đã xác minh, không phát sinh video/ảnh. Không hiển thị quota/credit chính thức khi chưa có bằng chứng.
- Dự án mới chọn mode có Claude/Gemini vẫn giữ nguyên mode, placeholder NOT_CONFIGURED, dùng AI khác được phép. Owner cũ không tự đổi. Có thể vẫn cần cấu hình đúng owner cũ.
- Native: hiển thị mã ARTIFACT_EXPECTED_FILE_NOT_FOUND, ranh giới gửi, quyền retry, bằng chứng review đã bảo toàn; tuyệt đối không đồng nhất UNKNOWN với PASS.
## Chưa chốt / chưa hoàn thành
- Chưa có redesign HUNGPV UI KIT hoàn chỉnh, dashboard cost/credit chính thức, live connector Gemini/Flow, dialog duyệt ngân sách Claude.
- Kiểm tra visual trên Windows, độ rộng/scroll và dark/light theme; không tạo chức năng trùng.
- Đối chiếu từng route và source commit thực tế trước sửa. Không triển khai bản demo thành production.
## Nghiệm thu
- VerifyOnly trong worktree biệt lập; full regression trước cài. Kiểm tra thủ công trên Windows sau khi được phép cài. Không tự gửi AI để kiểm thử quyền/chi phí.
