# Tiêu chuẩn Python 3.12 x64 — R7 PY312 HOTFIX

Tất cả thành phần Python của HungPV dùng 3.12 64-bit. Không tự chọn `py -3`. Không gỡ Python khác hay đổi PATH hệ thống. Quy định này thay thế dòng Python 3.12+ trong README cũ.

- Đóng Studio, chờ hết job và dừng gateway trước khi chuyển môi trường.
- Chạy SETUP_PY312_WINDOWS.bat để tạo .venv 3.12, cài core và Audio QC; nhập YES khi được hỏi.
- Chạy INSTALL_AUDIO_QC_WINDOWS.bat để tải model small và thử tải/giải mã CPU. Chọn thư mục model trong Tab 10.
- Chạy MIGRATE_MUSE2API_PY312_WINDOWS.bat cho gateway do Studio quản lý (dừng gateway trước). Chỉ thay venv gateway; giữ nguyên source, .env, cookies, proxy và database. Gateway ngoài Studio không tự can thiệp.
- START_WINDOWS.bat, BUILD_EXE_WINDOWS.bat, RUN_TESTS_WINDOWS.bat kiểm tra 3.12 trước khi chạy. EXE cũ không tự cập nhật; cần build lại nếu sử dụng EXE.
- Các môi trường cũ lưu dạng .venv_BEFORE_PY312_... (hoặc .venv_muse2api_BEFORE_PY312_...). Không xóa trước khi nghiệm thu. Nếu cài lỗi, tự khôi phục venv cũ; nếu máy tắt đột ngột, chạy RECOVER_PY312_WINDOWS.bat sau khi đóng Studio/gateway. Venv cũ phải được đưa về đúng đường dẫn ban đầu để chạy.
- Không tự chuyển các Tool HungPV khác. Tiêu chuẩn cho các bản tạo/cập nhật sau là Python 3.12 x64.
- Mã nguồn/bộ kiểm thử offline không chứng minh cài đặt Windows hoặc Muse thật đã thành công. Cần nghiệm thu trên máy: mở GUI, kiểm tra pool, tạo ảnh/video, kiểm tra thoại VI và EN-US.

Sau khi chuyển thành công, nếu cần quay lại môi trường cũ, chạy ROLLBACK_STUDIO_ENV_WINDOWS.bat và/hoặc ROLLBACK_GATEWAY_ENV_WINDOWS.bat (xác nhận đường dẫn backup). Nếu quay lại Python 3.15 thì phải rollback source hotfix bằng bộ rollback source đi kèm, vì launcher mới không cho chạy phiên bản khác 3.12. Không rollback database.
