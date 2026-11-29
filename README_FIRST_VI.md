# HUNGPV AI FACTORY — R8 HF09 REGRESSION & STABILITY PREVIEW
Ngày 25/11/2026. Bản sửa lỗi sau Windows UAT HF08; không thêm tính năng sản xuất mới.

## Cập nhật trên máy đang dùng HF08
1. Chờ mọi Job Studio hoàn tất, đóng Studio. Sao lưu DB, cấu hình và media cục bộ; không gửi secrets. Không cần dừng Muse2API hoặc service GPT2API đang chạy bình thường vì không sửa chúng.
2. Giải nén SAFE UPDATE HF08→HF09 vào thư mục riêng. Chạy CHECK_BASELINE.bat, nhập thư mục chứa launch.py: `D:\10. AI_Film_Studio\01. Muse Video` nếu vẫn là thư mục hiện tại. Nếu hash sai, dừng; xuất baseline nguồn thực tế để đối chiếu, không bypass.
3. Chạy UPDATE_STUDIO.bat, nhập đường dẫn và xác nhận UPDATE. Giữ LOCAL_BACKUPS/HF08_... cùng journal.json. Không giải nén Full Source đè lên bản đang chạy.
4. Trong thư mục Studio, chạy RUN_TESTS_WINDOWS.bat. Gửi **toàn bộ log** nếu còn bất kỳ FAIL hoặc lỗi setup/cleanup. Có 11 trường hợp test HF09 bổ sung, do đó dự kiến 196 test nếu collection giống HF08 (185 + 11); số thực tế có thể khác do môi trường/skip. Không coi skip là PASS.
5. Chạy RUN_R8_GUI_TEST_WINDOWS.bat, sau đó RUN_STARTUP_GUI_TEST_WINDOWS.bat. Kết quả R8 cần có `R8 HF09 GUI SMOKE OK` và exit code 0; startup cần `STARTUP GUI SMOKE OK`. Các bài kiểm thử dùng DB tạm và Fake Muse, không gọi AI thật.
6. Chỉ sau khi hồi quy đạt, mở START_WINDOWS.bat, kiểm tra tab 06 GPT2API, thử kết nối/đăng nhập và một REQUEST văn bản. Giữ quyền duyệt Master/phim. Nếu chưa cài môi trường gateway nhúng từ HF08, lúc đó mới chạy SETUP_GPT2API_WINDOWS.bat một lần; nếu đã cài không cần cài lại. Không tự reset token/key, không gọi lại Job UNKNOWN.

## Sửa lỗi cụ thể
- 48 test bị chặn bởi assert 13 repo trong khi V7.5 chứa 14. Kiểm thử dùng danh sách repo kỳ vọng độc lập, kiểm trùng, URL, roles và entrypoints. Không xóa nguồn, không bỏ bài test.
- 4 test thiếu professional_master_prompts cho Mai. Offline demo có đúng 2 role sheet nhân vật và 2 role bối cảnh khi REQUEST yêu cầu GPT_SHEETS_V2; Prompt là fixture viết tay, không phải GPT thực tế, không đi vào sản xuất. Không sửa validator, không tự thêm prompt vào ZIP sản xuất thiếu dữ liệu.
- F0 cho người có thoại là yêu cầu HF07: fixture cung cấp F0 mục tiêu/range hợp lệ khi policy CHARACTER_DESIGN_PLAN_V1 có mặt, theo preference nếu có. Không thay voice lock, không tuyên bố điều khiển hoặc đo Hz Muse.
- Router 14 + 8: kiểm thử xác nhận hai tập repo cụ thể, giữ nguyên LINK_ONLY và cấm TTS.
- R8 GUI seed Store dùng contextlib.closing để đóng DB kể cả khi import thất bại; tắt timer GPT/Gateway trong smoke, không tự kết nối. Sửa thông báo kết quả GUI đúng 6 tab.
- 11 trường hợp test mới kiểm metadata bắt buộc, F0 preference, import VI/EN/none, tương thích fixture REQUEST lịch sử, đóng DB trước xóa file.

## Phạm vi và giới hạn
Runtime validator, Muse2API 1.6.12, GPT2API HF03 managed service, Local API Keys, Workflow V7.5 (schema 3.0/runtime 7.0), database schema, engine sản xuất giữ nguyên byte. Chỉ đổi title/status Studio trong UI. Đã kiểm tra hash, syntax AST, logic helper mới, updater trên bản sao nguồn. Không thực thi mã kế thừa từ ZIP/repo ở môi trường ChatGPT. Chưa chạy full pytest/Qt/Python 3.12 trên Windows; không cam kết 53 lỗi biến mất hoặc không phát sinh lỗi khác sau khi bỏ chặn setup. Chưa nghiệm thu DPAPI, GPT managed service, Muse thật hoặc sản xuất phim hoàn chỉnh. HF09 là Preview cho đến khi có log nghiệm thu.

## Rollback
Đóng Studio; chọn ROLLBACK_STUDIO_SOURCE.bat và nhập thư mục LOCAL_BACKUPS/HF08_... của update này; xác nhận ROLLBACK. Updater kiểm hash trước khi ghi hoặc rollback, từ chối file có sửa đổi ngoài dự kiến; không xóa file ngoài manifest. Rollback chỉ source, không rollback DB/media/API keys/gateway. Giữ bản sao DB riêng.

## Full Source
Dùng để lưu trữ hoặc cài riêng; không ghi đè Tool đang chạy. Khi cài mới đọc README_HF08_VI.md (lịch sử, hướng dẫn Gateway vẫn áp dụng) và mục Full Source. Muse source là snapshot đã lọc từ máy, không phải toàn bộ repository upstream. GPT2API có bản độc lập và bản nhúng cùng runtime; không chạy đồng thời hai phiên dùng chung database. Không đưa .env, DPAPI, token OAuth, cookie, profile, proxy hoặc dữ liệu tài khoản vào ZIP.
