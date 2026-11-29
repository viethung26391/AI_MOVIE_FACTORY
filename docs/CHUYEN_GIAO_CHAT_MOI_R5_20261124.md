# BÁO CÁO CHUYỂN GIAO CHAT MỚI — HUNGPV AI MOVIE STUDIO R5 / WORKFLOW V4.0

**Ngày:** 24/11/2026 | **Trạng thái:** Source Preview và Workflow V4.0 đã soạn; kiểm thử offline; chưa nghiệm thu thật trên Windows/Muse

> Khi sang đoạn chat mới, hãy gửi file này cùng với **ZIP full source R5** và (nếu cần) Workflow V4.0. Yêu cầu AI đọc báo cáo này và kiểm tra source thực tế trước khi đề xuất chỉnh sửa. Không dùng source cũ ghi đè dữ liệu/điều chỉnh mới do người dùng/Codex đã thêm.

## 1. Mục tiêu người dùng chốt

- **Chỉ Muse** để tạo ảnh/video; không tích hợp Seedance/Kling/Runway/Veo hay dịch vụ video AI khác, trừ khi người dùng đổi yêu cầu.
- Windows tool Python + PySide6 + SQLite + FFmpeg; ChatGPT Web dùng **ZIP thủ công, không cần OpenAI API**; Gemini API được chọn cho text khi muốn.
- **Workflow ChatGPT V4.0 phải làm tiền kỳ, trả chính xác 1 `PRODUCTION_PACKAGE.zip`** chứa: ý tưởng đã phát triển, Story/Style/Cultural Bible, biên kịch, tập/Scene, thoại, Character/Environment Bible, **ảnh thật của từng nhân vật**, **ảnh thật của từng bối cảnh**, storyboard ảnh, prompt Muse theo từng Shot, camera/action/lighting/âm thanh/continuity/QC, mapping ID và SHA-256.
- Tool chỉ việc **IMPORT ZIP một lần**, xác minh hợp đồng, tự phân loại sang Tab 02/03/04/05/06, hiển thị gallery/preview ảnh, cho người dùng duyệt, rồi gửi Muse2API tạo video. Nếu ảnh không có trong ZIP, **không coi gói là READY**.
- Duyệt bằng tay trên **MỖI SCENE**: Gate A kịch bản/thoại, Gate B storyboard/Shot/ảnh reference, Gate C scene video có audio thực. Không tự vượt gate.
- Multi Muse: khoảng 10–20 tài khoản, mỗi tài khoản **proxy HTTP có username/password riêng**, Chrome Profile riêng. Tab 06 mở Chrome khi nhấp đúp tài khoản, người dùng tự đăng nhập, tool cố gắng đồng bộ session Muse2API và giữ proxy đúng tài khoản.
- Không bắt nhập lại username/password proxy ở Account Pool nếu đã cấu hình trong Muse Login; dùng Windows Credential Manager. IP/status cập nhật sau kiểm tra, không giữ kết quả OK giả khi proxy đổi.
- Tab 01 phong cách/ngôn ngữ thoại/subtitles chọn combo-box, xóa dự án phải có xác nhận + backup SQLite; không tự xóa media.
- **MỚI CHỐT ĐỢT NÀY:** Tool luôn hiện **đang làm gì, công đoạn nào, tài khoản/Scene/Shot nào, bao nhiêu %**. Không bịa % cho Muse nếu gateway không trả, hoặc cho ChatGPT Web đang xử lý offline; ghi rõ chờ/không đo được. Có thanh toàn dự án và thanh tác vụ cùng bảng history.
- Dự án từng ví dụ: phim xuyên không, chó thông minh và đứa trẻ 5 tuổi; mặc định minh họa không ép dự án tương lai.

## 2. Nền tảng bản trước và chính sách cập nhật

