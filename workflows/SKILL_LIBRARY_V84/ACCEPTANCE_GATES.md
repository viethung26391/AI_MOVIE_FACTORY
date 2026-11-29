# F3. CỔNG NGHIỆM THU, TEST, TRIỂN KHAI VÀ QUAY LUI

Không cổng nào được tính là qua nếu chỉ dựa trên test offline khi cổng đó yêu cầu Muse thật. Số lượng test pass không thay cho bằng chứng live.

## Gate 0 — FIX02 live (blocker cho mọi thứ)

- ≥5 lần nhận kết quả phân tích JSON thật từ Muse: có cả trường hợp file đính kèm và trường hợp chỉ có text/code block.
- 1 lần timeout có phục hồi, 1 lần restart Tool giữa chừng → job không treo `RUNNING`, không gửi trùng.
- Hash do Tool tính; raw + normalized được lưu.

## Gate 1 — Hiệu chỉnh (CALIBRATION_KIT C1–C5)

- Biết: sai số thời gian của Muse phân tích, độ tin cậy đếm vật, CER của Faster Whisper trên giọng thật, GPT2API có nhận ảnh không.
- `MUSE_CAPABILITIES.json` có ít nhất: `video_clip_duration_ms`, `video_fps`, `analysis_timestamp_error_ms`, `analysis_object_count_reliability` ở trạng thái `MEASURED_LOCAL`.

## Gate 2 — Gói quy tắc + định tuyến + hợp đồng (offline)

- Commit 30 nguồn đã pin; thẻ quy tắc đã được người dùng duyệt (`KNOWLEDGE_READY`).
- `build_kit.py` + `run_kit_tests.py` chạy xanh **trong test suite của Tool** (port sang pytest).
- Test định tuyến: thiếu thẻ/hash sai → `MISSING_RULES`; tắt router → mọi task GPT lỗi; bundle có trong envelope; không nhầm provider (không chuỗi Seedance/Kling/... trong prompt).
- Test schema/validator: các mutation trong `run_kit_tests.py` + bổ sung: khoảng âm, bỏ nhân vật, timeline micro dưới 1 giây hợp lệ, TIME_JUMP hợp lệ, prop CONSUME hợp lệ, tương thích ngược V7.

## Gate 3 — Chạy song song (shadow) một vòng sản xuất

- `HF16_MODE=shadow`: sản xuất vẫn theo V7.5; HF16 sinh chỉ đạo, validator, prompt, báo cáo — không gửi Muse.
- So sánh: bao nhiêu lỗi HF14 mà HF16 lẽ ra bắt được trước khi tạo video.

## Gate 4 — Benchmark trên Muse (cảnh thử SH003)

| Nhánh | Mô tả |
|---|---|
| A | Prompt V7.5 hiện tại, 1 shot gộp |
| B | HF16, 3 shot, compile grain 1000 ms |
| C | HF16, 3 shot, grain 1000 ms + 500 ms cho sự kiện critical + MUST STAY STILL |

- Giữ cố định reference, style, model, settings. **≥5 take mỗi nhánh mỗi shot** nếu quota cho phép; ít hơn thì ghi "kết quả định hướng".
- Chỉ số chính: **tỷ lệ take đạt** (không có BLOCKER) và **số lượt tạo cho mỗi take dùng được** (≈ 1/tỷ lệ đạt).
- Chỉ số phụ: lỗi theo rule, sai lệch thời gian sự kiện critical (kèm ±1 frame), CER thoại, style pass, điểm tự nhiên (2 người chấm mù + AI critic), thời gian.
- Quyết định: chọn nhánh có tỷ lệ đạt cao nhất; chênh lệch nhỏ hơn dao động giữa các take → chọn nhánh đơn giản hơn. Chốt `compile_grain_ms`.

## Gate 5 — Mở rộng

Nhiều nhân vật (≥3), nhiều lượt thoại (shot/reverse), scene dài (≥60 s), rồi series (continuity xuyên tập qua AS_SHOT + bible).

## Gate 6 — End-to-end trên Windows

- GPT gửi/nhận thật; Muse upload MP4 thật; tự thu JSON/file âm thanh; repair; dựng; nhạc sau picture lock; mix đo loudness; final QC; restart/checkpoint; dữ liệu cũ nguyên vẹn; rollback chạy được.
- SMART/FULL AUTO không yêu cầu người dùng làm thay Tool (không chuyển ZIP/JSON/Prompt tay).
- Không tuyên bố thành công khi còn chức năng bắt buộc bị BLOCKED.

## Triển khai và quay lui

1. Backup DB + SHA-256 toàn bộ dự án trước update.
2. Cài HF16 với `HF16_MODE=off` → kiểm V7.5 vẫn chạy y nguyên (regression).
3. `shadow` một vòng → `on` cho dự án mới; dự án cũ giữ phiên bản gói đã khóa.
4. Quay lui: `HF16_MODE=off` + khôi phục DB backup nếu schema mới gây lỗi. Bảng `hf16_*` tách riêng nên không ảnh hưởng bảng V7.5.

## Rủi ro HF15 → HF16 cần test riêng

| Rủi ro | Test |
|---|---|
| Thêm bundle làm đổi idempotency key → gửi trùng job | replay cùng input trước/sau update |
| Prompt dài hơn làm GPT/Muse timeout | đo thời gian phản hồi ở shadow |
| Collector FIX02 nhận nhầm JSON của job khác | 2 job song song, kiểm `request_id` |
| Đổi tên file ASCII làm mất liên kết media cũ | bảng ánh xạ tên, test mở dự án HF14 |
| Validator chặn quá chặt → dự án kẹt | chế độ WARN cho rule mới trong vòng shadow |
