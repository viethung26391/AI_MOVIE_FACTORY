# UAT — R3 Windows + Multi-Muse

Trước khi kết luận chạy được hãy tích vào từng mục:

- [ ] START_WINDOWS.bat cài PySide6 và mở GUI đúng 10 Tab trên Windows 10/11.
- [ ] Cài gateway không cần Git, mất mạng/giải nén lỗi không để lại source hỏng.
- [ ] Khởi động gateway `127.0.0.1:18610`, key đúng, Dashboard `/admin` hoạt động.
- [ ] Cài Chrome Extension đã kiểm tra nguồn, nhập một phiên Muse, thấy account trong pool.
- [ ] Proxy HTTP/SOCKS5 test đúng IP, timeout/auth sai không rò mạng trực tiếp.
- [ ] Account Muse #01 và #02 có IP khác nhau; gateway xử lý 2 job thật.
- [ ] Test 10–20 account, giới hạn song song 2 rồi tăng khi đạt, đo RAM/CPU/chờ.
- [ ] Muse ảnh thật qua async task tạo ảnh mới (không phải ảnh preview cũ).
- [ ] Muse video 5s/6s/8s/10s thật, nhận URL, tải MP4, đúng Shot ID.
- [ ] Reference ảnh thực sự được Muse sử dụng khi video; không đổi nhân vật/bối cảnh ngoài ý muốn.
- [ ] Lỗi submit timeout/UNKNOWN không tự gửi POST lại; xác định job gốc trước.
- [ ] Đồng bộ ChatGPT Web ZIP (request_id/revision), không ghi đè Gate đã duyệt.
- [ ] QC từng Shot, Gate A/B/C, dựng Scene, phụ đề VI/EN và dựng tập.
- [ ] Không xuất cookie/token/proxy password trong ZIP hoặc ZIP chẩn đoán.
- [ ] Đóng/mở Studio, backup SQLite, resume job, không xóa source data hiện hữu.
- [ ] Xác minh quy định nhà cung cấp/địa lý/tài khoản và quyền sử dụng nội dung.

Nếu bất kỳ bước nào chưa đạt, không xem R3 là bản sản xuất thật.