- Bản trước: `HUNGPV_AI_MOVIE_STUDIO_R4_1_PROXY_SYNC_STATUS_FIX_PREVIEW.zip` — các chức năng ZIP 1.0, Gemini, 10 Tab, Muse2API local / multi proxy / Chrome login, R4.1 proxy sync/status.
- Workflow cũ V3.9; Workflow mới V4.0 / ZIP schema v2.0. Text-only ZIP schema v1 vẫn đọc được để tương thích dữ liệu trước.
- **Source trên Windows của người dùng có thể đã sửa ngoài bản phát hành**: khi làm bản mới, yêu cầu lấy source thực tế hoặc diff để hòa giải. Không bỏ qua preflight SHA-256, không ghi đè sửa đổi hợp lệ.
- Bản vá đi kèm `HUNGPV_R4_1_TO_R5_SAFE_UPDATE.zip`: chỉ chấp nhận mã gốc chính xác R4.1 hoặc file đã giống hệt R5; backup source trước khi cập nhật. Nếu source khác, tự từ chối. Người dùng cũng có thể giải nén FULL R5 vào thư mục riêng.
- SQLite media/profiles là dữ liệu người dùng, không đưa vào ZIP source. Runtime mặc định: `Documents\HungPV_AI_Movie_Studio_R1` hoặc `HUNGPV_MOVIE_HOME`. Cần **đóng R4.1 trước khi mở R5** để tránh ghi đồng thời vào SQLite.

## 3. Tool R5 — đầy đủ 10 Tab

1. **DỰ ÁN:** 7 chế độ `FULL_MOVIE`, `TV_SERIES`, `SHORT_FILM`, `ANIMATED_REELS`, `VERTICAL_MINI_SERIES`, `TRAILER`, `MOVIE_TO_REELS`; combo phong cách, thoại, phụ đề; xóa dự án an toàn; **bảng TIẾN ĐỘ CÔNG VIỆC**.
2. **AI BIÊN KỊCH:** xuất REQUEST.ZIP V4, nhận `PRODUCTION_PACKAGE.zip`, stage proposal, xem Story Bible/Screenplay/continuity/audio/skill report, apply DRAFT, Gate A. Gemini API chỉ text, không có ảnh thật.
3. **NHÂN VẬT:** Character Registry, hình ảnh từ Workflow/Muse2API, gallery thumbnail + ảnh lớn, chọn và duyệt Master/reference.
4. **BỐI CẢNH:** Environment Registry, gallery ảnh nhập từ Workflow, lựa chọn Master/reference, định danh/continuity.
5. **SCENE DIRECTOR:** Scene/Shot/Storyboard, camera/action/lighting/audio, thứ tự ảnh reference, Gate B.
6. **MUSE PRODUCTION:** Muse2API cục bộ, cài và quản lý gateway, Chrome Profile + HTTP proxy, account pool, test IP/session, tối đa 20 job cấu hình (chưa nghiệm thu), chỉ gửi Shot đã duyệt, Task ID/poll/download, **cột tiến độ và bước hiện tại**.
7. **VIDEO QC:** mở video và ffprobe, người dùng xác nhận QC PASS/FAIL.
8. **EDITOR:** FFmpeg dựng Scene từ Shot QC PASS, Gate C khi xem/nghe thực.
9. **FINAL MOVIE:** ghép Scene Gate C thành tập/MP4, VI/EN subtitles khi timecode thực đủ điều kiện.
10. **CÀI ĐẶT:** dữ liệu, backup SQLite, log, cấu hình.

## 4. Production ZIP v2.0 — nguyên tắc

