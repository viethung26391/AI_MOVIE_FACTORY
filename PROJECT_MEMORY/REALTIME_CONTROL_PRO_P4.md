# HUNGPV CONTROL CENTER PRO — P4 SMART REMOTE TASK ROUTER

## Quyết định kiến trúc
Control Center là Tool độc lập với AI MOVIE FACTORY, tiến tới quản lý nhiều Tool. P1–P4 đang phát triển trên nhánh riêng trong repo phim; chưa có repo riêng, bộ cài độc lập, service hay giao diện hoàn chỉnh. GPT + GitHub + Control Center cho phát triển phần mềm; không cần Claude/Codex, không thay đổi lựa chọn AI sản xuất phim. Telegram Delivery tiếp tục ở backlog issue #4.

## P4 đã thêm
- Task RUN_CONTROL_SELFTEST chỉ chạy 4 bộ unittest cố định thuộc bản Control Center cài tại máy, không chạy code/lệnh/tệp do comment chỉ định và không chạy trên thư mục source sản xuất --root.
- Mặc định tắt; chủ máy phải khởi động Agent với --allow-self-tests sau khi tự rà soát bộ cài tin cậy. Task vẫn phải qua kiểm tra chủ repository, Agent ID, UUID, hạn dùng và chống trùng của P2.
- Sao chép tập file cố định sang thư mục tạm; Python isolated mode, HOME/APPDATA tạm, loại biến môi trường bí mật thông thường, timeout 120 giây. Không phải sandbox bảo mật hệ điều hành; chỉ dành cho code bản cài đã tin cậy.
- Chỉ gửi tổng số test, lỗi, skipped, PASS/FAIL; không gửi raw stdout/stderr. Không giả lập PASS khi không có test hoặc có skipped.
- Agent ghi RECEIVED/RUNNING/BLOCKED/PASS/FAIL; không thực thi khi không xác nhận báo cáo RUNNING đã tới GitHub hoặc task hết hạn trước khi thực thi. Khi mất mạng lưu sự kiện vào SQLite để gửi bù. Không tự thực hiện lại task UNKNOWN.
- Các task chẩn đoán P2/P3 tiếp tục dùng chung cơ chế báo cáo trước thực thi.

## Evidence
- 6/6 test_remote_tasks.py PASS, compileall cho 2 file P4 PASS trên Linux Python 3.13.5; có test subprocess thật với bộ unittest giả lập và kiểm thử receipt, timeout, missing file, quyền local.
- Git blob SHA của file lõi đã kiểm thử: d021be7e9c47b8b7d86792add2f04a8bb99623a9.
- Git blob SHA của file test đã kiểm thử: d2319c0095879e65a437c771c3e54b13b9219c67.
- 3 test tích hợp thêm vào test_sync_agent.py chưa chạy ở lần này. Chưa chạy cả 4 suite thật qua RUN_CONTROL_SELFTEST, chưa nghiệm thu Python 3.12 Windows, GitHub live, hoặc điện thoại.

## Việc tiếp theo
P5: kế hoạch update đã duyệt, lock và shutdown handshake thực tế, backup nguồn và journal giao dịch khôi phục được, rollback, restart/resume; không kill Tool đang chạy. Tách lifecycle Control Center khỏi production.
P6: giao diện PySide6 tiếng Việt hiển thị nhật ký + trạng thái gửi báo cáo, cấu hình quyền tại máy.
P7: kiểm chứng cơ chế kích hoạt GPT khả dụng, không khẳng định issue comment chèn được vào chat thường.
P8/P9: bootstrap/bộ cài độc lập, chạy thử qua điện thoại, nghiệm thu Windows. Không tự triển khai bản chưa kiểm thử vào production, không merge main.
