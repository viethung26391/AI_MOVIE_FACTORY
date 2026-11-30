# Telegram — API đọc dữ liệu dự án
Bổ sung cho commit nền f6ca399, chưa phải đợt bàn giao 1/6.
- StudioReader đọc SQLite mode=ro + query_only, chỉ DB được cấu hình rõ ràng dưới HOME, không khởi tạo Store, không chạy sửa/migration.
- /projects: 20 dự án mới nhất; /progress PROJECT_ID: số Scene, số Shot theo trạng thái, media job theo trạng thái; /script PROJECT_ID: nội dung Scene đã lưu, giới hạn tin nhắn.
- Không công nhận trạng thái DB là heartbeat live; không xác minh duyệt, không ghi vào project.
- Lệnh chưa nhận diện hoặc file vẫn nằm trong inbox REVIEW_REQUIRED. Chưa có lệnh chạy sản xuất hoặc tải file.
- --studio-db là đường dẫn DB thật do cấu hình cung cấp; không đoán DB hoặc mở DB ngoài HOME.
- Outbox kiểm tra allowlist trước khi gửi, hủy gửi nếu thu hồi quyền. Không auto retry UNKNOWN.
- API StudioReader có thể sử dụng cho UI riêng. Không sửa UI.
- Chưa chạy test Windows. Chưa cài local Bot API server, chưa có Bot Token/allowlist của người dùng trong phiên này.