- `manifest.json` phải có version 2.0 và hash/size của tất cả file; `result.json` có `project_id`, `request_id`, `base_revision`, `task_type=PRODUCTION_PACKAGE`.
- Kèm `assets/` là **ảnh PNG/JPG/WEBP THẬT**, với `asset_key`, `owner_type` (`character`, `environment`, `storyboard`), `owner_key`, `role`, `path`, `sha256`. Tối thiểu mỗi nhân vật/bối cảnh/Scene có ảnh; mỗi Shot có 1–10 `reference_asset_keys` theo thứ tự và chỉ tham chiếu đúng owner.
- Script Docs bắt buộc: `script/story_bible.md`, `script/screenplay.md`, `script/continuity.md`, `script/audio_plan.md`, `qc/checklist.json`, `skills/skill_report.json`.
- Không chấp nhận path giả, symlink, ZIP slip, file code, thiếu ảnh, hash sai, request/revision cũ, ID trùng, ảnh không decode được, tham chiếu sai. Import tạo bản nháp; không tự duyệt.
- Tệp gói hạn chế 512MB nén /1GB giải nén; hiện chưa có multi-zip chính thức cho phim nhiều tập vượt giới hạn. Không hứa phim dài toàn bộ nằm trong một ZIP nếu quá dung lượng.

## 5. Skill GitHub đã được nghiên cứu / ánh xạ kỹ thuật

- `LuoJiangYong/muse-video-skill` — vai trò tiền kỳ/biên kịch/đạo diễn.
- `masonmosen/muse-video-prompt-skill` — six-part cinematic Muse prompt.
- `sonlovinbot-team/Muse-animated-short-film` — character sheet, storyboard, animated pipeline.
- `dichenxiang/muse-video-prompt` — timed camera/action, keyframes.
- `corporealinc/muse-video-master-skill` — shot segmentation, QC.
- `dunkeyyfong/ai-film-director`, `svenkatreddy/universal-video-skills`, `apimodels/muse-video-prompts` — continuity/film QA/prompt examples.
- **Chưa được xác minh** người dùng đã cài toàn bộ skill vào ChatGPT Project; script/Workflow chỉ tích hợp các nguyên lý đã kiểm chứng được, `skills/skill_report.json` kê skill thực tế truy cập và áp dụng; không được tuyên bố giả về nguồn/giấy phép.
- Chỉ Muse làm backend tạo hình/video thực, Muse2API self-hosted `czg86389-hub/muse2api` theo nhánh đã chọn; không phải API chính thức Muse. API tạo video có trường `images` nhưng giữ ổn định mặt/khẩu hình cần thử thật.

## 6. Tiến độ minh bạch (bổ sung của chính đợt R5)

- **Global bar**: các mốc phê duyệt/QC được đo từ SQLite, `complete/total`, không đại diện thời gian còn lại.
- **Current operation bar + Tab 01 table**: tên nhiệm vụ, mục/Shot/Scene, account Muse, bước, trạng thái, % nếu có tử/mẫu đo được. Tab 06 cũng hiện tiến độ từng job.
- **MUSE_REMOTE**: chỉ hiển thị % khi API gửi trường tiến độ rõ ràng; nếu không thì `Muse đang xử lý — chưa có % đo được`. Không coi Task ID accepted là completed.
- **WORKFLOW_WEB**: từ lúc export REQUEST cho tới khi import ZIP có trạng thái chờ; không thể đo % từ ChatGPT Web khi không có API trực tiếp.
- **ZIP**: % theo N/M file xác minh SHA, số ảnh được kiểm/đã giải nén.
- **FFmpeg**: % theo clip chuẩn hóa/ghép; không phải ước tính thời gian thực.
- **Download**: % byte khi HTTP Content-Length hợp lệ; không có thì số byte + chưa có %.
- SQLite `workflow_progress` lưu lịch sử bền vững. Nếu ứng dụng đóng khi local worker chạy: `INTERRUPTED`, không tự báo DONE; Muse job remote giữ Task ID để poll, không resend bừa.
- Chi tiết: `docs/PROGRESS_R5_SPEC_VI.md`.

## 7. Trạng thái thực tế kiểm thử tại thời điểm bàn giao

