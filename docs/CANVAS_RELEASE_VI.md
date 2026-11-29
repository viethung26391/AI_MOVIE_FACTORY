# HUNGPV AI MOVIE STUDIO — R7 CANVAS PREVIEW (2026-11-24)
Đây là bản nâng cấp có chức năng chạy thật trong mã nguồn, **không phải COMPLETE đã nghiệm thu**. Baseline dựng từ chính hai ZIP R7 Preview Full Source và R7 Python312 Safe Hotfix. Không có quyền đọc trực tiếp ổ D: của bạn; updater dừng nếu các file bị thay thế không khớp SHA. Không tự ghi đè chỉnh sửa Codex. Không cần chuyển lại Gateway/Python nếu đã dùng 3.12.

## Cài đặt
1. Đợi mọi job Muse hoàn tất, đóng Studio. Dừng Gateway qua Cài đặt nếu đang cần thay môi trường (bản này không đổi gateway/venv của nó). Không taskkill hàng loạt.
2. Giải nén SAFE UPDATE riêng, chạy UPDATE_WINDOWS.bat, chọn thư mục source `D:\10. AI_Film_Studio\01. Muse Video`. Backup nguồn bên cạnh thư mục; rollback source bằng ROLLBACK_WINDOWS.bat trong backup. Nếu sai hash, không bypass; gửi danh sách lỗi và file thực tế.
3. Chạy START_WINDOWS.bat. Trước khi mở DB hiện có lần đầu, Studio sao lưu SQLite vào data/backups/before_canvas. Không thay .env, tài khoản, profile, media. Layout lưu tệp riêng data/canvas_layout. Nếu rollback source không tự rollback DB; không mất dữ liệu phát sinh sau update.
4. Đóng Studio rồi chạy INSTALL_AUDIO_QC_WINDOWS.bat nếu cần. Pin faster-whisper==1.2.1, av==18.1.0, chạy pip check và smoke test decode CPU; model cũ dùng lại nếu đủ file. Nếu smoke test lỗi, không coi Audio QC sẵn sàng.
5. Cập nhật Project ChatGPT bằng bộ Workflow V7 CANVAS: dán Instructions mới, thay tài liệu nguồn cũ. Không dùng cùng lúc hai contract. Không cần tạo lại dự án cũ.
6. Nếu proposal EP01 đã STAGED: vào Dự án > Kịch bản & ZIP > chọn đúng đề xuất > Kiểm tra và áp dụng dữ liệu nháp. Xác nhận sửa nếu tất cả Scene EP01 và dự án chưa có Scene, không xung đột. Lưu JSON gốc và SHA tại packages/repair_history; ZIP gốc không sửa. Nếu đã nhập một đề xuất, đừng import lại cùng Request ID. Nếu có nhiều tập/mùa hoặc khóa trùng, gửi GPT sửa đúng contract; không tự bypass.

## Tính năng thực hiện trong bản này
- 4 tab chính: Dự án, Canvas, Dựng phim, Cài đặt. Các màn hình R7 cũ được lồng trong các tab chuyên sâu, không xóa tính năng. Canvas native QGraphicsScene/QGraphicsView có phân cấp Phim > Tập > Cảnh > Shot > tài nguyên, Node và liên kết từ DB, kéo thả, zoom, fit, auto-layout, lưu vị trí, lọc, danh sách, mở media bằng trình mặc định. Thẻ hình ảnh đọc thumbnail nhỏ, không tự mở nhiều Chrome. Chưa có trình phát video nhúng/thumbnail video tự tạo.
- Nút duyệt A/B thật, mở QC/chi tiết, tạo lô ảnh đủ điều kiện, gọi batch video sẵn có, bước tiếp theo dựa trên gate và trạng thái. Không tự duyệt hoặc tự gửi vô hạn; các xác nhận chi phí/driver vẫn giữ nguyên.
- Validation: kiểm tra project đang chọn, request, revision, episode, thời lượng V7 trước STAGED; sửa EP01 rất hẹp có opt-in. Bộ kiểm tra cũ SHA, logical refs, DAG, dialogue giữ nguyên. Không sửa ID đa nghĩa hoặc lỗi hash. Validation legacy schema 1/2 vẫn giữ hành vi cũ, không có dry-run toàn bộ database.
- Audio QC pin PyAV; ASR thêm word timestamps. Xuất SRT VI/EN nháp dựa trên transcript khớp và thời lượng clip render chuẩn, từ chối khi mismatch, render cũ/đã đổi hoặc không có dữ liệu. Cần xem lại trên final master; không tự burn-in, không tự dịch ngoài lời đã có. Mỗi ngôn ngữ xuất riêng.
- Dựng cảnh chuẩn ghi timing sidecar gắn SHA-256. Timeline nháp dạng bảng trim/reorder và mix các track nhạc/SFX với offset/volume, xuất MP4 riêng không tự áp dụng Gate C. Không phải NLE drag/drop nhiều track, chưa J/L-Cut tự động/chuyển cảnh nâng cao.
- Trích frame đầu/gần cuối từ video thật bằng FFmpeg trong QC, lưu theo hash; dùng làm bằng chứng, không tự gửi frame đó sang Muse.
- ZIP chẩn đoán theo ngày VN (giới hạn 10.000 event): version, status, nhóm lỗi 503/429/auth/proxy/PyAV, trạng thái port; không kèm raw logs, prompt, cookie, key. Chỉ khoanh vùng, không khẳng định nguyên nhân 503.
- FFmpeg giới hạn encoder threads 2 ở đường render chuẩn, ASR 4 threads/1 worker cũ; Canvas cache 180 thumbnail, tải theo cấp, không render media trong node. Chưa kiểm thử tải đồng thời trên máy thật.

