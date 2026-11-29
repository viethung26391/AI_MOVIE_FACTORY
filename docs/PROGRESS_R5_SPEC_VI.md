# HUNGPV R5 — TIẾN ĐỘ CÔNG VIỆC (24/11/2026)

## Giao diện

- **Luôn nhìn thấy trên cả 10 Tab:** 2 thanh tiến độ: (a) tiến độ dự án theo số mốc phê duyệt/QC có thể kiểm chứng, (b) tác vụ đang chạy/chờ gần nhất, có tên công việc, Scene/Shot, Muse account, bước cụ thể.
- **Tab 01:** bảng công việc gồm Công việc, Đối tượng, Muse Account, Bước đang làm, Trạng thái, %, Đã xử lý / Tổng, Cập nhật. Tự làm mới mỗi 2 giây.
- **Tab 06:** bảng Muse2API Jobs có thêm **Tiến độ** và **Bước** cho từng job, lấy đúng bản ghi progress liên kết Job ID. Các tác vụ cùng project ghi riêng, không trộn dự án.

## Quy tắc % minh bạch

- **Tổng dự án:** phần trăm = (mốc được duyệt/QC) / (tổng mốc hiện có). Mốc gồm nhân vật đã duyệt, bối cảnh đã duyệt, Gate A/B/C của mỗi Scene và Shot QC_PASS. **Không phải % thời gian, không phải lời hứa phim đã hoàn tất.** Mẫu số có thể tăng nếu thêm Scene/Shot.
- **Import Production ZIP:** hiển thị N/M tệp được kiểm SHA-256; P/Q ảnh được xác thực; K/T file được trích xuất. % theo số hạng mục ở *từng bước*, có thể về 0 khi chuyển sang bước khác.
- **Dựng FFmpeg:** % theo số clip đã xử lý trong công đoạn chuẩn hóa/ghép. Không phán đoán số giây còn lại.
- **Tải MP4/ảnh:** % theo byte tải khi gateway gửi Content-Length; nếu không có thì hiển thị số KB nhận được và **không có %**.
- **Muse tạo ảnh/video:** chỉ hiển thị % nếu phản hồi Muse2API thực sự có `progress_percent`, `percent_complete` hoặc `percentage` hợp lệ. Nếu thiếu, hiển thị **Muse đang xử lý • chưa có % đo được**; tiếp tục poll và nhận file khi xong. Trạng thái API `completed` không đồng nghĩa file đã tải/QC PASS.
- **ChatGPT Web:** không có kết nối đo tiến độ live; tool ghi **Đã xuất REQUEST • Đang chờ Workflow trả ZIP**, không bịa %. Khi nhập được ZIP hợp lệ, đánh dấu giai đoạn chờ hoàn thành và theo dõi nhập file.
- **Cài Muse2API, đăng nhập qua Chrome:** công việc có bước/ trạng thái, chưa có % đo thực tế thì hiển thị không có %.

## Trạng thái

- QUEUED = Chờ đến lượt; RUNNING = Đang xử lý; WAITING_REMOTE = Muse đang xử lý;
- WAITING_APPROVAL = Chờ Workflow/người dùng; DONE = Hoàn thành;
- FAILED = Lỗi; INTERRUPTED = Cần kiểm tra lại; CANCELLED = Đã hủy.
- Không đặt 100% cho một Muse job chỉ vì gateway đã nhận Task ID.
- Khi ứng dụng mở lại: local RUNNING không được tự đổi thành DONE; chuyển INTERRUPTED, bảo lưu history. WAITING_REMOTE giữ để người dùng poll task ID đã có, không tự gửi lại.

## SQLite & an toàn

- Bảng mới `workflow_progress` lưu `work_id`, `project_id`, `category`, `item_id`, `label`, `stage`, `state`, `percent` có thể NULL, `done_units`, `total_units`, `account_id`, `detail`, timestamp.
- `work_id` của Muse job khớp `muse_jobs.id`; không truy ra lại từ nhãn tự do.
- Mật khẩu proxy, Muse cookies, API token không được đi vào progress table hoặc ZIP. Chuỗi lỗi có lọc các pattern credential phổ biến; vẫn không nên gửi log chứa bí mật dưới dạng rõ.
- Không dùng progress để tự phê duyệt Gate, tự tạo thêm job, hoặc tự quyết định retry.

## Giới hạn nghiệm thu

- Kiểm thử offline kiểm tra tính bền vững SQLite, % có mẫu số đo được, import ZIP, cập nhật progress và FFmpeg thật.
- UI PySide6 trên Windows/10–20 Muse thực tế chưa chạy được trong môi trường bàn giao. Phải UAT thực trên Windows, kiểm tra nhiều worker cùng lúc, trạng thái sau mất điện, gateway job đang chạy, FPS/CPU/RAM UI.
- Các tác vụ phụ như Gemini văn bản, kiểm tra Muse2API Gateway, kiểm tra phiên Muse và proxy, tải Account Pool cũng hiện tên bước đang chạy; nếu API không có tử/mẫu số thì không tự bịa phần trăm.
