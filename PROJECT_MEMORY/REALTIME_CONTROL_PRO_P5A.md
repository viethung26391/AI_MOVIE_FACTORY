# P5A — SMART UPDATE / VERSION REGISTRY

## Phạm vi và quyết định
HUNGPV CONTROL CENTER PRO là Tool độc lập. P5A xây registry phiên bản source có kiểm chứng trước khi gắn với launcher và checkpoint của AI MOVIE FACTORY. Không thay source đang chạy, không thay database phim, không dừng/mở tiến trình, không merge main. P5A chưa phải auto updater hoàn chỉnh.

## Đã có
- tools/release_slots.py: kiểm tra SHA-256 manifest do người dùng duyệt, kiểm tra SHA-256 từng file, giới hạn file/dung lượng, từ chối đường dẫn không hợp lệ, symlink/reparse point ở các thành phần đã kiểm tra.
- Sao chép đúng file khai báo trong manifest vào thư mục phiên bản riêng, xác minh bản sao trước khi đổi tên. File runtime không nằm trong manifest không được sao chép.
- SQLite WAL, synchronous FULL, BEGIN IMMEDIATE cho thay đổi con trỏ active/previous/pending và event journal. Giữ phiên bản trước; select chỉ tạo pending, confirm là quyết định local riêng, không phải bằng chứng startup PASS.
- Pending tồn tại qua lần mở lại SQLite; abort bỏ pending; rollback chuyển con trỏ về phiên bản trước đã kiểm tra hash. Không rollback dữ liệu phim.
- Bổ sung suite P5A vào danh sách self-test P4. Tích hợp này chưa chạy lại.
- Chưa nối journal P5A với outbox báo cáo GitHub #3; cần làm bridge trước khi vận hành. Chưa expose thao tác activate/rollback từ xa.

## Evidence kiểm thử thực tế trong phiên này
Linux Python 3.13.5, unittest discover -s tests -v: 8/8 PASS (0.288s), compileall tools tests PASS. Dùng thư mục tạm, không dùng repo thật hoặc source Windows. Git blob SHA đã kiểm tra bằng git hash-object rồi đọc lại từ GitHub:
- tools/release_slots.py cb175afe483c13f38df4d3bdcdca6a0be60f2767
- tests/test_release_slots.py 7803f2ea479353e5ab6a364263a7235099b748e9
8 test: select/confirm/rollback; mở lại DB có pending; file bị sửa; duyệt sai hash; expected active/pending guard; không có previous; bỏ qua runtime ngoài manifest; previous sai hash.
Chưa kiểm thử Windows, mất điện thật, full regression P1–P5, chạy ứng dụng hay gateway thật. Không suy diễn power-loss guarantee từ SQLite reopen. Các kết quả lịch sử P1–P4 chưa được tái kiểm chứng ở phiên này.

## Cổng bắt buộc P5B/P5C
- Publish release đáng tin cậy, pin commit và manifest do user duyệt; không chạy code chưa duyệt chỉ vì SHA trùng.
- Xác định layout versioned source, dependency/venv tương thích, tách runtime data và source, kiểm định đủ file; bảo vệ ACL, toàn bộ ancestor reparse/junction, concurrent local tampering và file không thuộc manifest ở slot đã có; không chạy slot bị sửa.
- Shared maintenance lock với PowerShell hiện có và launcher, đóng admission, drain tất cả worker, checkpoint, reconcile UNKNOWN remote jobs; chỉ đóng app khi xác nhận an toàn. Không kill gateway đang dùng.
- Backup source hiện tại và dữ liệu theo migration policy, kiểm tra khôi phục; cơ chế launcher version-aware, health check thực, commit/abort/rollback khi fail; không rollback DB qua live writes.
- Bridge durable event ID/receipt giữa journal P5 và P2 outbox; report mọi trạng thái kể cả lỗi/khôi phục. Xử lý orphan staging và thử power loss Windows.
- Chưa có installer độc lập hoặc Work trigger. Giữ PR #2 draft; Telegram backlog issue #4.