## 18 hạng mục: phạm vi đã có / chưa đủ
| Hạng mục | Trạng thái |
|---|---|
| GitHub originals | Giữ downloader Markdown có license/commit cũ; chưa tải/kiểm chứng 20 repo trong môi trường này |
| Voice Lock | Hồ sơ giọng và prompt khóa thoại R7; chưa khóa giọng thực tế |
| Muse TTS | Chưa xác minh hỗ trợ, không tích hợp engine khác |
| Lip Sync | Duyệt thủ công, chưa có bộ đo khẩu hình |
| Auto Subtitle | SRT nháp từ ASR/timing render chuẩn, chưa final alignment |
| Prop Lock | Chưa có slot đạo cụ độc lập |
| Product Lock | Chưa có slot sản phẩm độc lập |
| Character Sheet | Master và logical slots/gallery R7 giữ nguyên; chưa editor đa góc nâng cao |
| Environment Sheet | Master và logical slots/gallery R7 giữ nguyên; chưa editor đa góc nâng cao |
| Timeline Editor | Trim/reorder/mix audio draft thực tế; chưa NLE kéo thả |
| J-Cut/L-Cut | Chưa triển khai |
| Continuity | Trích frame đầu/cuối gần đúng; chưa tự liên kết frame qua Muse |
| Series Bible | Context/history + voice bible cũ; chưa full series knowledge graph |
| Experience DB | R7 theo từng dự án; chưa kho dùng chung xuyên dự án |
| Auto Repair | Prompt-only R7; thêm repair Episode; chưa tự sửa cấu trúc Shot |
| Auto Production | Điều hướng bước kế, batch ảnh/video đủ điều kiện; chưa chạy tự động toàn chuỗi |
| Performance | Cache/lazy by scope, worker cũ, FFmpeg threads; chưa scheduler tài nguyên toàn máy |
| Final Movie | Render chuẩn cũ + timing sidecar; timeline edit xuất nháp độc lập |

## Nghiệm thu Windows bắt buộc
- Kiểm tra 4 tab và dữ liệu dự án đã có; Canvas có Node sau Apply DRAFT; kéo thả, zoom, reload layout, chuyển project không lẫn dữ liệu.
- Thử STAGED cũ, ZIP V7 mới và ZIP sai hash/revision; không sửa toàn bộ nếu không đúng. Test quy trình chỉ gửi ZIP trong Project GPT.
- READY/POOL, tạo ảnh thật, khóa master/candidate, tạo video thực với thoại VI/en-US, QC nghe/xem thủ công. Gửi ZIP chẩn đoán nếu 503, không tự xóa Pool hoặc phiên đăng nhập.
- Cài Audio QC và decode smoke test, chạy ASR video có thoại thật, dựng cảnh chuẩn, duyệt C rồi xuất SRT; xem lại trên MP4 final.
- Timeline thử trim/reorder và trộn nhạc/SFX, xem MP4 nháp; không dùng phụ đề cũ cho timeline đã chỉnh.
- Kiểm tra hiệu năng dài hạn, rollback source trên bản sao. Chỉ gọi COMPLETE khi mọi chức năng còn thiếu đã được xây dựng và nghiệm thu; không dùng số test offline để thay thế UAT.
