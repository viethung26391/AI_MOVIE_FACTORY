# CHANGELOG — HUNGPV AI MOVIE STUDIO R3

**24/11/2026** — Preview tích hợp Muse2API auto installer và multi-account proxy.

1. Chuyển fork REST adapter từ `www222fff/muse2api` sang `czg86389-hub/muse2api` v1.6.12.
2. Tạo `app/muse2api_manager.py`: bộ cài không cần Git, tải snapshot release theo tag, kiểm tra file ZIP, tạo venv và pip, key địa phương, chạy/dừng tiến trình riêng, loopback-only.
3. Cài một lần có hỏi xác nhận; không ghi đè khi có source. Không tự động update hoặc chuyển key qua ZIP.
4. Quản lý account pool tối đa 20 tài khoản trong Tab 06, test phiên, cấu hình proxy HTTP/SOCKS5/SOCKS5h theo account, test bản nháp và lưu.
5. Concurrency cấu hình 1–8 qua .env, mặc định 2; tool không tự gửi 20 video đồng thời.
6. Cập nhật ảnh async `/v1/images/tasks`, video tham chiếu đa ảnh bằng `images` từ tài liệu fork, local media URL, API admin/status.
7. Giữ R2 ZIP v1.0, Gemini, SQLite, Gate A/B/C, FFmpeg, 10 Tab và bảo vệ chống job trùng.
8. Cập nhật workflow ChatGPT Web V3.8 — không đưa tài khoản/proxy/cookie vào REQUEST/RESULT.ZIP.
9. 18 bài kiểm thử offline đạt; GUI Windows, gateway chạy thật và Muse thật **chưa được nghiệm thu**.

10. Thêm nhập proxy hàng loạt bằng CSV có kiểm tra Account ID, chống trùng và test proxy từng tài khoản trước khi lưu.
