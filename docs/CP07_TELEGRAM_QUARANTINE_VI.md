# Nhận file Telegram Local Bot API (working commit)
Tham chiếu https://core.telegram.org/bots/api#using-a-local-bot-api-server
- getFile trả đường dẫn tuyệt đối khi chạy server local đúng chế độ. Bật tùy chọn --local-file-root chỉ tới cache chuyên dụng, không phải ổ đĩa hoặc HOME chung.
- Giới hạn intake do Tool đặt 2.000.000.000 byte/file; kiểm tra dung lượng ổ đĩa, file_id, file_unique_id, kích thước, path containment, hash SHA-256.
- Lưu payload.bin nguyên byte và manifest vào telegram/quarantine/<bot_id>/<update_id>; tên file gốc chỉ là metadata. Không giải nén, chạy script hoặc tự ghi đè project.
- Chỉ nhận file của allowlist; FILE_CLAIMED bị gián đoạn -> FILE_REVIEW_REQUIRED; không tự import hoặc resend. File tồn tại cần đối soát.
- Chưa tích hợp phân loại AI, import nghiệp vụ, gửi file lớn, Mini App, cài server, live test. Cache phải thuộc dịch vụ tin cậy; cần kiểm thử Windows ACL, quota tổng và recovery trước sản xuất.