- Bộ kiểm thử Python offline có tests R1→R4.1 và R5 Production ZIP + progress. Trong môi trường tạo gói: **61 passed, 1 skipped** (optional GUI vì thiếu PySide6) tại ngày 24/11/2026; cần chạy lại sau mọi bản sửa.
- Có kiểm thử đóng/mở SQLite và progress, chống dùng % giả, tài liệu ZIP và ảnh thật synthetic (chỉ fixture), render FFmpeg thực với clip synthetic.
- **CHƯA NGHIỆM THU**: cửa sổ PySide6 trên máy Windows người dùng; Muse2API browser thật với 10–20 tài khoản và proxy; import/gửi ảnh reference thật đến video; giữ mặt/thoại/lipsync ở sản xuất dài; auto sync cookie với nhiều Chrome Profiles; hiệu năng dài hạn. Không tuyên bố đã đạt các mục này.
- Bản R5 được phát hành dưới nhãn **PREVIEW FULL SOURCE** và bản vá **SAFE UPDATE**. Không có EXE Windows dựng sẵn.

## 8. Thứ tự sử dụng/ nghiệm thu Windows

1. Backup source R4.1 đã sửa và database/cookie/proxy; lưu mã nguồn thực tế.
2. Tách R5 FULL sang thư mục mới (an toàn nhất) hoặc vá bằng safe patch nếu SHA match. Đóng ứng dụng trước khi mở phiên bản mới trên cùng DB.
3. Chạy `START_WINDOWS.bat` tạo Python venv/cài PySide6; chạy `RUN_TESTS_WINDOWS.bat`.
4. Tab 01 chọn dự án hiện hữu; kiểm tra thanh tiến độ và bảng. Tab 02 xuất REQUEST V4 → kiểm tra trạng thái Chờ Workflow (không có %).
5. Trong ChatGPT Project thêm Workflow V4, Contract V4, Skill Mapping; dùng Project Instructions V4. Gửi REQUEST cho ChatGPT Web, cần `PRODUCTION_PACKAGE.zip` duy nhất có ảnh thật.
6. Import ZIP vào Tab 02: quan sát % theo từng file + kết quả staged; áp dụng DRAFT; mở Tab 03/04 xem gallery, duyệt Master/ảnh phụ; Tab 05 xem storyboard, Gate A/B.
7. Tab 06 nhận đúng Muse2API/Account Pool/HTTP proxy, có xác nhận video reference thực; thử **1 Shot** trước, theo dõi trạng thái job và progress; khi xong tải MP4, QC và Gate C.
8. Thử restart khi một job remote đã có Task ID, đảm bảo không tạo trùng. Thử 2→4→8 concurrent chỉ khi máy và Muse cho phép.

## 9. Vấn đề mở để tiếp tục ở chat mới

- Cần xem ảnh chụp GUI Windows và log đã che thông tin nhạy cảm; sửa layout/tăng độ mượt nếu thiếu hoặc treo.
- Tích hợp sâu hơn conformance các skill đang thật sự có trong Project (đọc file SKILL.md, license, revision), chưa thể mặc định đọc được skill ngoài phiên.
- Mở rộng audio/lipsync/QC tự động, multi-episode large package, workflow revision single Shot; chưa xây đầy đủ.
- Tăng độ chính xác tiến độ transcode FFmpeg theo frames khi cần; hiện % theo clip hoàn tất. Không giả tiến độ Muse.
- Việc bàn giao source là baseline mới; lần nâng cấp tiếp theo phải lấy **source người dùng thực tế đang chạy** làm baseline, không ghi đè patch từ ZIP cũ.

## 10. Yêu cầu dành cho assistant trong chat mới

**Người dùng có thể chỉ hỏi/phân tích: không tự sửa/tạo bản mới khi chưa có lệnh rõ ràng.** Nếu yêu cầu update, đọc full source/file chênh lệch mới nhất, chạy test/backup, đưa link file tạo thực tế và ghi rõ giới hạn. Tập trung vào Muse, nhiều account có proxy riêng, một ZIP workflow chứa tất cả ảnh và thông tin, tiến độ minh bạch, tối ưu Windows. Tuyệt đối không đưa proxy password, Muse cookie, API key vào chat, ZIP hay log.
