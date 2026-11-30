# Telegram Local Bot API — gửi kịch bản
- /scriptfile PROJECT_ID xuất toàn bộ nội dung Scene đã lưu từ snapshot SQLite chỉ đọc, không giả trạng thái duyệt.
- Tối đa 8 MB và 10.000 Scene cho kịch bản; gửi file MD qua sendDocument local file URI, không nén/cắt nội dung.
- Hàng đợi riêng, SHA-256, claim trước gửi; mất ACK -> UNKNOWN; kiểm tra allowlist trước gửi.
- Không cho nhập đường dẫn tùy ý. Không gửi phim chưa có cổng xuất phù hợp, không auto chạy job REFUSED.
- Chưa nghiệm thu Local Bot API thật, chưa chạy Windows. Không phải CP07 COMPLETE.
