# R8 ONE CLICK FULL FILM — PREVIEW

## Sử dụng
1. Cập nhật từ đúng R7 Canvas 3.0 HOTFIX04; đóng Tool trước khi chạy UPDATE_WINDOWS.bat. Chạy RUN_R8_GUI_TEST_WINDOWS.bat (DB tạm, Muse giả), sau đó START_WINDOWS.bat.
2. DỰ ÁN: giữ nguyên luồng REQUEST → ChatGPT Project Workflow V7.2 → nhập PRODUCTION_PACKAGE. Nhập sẽ kiểm tra và áp dụng sau xác nhận. Không đổi schema/revision.
3. MASTER: chọn phạm vi, tạo phần thiếu, xem và duyệt ảnh. Chỉ người dùng duyệt Master. Tạo lại ảnh chưa khóa theo yêu cầu. Master đã khóa được bảo vệ, không tự thay đổi.
4. SẢN XUẤT: chọn một tập hoặc toàn bộ phim, bấm Tạo full film. Canvas chỉ hiển thị/chọn. Tool chạy ở luồng nền, tự kiểm tra A/B/C, tạo ảnh phụ, khóa reference kỹ thuật, tạo video, QC thoại, dựng cảnh, ghép MP4 từng tập, xuất SRT theo cài đặt và dữ liệu ASR đã đo. Không duyệt nghệ thuật tự động. Nút Tạm dừng ngừng gửi mới sau thao tác hiện tại; Tiếp tục khôi phục phiên, không tự gửi paid job sau khi mở lại Tool.
5. PHIM HOÀN CHỈNH: xem/nghe MP4, mở thư mục, duyệt thành phẩm. Đường dẫn kết quả thuộc dữ liệu dự án r8/<project_id>/films; phim nhiều tập xuất từng MP4, không ghép toàn mùa thành một file. Nếu phụ đề chưa đủ dữ liệu, hiển thị cảnh báo và chặn duyệt.
6. CÀI ĐẶT: cấu hình Muse2API, xác nhận phiên thật và tùy chọn reference video, model Faster Whisper local, FFmpeg/FFprobe trong PATH. Xác nhận Muse có thể phải thực hiện lại khi mở Tool; key không ghi vào checkpoint. Chức năng kỹ thuật cũ nằm ở khu nâng cao, không cần dùng trong luồng bình thường.

## An toàn và giới hạn
- Python Windows 3.12 x64; giữ Workflow V7.2, schema 3.0 / workflow_version 7.0. Updater chỉ thay source, không xóa dữ liệu, profile, gateway, DB hay venv.
- Kiểm tra định dạng ảnh từ bytes; chuẩn hóa bản gửi Muse, giữ nguyên master và SHA-256 của bản gốc. Không tự thay ảnh đã khóa hoặc video đã duyệt. Lỗi HF04 xác nhận xảy ra local trước HTTP (chính xác chuỗi lỗi, không có provider ID) được phân loại lại; trường hợp không chắc chắn thì dừng ở job đó và tránh gửi trùng.
- Mỗi tài nguyên tối đa 3 lượt gửi lịch sử; phiên có ngân sách giới hạn. Job có ID được đối chiếu bằng API hiện có. Gateway AUTO_POOL, không tự quản lý login hay chuyển proxy. Lỗi không khôi phục được, quota, xác thực, phụ thuộc thiếu hoặc job mơ hồ có thể chặn hoàn thành; không giả lập kết quả. Dừng an toàn khi vượt giới hạn.
- QC kỹ thuật xác minh định dạng, hash, duration, reference và lời thoại bằng ASR. Không thay thế xem xét diễn xuất, hình ảnh, âm thanh nghệ thuật. Không tự sinh prompt sửa bằng GPT, không tự viết lại lời thoại đã khóa; retry kỹ thuật có giới hạn. Các sửa nội dung chuyên sâu vẫn thuộc luồng repair nâng cao.
- Phiên bản PREVIEW: kiểm thử offline trên Linux Python 3.13 và phân tích cú pháp Python 3.12. Muse và ASR được mô phỏng trong bài kiểm thử toàn dây chuyền, SQLite/ảnh/FFmpeg thật. GUI Windows, Muse2API thật và Faster Whisper thật chưa được nghiệm thu. Không chạy hàng loạt phim dài trước khi thử một tập ngắn.
