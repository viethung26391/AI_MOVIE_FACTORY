# CP07 COMPLETE — thay đổi làm việc (chưa phải bàn giao 1/6)
Baseline 7aeb2cd4c172d205234a3d01120bcdedbab4b89a. Không đổi UI, Gateway, production hoặc cổng duyệt.
- cp07_supplemental_draft: tiếp nhận tài liệu bổ sung do người vận hành cung cấp, kiểm tra claim/checkpoint/status, project/marker, lưu nguyên byte và hash vào supplemental_review. Không giả receipt hoặc tiếp tục job REFUSED. Không chứng minh nguồn provider; cần đối soát tự động riêng.
- cp07_telegram_local: Local Bot API loopback, không fallback cloud, allowlist private user, inbox SQLite + offset atomic, outbox claim-before-send, UNKNOWN không tự gửi lại. /status và /help chỉ báo khả năng inbox; text/file metadata vào REVIEW_REQUIRED. Chưa tải file, chạy lệnh sản xuất, ASR, Mini App hoặc cài local server.
- Chạy module Telegram chỉ khi local server đã cài, bot token và allowlist đã thiết lập qua env. Không commit token. Không tự bật dịch vụ.
- Còn thiếu: Gateway read-only supplemental reconciliation, tích hợp review và mapping, phim thật A-Z, Telegram live + business command router, toàn bộ acceptance CP07. Bộ đếm 0/6.
- Kiểm thử mới: tests/test_cp07_telegram_local.py và tests/test_cp07_supplemental_draft.py. Chưa có kết quả Windows.
