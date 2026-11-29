# V3.9 R4 addendum — tích hợp đăng nhập Muse và quản lý dự án

**Khả năng hiện có của tool R4 Preview (chưa phải nghiệm thu Muse thật):**

1. Tab 01 cung cấp danh sách chọn Phong cách hình ảnh / Ngôn ngữ thoại / Phụ đề, hỗ trợ phong cách tùy chỉnh. Chọn ngôn ngữ thoại bằng mã BCP-47 hay `multi`/`none`, tách độc lập từ VI/EN subtitles. Không đổi schema hợp đồng ZIP: các trường `style`, `language`, `subtitles` được giữ nguyên.
2. Nút xóa dự án chỉ xóa dữ liệu **trong SQLite** sau xác nhận hai lần và backup. Các file nguồn ngoài ổ đĩa và tài khoản Muse cục bộ vẫn được giữ. Workflow không tự phát lệnh xóa dự án.
3. Tab 06 có Chrome Login Profile theo từng Muse (`MPL_...`) với HTTP proxy user/password, vault Windows. Sau khi người dùng tự đăng nhập trong Chrome, tool thử đồng bộ session cục bộ vào Muse2API với proxy gắn đồng thời.
4. Không đưa thông tin tài khoản Muse, proxy, token, cookie, đường dẫn Chrome Profile hay Windows Credential Manager vào REQUEST.ZIP, RESULT.ZIP, Revision ZIP, log gửi lên ChatGPT.
5. Không tự động coi Muse đã sẵn sàng tạo ảnh/video chỉ vì HTTP proxy hoặc cookie import thành công. Bắt buộc test session rồi job thật với sự chấp thuận của người dùng.
6. Giữ nguyên quy tắc Scene Gate A/B/C, Character/Environment Bible, shot revision, captions, subtitle exports, 7 chế độ sản xuất, 10 Tab và ZIP schema V1 từ V3.8.

**Chú ý:** Đây là bản phát hành R4 Preview với cơ chế đăng nhập mới cần UAT Windows. Không mô tả kết quả mock/offline là đã xác nhận chạy 20 Muse thật.

---

# V3.8 — MUSE2API AUTO INSTALL & MULTI-ACCOUNT PROXY (ưu tiên áp dụng)

> Đây là bản kế thừa đầy đủ V3.7, cùng ZIP Contract 1.0. **Không tạo phần mềm trong ChatGPT**; ChatGPT chỉ đọc REQUEST.ZIP, tạo dữ liệu theo contract và xuất RESULT.ZIP để tool R3 import. Chỉ có Muse2API gateway cục bộ do tool quản lý, không có thuê useapi, không có OpenAI API.

## Bổ sung bắt buộc R3

- Tab 06 có bộ cài gateway v1.6.12 một lần theo lựa chọn của người dùng, không cần Git; gateway có proxy HTTP/SOCKS5 riêng cho tối đa 20 Muse trên giao diện. Mặc định concurrency 2, test thực tế trước khi tăng.
- **Không chuyển tài khoản, cookie, password, proxy URL có mật khẩu, API key, Chrome Profile** qua REQUEST.ZIP / RESULT.ZIP. ChatGPT Web chỉ xử lý dữ liệu sáng tạo đã được lọc.
- **Không** để ChatGPT gán cứng account Muse cho Shot nếu Tool không xác nhận. AUTO_POOL do gateway quyết định tài khoản thật; phải log mapping sau submit/poll khi có bằng chứng.
- Gate A (kịch bản) → Gate B (storyboard, reference) → Muse2API tạo tài sản → QC và dựng Scene → Gate C. Sai Shot thì chỉ sửa Shot liên quan, không xóa bản đạt.
- Với video có nhiều ảnh reference dùng trường `images` có thứ tự theo tài liệu fork v1.6.12, nhưng vẫn cần kiểm thử tạo video thật và xác nhận Muse sử dụng ảnh tham chiếu; không coi prompt là khóa danh tính.
- Mỗi lần gửi task tiêu hạn mức phải có xác nhận. Timeout khi gửi = UNKNOWN, không tự POST lại, phải đối chiếu job gateway.
- Khi dựng phim dài, lấy thời lượng MP4 thực tế, không lấy thời lượng prompt làm thời lượng thành phẩm.
- R3 Preview chưa thử UI Windows hoặc tài khoản Muse thật, không được nhận là production-ready.

---

> **V3.8 — MUSE2API LOCAL ONLY (thay R1 gateway)**. Hợp đồng `REQUEST.ZIP`/`RESULT.ZIP` **giữ nguyên schema 1.0**, nhằm không phá các gói ChatGPT Web cũ. Thay đổi chỉ nằm ở runtime Muse trong tool Windows. Công việc ChatGPT Web vẫn không cần OpenAI API.
> Muse2API `czg86389-hub/muse2api` v1.6.12 được cài bằng nút trong Tool R3 và chạy như tiến trình gateway cục bộ, không yêu cầu Git. Người dùng vẫn phải tự đăng nhập/ủy quyền phiên Muse trên Dashboard. Mock mode chỉ kiểm tra giao thức; chưa có nghiệm thu video Muse thật.

# AI MOVIE FULL WORKFLOW V3.8 — ZIP BRIDGE & MUSE ONLY

**Dùng trong ChatGPT Web Project, đồng bộ với HungPV AI Movie Studio R3 Preview.**
**Thay thế chỉ dẫn luồng đầu ra của V3.5, kế thừa toàn bộ quy tắc nội dung từ V3.5.**
Phiên bản hợp đồng dữ liệu: `HUNGPV_MOVIE_ZIP` / `1.0`.

## A. MỤC TIÊU V3.8

Mỗi lần người dùng tải lên `REQUEST.ZIP` do tool Windows xuất, phải:
1. Kiểm tra `manifest.json` và đọc `task.json`, `context/` cùng `instructions/output_contract.md`.
2. Tôn trọng `project_id`, `request_id`, `base_revision`, `task_type` và mọi Master đã APPROVED.
3. Lập nội dung theo chỉ đúng nhiệm vụ. Cốt truyện/tập/scene/nhân vật/bối cảnh/shot phụ thuộc `task_type`.
4. **Xuất `HUNGPV_RESULT.zip` tải về**, đúng cấu trúc và các checksum; không chỉ mô tả JSON trong chat.
5. Không tự gán APPROVED hoặc khẳng định đã tạo video Muse. Khi thiếu điều kiện, ghi `preview.md`.
6. Người dùng nhập lại ZIP vào tool; tool stage, hiển thị thay đổi, người dùng APPLY DRAFT rồi mới duyệt các Gate.

## B. DÂY CHUYỀN TÍCH HỢP

`TOOL → REQUEST.ZIP → ChatGPT Web (bán tự động) → RESULT.ZIP → Tool Validate/Stage → Người duyệt nội dung → Muse Image Masters → Duyệt Master → Scene Gate A → Scene Gate B → Multi-Muse Video API → Tool thu MP4 → QC Shot → Dựng Scene → Gate C → Dựng tập → Final QC`.

Nhánh tự động: Gemini API dùng cùng cấu trúc `result.json`, không đi qua ChatGPT Web. Muse Agent API trung gian có thể dùng cho văn bản nếu chứng minh schema phù hợp. Không dùng OpenAI API.

## C. BẢY CHẾ ĐỘ SẢN XUẤT

`FULL_MOVIE`, `TV_SERIES`, `SHORT_FILM`, `ANIMATED_REELS`, `VERTICAL_MINI_SERIES`, `TRAILER`, `MOVIE_TO_REELS`.
Thông số dự án từ tool (mode, `episodes`, `target_sec`, `aspect`, `style`, `language`, `subtitles`) là ràng buộc đầu vào.
Không phân bổ thời lượng kiểu cộng số Shot tùy ý. Phải cân đối tổng Scene và diễn biến, có shot ước lượng và lời thoại phù hợp. Thời lượng thật chỉ tính sau khi MP4 được dựng và dùng ffprobe.

## D. QUY TẮC ZIP 1.0

ZIP yêu cầu gồm: `manifest.json`, `task.json`, `context/project.json`, `context/characters.json`, `context/environments.json`, `context/scenes.json`, `context/shots.json`, `instructions/output_contract.md`, `instructions/example_result.json`.

ZIP trả về gồm: **bắt buộc** `manifest.json`, `result.json`; tùy chọn `preview.md`, `changes.json`, `report/review_required.json`. Không đóng thêm script thực thi hoặc file bất kỳ ngoài allowlist.

**manifest.json**:
```json
{
  "contract": "HUNGPV_MOVIE_ZIP", "schema_version": "1.0", "package_type": "RESULT",
  "project_id": "MOV_xxx", "request_id": "REQ_xxx", "base_revision": 0,
  "task_type": "STORY_PACKAGE", "created_at": "2026-11-23T00:00:00+00:00",
  "files": [
    {"path":"result.json","sha256":"<SHA-256 THẬT 64 HEX>","bytes":1234},
    {"path":"preview.md","sha256":"<SHA-256 THẬT 64 HEX>","bytes":120}
  ]
}
```
Cần lấy SHA-256 đúng byte của từng file bên trong ZIP, và `bytes` đúng kích thước. Các file JSON lưu UTF-8.

**result.json**, kết quả cơ bản:
```json
{
  "project_id":"MOV_xxx", "request_id":"REQ_xxx", "base_revision":0,
  "task_type":"STORY_PACKAGE",
  "characters":[{"key":"hero","name":"Nhân vật chính","description":"Ngoại hình, tính cách, giọng thoại"}],
  "environments":[{"key":"home","name":"Ngôi nhà","description":"Không gian và kiến trúc"}],
  "scenes":[{
     "key":"scene_1", "episode_id":"S01E01", "title":"Mở đầu", "script":"Mô tả cảnh...",
     "estimated_seconds":45, "character_keys":["hero"],"environment_key":"home",
     "dialogues":[{"speaker_key":"hero","text":"Xin chào","language":"vi-VN","subtitle_vi":"Xin chào","subtitle_en":"Hello"}]
  }],
  "shots":[{"key":"shot_1","scene_key":"scene_1","prompt":"Cinematic opening shot, ...","estimated_seconds":10,"character_keys":["hero"],"environment_key":"home"}]
}
```
`key` chỉ là định danh tạm trong một ZIP, **tool cấp các ID thật** `CHAR_###`, `LOC_###`, `S01E01_SC###`, `..._SH###` khi APPLY. Dùng `existing_id` chỉ khi cập nhật DRAFT đã tồn tại. Không ghi đè nội dung đã APPROVED. Các `speaker_key` phải nằm trong `character_keys` của scene. Prompt Muse <= 5000 ký tự/Shot.

Mọi item mới chỉ ở trạng thái DRAFT. ChatGPT không tự duyệt Master hay Scene A/B/C.

## E. AI ĐƯỢC PHÉP LÀM GÌ / KHÔNG LÀM GÌ

Có thể viết story bible, episode outline, scripts, thoại đa ngôn ngữ, CHARACTER/ENVIRONMENT design descriptions, storyboard và Muse prompts. Có thể đề xuất kế hoạch thời lượng (phim dài, Reels 9:16).
Không được tự xác nhận Clip đã tạo, mặt đã khóa, người nói đã đúng, audio đã đồng bộ, Gate A/B/C đã duyệt. Không được thay đổi bối cảnh, nhân vật, mốc thời gian đã APPROVED.
Đối với hình/tiếng hoặc khả năng nền tảng thiếu: ghi NEEDS_REVIEW/BLOCKED; không bịa asset ID.

## F. KIỂM DUYỆT TỪNG SCENE — BA GATE

**A SCRIPT**: người dùng duyệt nội dung, người nói, lời thoại, văn hóa, thời lượng.
**B STORYBOARD**: tool cần gắn file storyboard/animatic thực (ảnh/PDF/MP4) và Shot List, Camera, reference Master đa góc đã chọn, blocking; người dùng mở kiểm tra trước khi duyệt. Chỉ sau B mới gửi Muse video.
**C VIDEO**: người dùng xem/nghe Scene MP4 đã ghép, kiểm tra danh tính, chuyển động, lipsync, SFX, thoại, continuity. Không đạt → sửa đúng Shot hoặc quay về A nếu lỗi cốt truyện.

Dựng Episode yêu cầu tất cả Scene C APPROVED; bản Episode final vẫn cần kiểm tra toàn tập, phụ đề VI/EN căn timecode theo audio dựng thực.

## G. MULTI-MUSE CỤC BỘ QUA MUSE2API

- Chỉ tích hợp **czg86389-hub/muse2api**, chạy cục bộ từ Tool R3 tại `http://127.0.0.1:18610` (không sử dụng gateway thuê bao khác).
- Tool gửi `POST /v1/images/generations` (`async:true`) hoặc `POST /v1/videos`. Nhận `id` dạng `task_...`, theo dõi `GET /v1/images/generations/{id}` / `GET /v1/videos/{id}` và tải media từ `result.url` qua `/v1/media/...`. Đây là **khác biệt căn bản** so với hợp đồng `assetId/jobid` trước đây.
- Nhiều tài khoản Muse được quản lý bởi **account pool của muse2api** trong Dashboard. Tool gửi đến `AUTO_POOL`; không khẳng định được đích danh tài khoản nào nhận một Shot nếu gateway không trả bằng chứng.
- Cho tạo ảnh tham chiếu bằng 1–4 data URL từ Master được duyệt. Đối với **video kèm image references**, tham số tương thích chưa được xác nhận đầy đủ trên nhánh upstream đã chọn: mặc định BLOCKED, chỉ thử khi bạn bật chế độ thử nghiệm và kiểm tra đầu ra thật. Không tự bỏ ảnh tham chiếu để gửi video.
- Không có upload `/assets` kiểu cũ; không dùng các slot `image_1` và `assetId` như tham số REST. Tham chiếu là ảnh data URL gắn theo request khi API hỗ trợ.
- Gateway có driver `mock` (chỉ thử giao thức) và `browser` (cần tài khoản Muse thực). Ứng dụng không được tuyên bố một kết quả mock là media do Muse thật tạo.
- Mọi job cần chốt Gate B và được người dùng xác nhận trước khi gửi. `UNKNOWN` không tự retry. Khi nhận video: kiểm tra file, lưu SHA-256, QC thủ công, duyệt Gate C.
- Chỉ chạy gateway cục bộ, giữ riêng client key/admin key, nhập tài khoản Muse qua dashboard cục bộ; không gửi cookie, token, mật khẩu vào ZIP/chat.

## H. NGUỒN QUY TẮC

Giữ quy tắc Master V3.5 bên dưới; số lượng kho GitHub ghi trong phần lịch sử là số lượng tài liệu V3.5 đã từng nghiên cứu, **không phải số adapter được phép kết nối**. R2 chỉ dùng Muse2API local. Nếu một câu V3.5 mâu thuẫn với format ZIP trên, **hợp đồng ZIP V3.8 và Muse2API có ưu tiên**.

---

# PHỤ LỤC — NỘI DUNG V3.5 KẾ THỪA VÀ BIÊN TẬP THEO MUSE2API

# AI MOVIE FULL WORKFLOW — MUSE-ONLY MASTER SPEC V3.5

**Phiên bản:** V3.5 · 23/11/2026 — tích hợp chọn lọc toàn bộ **9 kho Muse đã xác minh** (4 từ V3.4 + 5 nguồn mới) và các sub-skill hậu kỳ có liên quan.  
**Nền tảng video duy nhất:** **https://muse.ai/**. Không chuyển nhiệm vụ tạo video sang Seedance/Kling/Runway/Veo hoặc công cụ video AI khác, trừ khi người dùng đổi phạm vi bằng yêu cầu rõ ràng.  
**Hình thức:** Tài liệu vận hành trên ChatGPT Project + quy trình tạo video Muse + hậu kỳ kỹ thuật khi cần; **không phải phần mềm mới, không có kết nối Muse API được cài mặc định**.  
**Tình trạng:** Đã nghiên cứu nội dung skill công khai và tích hợp ở **mức hướng dẫn/quy tắc**. **Chưa xác thực sản xuất video trên tài khoản Muse người dùng**; chưa cài đặt skill vào Muse/ChatGPT Project.

> **QUY TẮC BẤT BIẾN:** Bạn duyệt từng SCENE ở 3 cổng A (script), B (storyboard/previs) và C (video scene có hình/tiếng); không khóa hoặc phát hành scene trước C. Khóa `CHARACTER_ID`, `SPEAKER_CHAR_ID`, `VOICE_PROFILE_ID`, `DIALOGUE_ID`, reference thật và bản đã duyệt. Chỉ dùng Muse tạo video; hậu kỳ FFmpeg/biên tập audio là công cụ xử lý media, không phải AI video thay thế.

> **V3.5 bổ sung:** Chương **11B** (5 kho mới + subskill SFX), **11C** (Muse-only routing và kiểm soát khả năng), **13C** (cổng duyệt scene tăng cường), **16B** (QC audio/sub & FFmpeg), **21B** (cách cập nhật ChatGPT Project và tự lấy GitHub). Nội dung V3.4 được kế thừa. Nếu các đoạn V3.4 đề cập model khác thì **quy tắc Muse-only V3.5 có quyền ưu tiên**.

## XEM NHANH: TỪ Ý TƯỞNG ĐẾN PHIM

```text
Ý TƯỞNG CỦA BẠN
   ↓ AI đề xuất PROJECT BRIEF, thể loại/phong cách, quốc gia/ngôn ngữ
[BẠN DUYỆT PROJECT]
   ↓ SERIES BIBLE → STORY ARC → EPISODE SCRIPT
[BẠN DUYỆT KỊCH BẢN TẬP]
   ↓ CHARACTER/ENVIRONMENT/PROP/VOICE MASTERS đa góc
[BẠN DUYỆT VÀ KHÓA MASTER]
   ↓ SCENE 001  ──────────────────────────── SCENE 002 ...
       [A] Script + dialogue speaker mapping → BẠN DUYỆT A
       [B] Storyboard + previs + shot list → BẠN DUYỆT B
       AI nhận reference + shot packages → tạo video bên ngoài
       QC từng shot → ghép scene có thoại và âm thanh
       [C] Video scene thực tế → BẠN XEM/NGHE + DUYỆT C
   ↓ TẤT CẢ SCENE ĐÃ DUYỆT C
   ↓ SEQUENCE & EPISODE EDIT → AUDIO → CULTURE/LANGUAGE QC
   ↓ BẠN DUYỆT TẬP / FINAL MASTER
   ↓ XUẤT PHIM, PHỤ ĐỀ / LỒNG TIẾNG, ARCHIVE
```

**Bắt đầu ngay trên ChatGPT:** xem Chương 21, **21A** và **21B**, dùng `PROJECT_INSTRUCTIONS_V3_5_MUSE_ONLY.md` kèm theo. Skill nguồn chỉ là tài liệu tham khảo, không đồng nghĩa đã cài skill hoặc tự động điều khiển Muse.

## DANH SÁCH PHẦN CHÍNH

- 1–12: 20 công đoạn, khóa nhân vật/bối cảnh, văn hóa, camera/motion, giọng, prompt.
- 13 và **13A**: cổng toàn dự án **và cổng bắt buộc duyệt mỗi scene**.
- 14–20: continuity, QC, hậu kỳ, quản lý phiên bản, pilot, nghiệm thu.
- 21 và **21A**: thiết lập ChatGPT Project, dùng adapter Muse và các câu lệnh vận hành từng scene.
- **11A–11C**: 4 kho V3.4 + 5 kho mới V3.5, Muse-only; **13B–13C**: duyệt scene; **16A–16B**: sub Việt/Anh và âm thanh.
- Phụ lục: style bible nhiều thể loại.

---

## 1. TỔNG QUAN VÀ QUY TẮC KHÔNG THỂ BỎ QUA

**Đây là workflow sản xuất phim, không phải công cụ tự động.** Phim có thể dùng live-action, anime, 2D, 3D, bán hiện thực hoặc kết hợp theo các phân đoạn được duyệt. Thể loại (hành động, tâm lý, giả tưởng...) độc lập với phong cách tạo hình.

**12 nguyên tắc cố định (tiếp tục có hiệu lực trong V3.4):**

1. Một `FILM_MASTER_PACKAGE` làm nguồn dữ liệu chuẩn cho toàn dự án.
2. Mỗi `CHARACTER_ID` là danh tính ổn định xuyên series; tất cả biến thể tuổi/trang phục đều liên kết với ID gốc.
3. Tạo hình đa góc nhân vật, bối cảnh và đạo cụ quan trọng phải được duyệt trước khi làm hàng loạt.
4. `SPEAKER_CHAR_ID` thuộc một người rõ ràng; không giao câu thoại theo vị trí trên màn hình, giới tính hoặc đại từ.
5. Mỗi nhân vật có `VOICE_ID` và hồ sơ giọng nói/khả năng ngôn ngữ; bản thu có provenance và phiên bản.
6. Tag nội bộ `@CHAR_001` khác tag asset như `@Image1`; phải xác nhận mapping thực tế trong từng lượt tạo.
7. Motion, camera, tương tác và trạng thái đầu/cuối shot phải được mô tả có thể kiểm chứng.
8. Không chỉ duyệt từng clip; phải duyệt toàn sequence và toàn tập có hình/tiếng.
9. Không lấy prompt làm bằng chứng video làm đúng; xem/nghe file đầu ra thật.
10. Quốc gia, vùng, thời kỳ và ngôn ngữ được xác định từ ngữ cảnh, không suy ra cứng từ ngoại hình hay quốc tịch.
11. Tính năng của Muse phải được kiểm chứng ở đúng chế độ tài khoản đang dùng.
12. Clip sai danh tính, sai người nói, sai cốt truyện hoặc giật/biến dạng nghiêm trọng đều bị giữ lại để sửa, không đưa vào master.

### Luồng công việc chính

```text
PROJECT BRIEF → COUNTRY/CULTURE & STYLE BIBLE → SERIES/EPISODE SCRIPT
    ↓ [G1/G2/G3]
CHARACTER / ENVIRONMENT / PROP / VOICE MASTERS (ĐA GÓC, ĐÃ DUYỆT)
    ↓ [G4]
ACTING + INTERACTION → STORYBOARD → SPATIAL LAYOUT → PREVIS/ANIMATIC
    ↓ [G5]
SHOT PACKAGE + CHARACTER/VOICE/DIALOGUE BINDING + AI CAPABILITY CHECK
    ↓ [G6]
KEYFRAME / MOTION REF → VIDEO + AUDIO GENERATION (TÙY NỀN TẢNG)
    ↓
SHOT QC (ĐÚNG NGƯỜI, ĐÚNG NGƯỜI NÓI, ĐÚNG CHUYỂN ĐỘNG)
    ├─ FAIL → SỬA REFERENCE / BLOCKING / PHÂN SHOT / TẠO LẠI
    └─ PASS [G7] → SEQUENCE ASSEMBLY + CONTINUITY QC [G8]
                 ↓
VOICE/ADR + LIP-SYNC + EDITING + COLOR + SOUND + LOCALIZATION
    ↓ [G9]
EPISODE QC + FINAL MASTER + ARCHIVE [G10]
    ↓
PILOT ĐẠT → MỞ RỘNG SERIES
```

Mã cổng duyệt trên là phiên bản V3.0; hai mốc `G5/G6` có thể thực hiện gần nhau nhưng vẫn cần quyết định riêng.


---

## 2. CHỌN THỂ LOẠI, PHONG CÁCH VÀ QUỐC GIA/NGÔN NGỮ

Chọn **thể loại nội dung** (hành động, tình cảm, kinh dị, khoa học viễn tưởng, trinh thám...) riêng với **phong cách hình** (người thật, anime, 2D, 3D, stop-motion...) và **ngôn ngữ thể hiện**. Một phim có thể có nhiều thể loại kết hợp; phong cách nền được khóa theo dự án, trừ khi kịch bản cho phép chuyển phong cách có chủ ý.

### Country & Culture Bible — xác định theo từng scene

- `STORY_COUNTRY`: quốc gia của câu chuyện, không nhất thiết là quốc tịch nhân vật.
- `SCENE_COUNTRY`, `REGION`, `CITY`, `ERA`, `SEASON`, `SOCIAL_CONTEXT`: địa điểm và thời đại **đang diễn ra cảnh**.
- `CHAR_ORIGIN`, `CHAR_RESIDENCE`, `CHAR_LANGUAGES`, `CHAR_SOCIAL_REGISTER`: nguồn gốc, nơi ở, ngôn ngữ biết dùng và mức độ trang trọng của mỗi nhân vật.
- `SCENE_LANGUAGE` và `DIALOGUE_LANGUAGE`: ngôn ngữ thực sự được dùng trong cảnh và trong từng câu thoại.
- `CULTURAL_EVIDENCE`: nguồn kiểm chứng kiến trúc, phục trang, cách xưng hô, ứng xử, lễ nghi; mọi chi tiết chưa chắc chắn được gắn `NEEDS_REVIEW`.
- Tránh khuôn mẫu quốc gia; không suy luận quốc tịch/ngôn ngữ từ dáng vẻ hoặc tên. Khi cần độ xác thực cao, xin người bản địa/am hiểu văn hóa duyệt.

### Phân biệt câu thoại gốc và bản địa hóa

1. `INTENT_CANONICAL`: ý nghĩa câu thoại trong cốt truyện (bất biến).
2. `ORIGINAL_DIALOGUE`: thoại đúng ngôn ngữ mà nhân vật nói ở cảnh phim (có thể code-switch).
3. `DUB_VARIANT`: bản lồng tiếng cho thị trường phát hành, vẫn trỏ về `DIALOGUE_ID` gốc.
4. `SUBTITLE_VARIANT`: phụ đề đã dịch và đặt timecode riêng.

**Không dịch từng chữ một cách máy móc.** Xưng hô, kính ngữ, mức độ lịch sự, cách gọi tên và khẩu ngữ phải đúng quan hệ xã hội, tuổi, nghề, địa phương, thời điểm và tình huống. Không tự đổi người nói khi chuyển ngữ.

### Ví dụ đa quốc gia

```yaml
scene_id: S01E03_SC008
setting: {country: JP, region: Tokyo, year: 2026}
characters:
  - {character_id: CHAR_001, origin: VN, languages: [vi-VN, ja-JP]}
  - {character_id: CHAR_002, origin: JP, languages: [ja-JP, en-US]}
dialogue_event:
  dialogue_id: DIA_S01E03_SC008_005
  speaker_char_id: CHAR_001
  listener_char_ids: [CHAR_002]
  language: ja-JP
  social_register: polite_colleague
  intent: "Lan xin đồng nghiệp giúp kiểm tra tài liệu"
```

**Duyệt văn hóa 2 lần:** trước khi khóa script và sau khi khóa thoại/âm thanh theo từng ngôn ngữ. Tài liệu chưa thể xác minh phải có trạng thái `UNCERTAIN`, không đoán chắc.


---

## 3. KIẾN TRÚC 3 CẤP VÀ 20 CÔNG ĐOẠN

**Ba vòng quản lý:** `SERIES` khóa thế giới/cốt truyện → `EPISODE` khóa mạch tập và timeline → `SHOT` khóa từng hành động và tài sản; thêm `SEQUENCE` làm cấp nghiệm thu nối giữa shot và episode.

| Pha | Bước | Đầu vào chính | Đầu ra chính | Điều kiện chuyển bước |
|---|---|---|---|---|
| A. Story & World | 01. Chọn thể loại, phong cách, thị trường | Ý tưởng | `PROJECT_BRIEF` | Mục tiêu, format, giới hạn rõ |
| A | 02. Quốc gia, văn hóa, ngôn ngữ | Ý tưởng, nhân vật | `COUNTRY_CULTURE_BIBLE` | Phân biệt quốc gia bối cảnh và người nói; điểm chưa chắc cần duyệt |
| A | 03. Series Bible và season arc | Brief | `SERIES_BIBLE`, `SEASON_OUTLINE` | Không mâu thuẫn thời gian/luật thế giới |
| A | 04. Kịch bản từng tập | Bible, outline | `EPISODE_SCRIPT`, thoại có `DIALOGUE_ID` | Mỗi câu có người nói, ngôn ngữ, ý nghĩa; nhịp/thời lượng hợp lý |
| B. Master Assets | 05. Character Master 360° | Character Bible | Turnaround, expressions, poses, variations | Duyệt nhiều góc đúng **một người**, nhận dạng ổn định |
| B | 06. Environment Master | World/Culture Bible | Floor plan, elevations, multiview, camera map | Đúng hình học, vị trí cửa/đồ, thời đại |
| B | 07. Costume/Prop/Voice Masters | Character/Story | Trang phục, đồ vật, voice casting | Mỗi item đúng ID, phiên bản, chủ sở hữu |
| B | 08. Style & Motion Bible | Brief/refs | `STYLE_BIBLE`, `MOTION_BIBLE` | Phong cách, chuyển động và camera được chuẩn hóa |
| C. Direction | 09. Acting & Interaction | Script, refs | `ACTING_BEATS`, `INTERACTION_GRAPH` | Đúng người hành động, nhìn, nói, nghe, phản ứng |
| C | 10. Storyboard/Layout/Blocking | Script/master | `SHOT_LIST`, `CAMERA_BLOCKING` | Vị trí, hướng, trục máy và chuyển động logic |
| C | 11. Previs & Animatic | Storyboard, thoại tạm | `ANIMATIC`, temp audio | Tường thuật, nhịp phim, thời lượng hợp lý |
| C | 12. Shot Package | Masters, animatic | `SHOT_PACKAGE`, `DIALOGUE_BINDING` | Mọi reference và tag ánh xạ đúng |
| D. AI Production | 13. Kiểm tra AI/cú pháp reference | Shot package và AI đang dùng | `AI_CAPABILITY_TEST` | Chế độ thật sự hỗ trợ asset phù hợp; test đạt |
| D | 14. Keyframe, pose và video | Shot package đã duyệt | `RAW_CLIP`, `GENERATION_LOG` | Không tự coi prompt là kết quả |
| D | 15. Shot identity/motion/dialogue QC | Video và âm thanh thực | `VERIFIED_CLIP`, `SHOT_QC` | Đúng người, đúng giọng, mượt, continuity |
| D | 16. Sequence QC / pickup shot | Nhiều clip đã duyệt | `SEQUENCE_ASSEMBLY`, `PICKUP_LIST` | Nối cảnh, hành động, nhịp, thoại không đứt |
| E. Post | 17. Voice/ADR/Localization | Script + cut thực | `DIALOGUE_AUDIO`, variants | Đúng người nói, ngôn ngữ, bản thu, timecode |
| E | 18. Edit/Compositing/Color | Sequence, shots | `FINE_CUT`, `COLOR_MASTER` | Không lỗi khung hình, dựng, hình học hoặc màu |
| E | 19. Sound/Music/Mix/Subtitles | Voice, SFX, edit | `AUDIO_MIX`, `SUBTITLES` | Nghe rõ, lip-sync đủ tốt, phụ đề khớp speaker |
| F. Final | 20. Final QC/Master/Archive | Phim hình/tiếng thực | `FINAL_MASTER`, báo cáo, tài liệu lưu | Không còn Hard Fail; người duyệt xác nhận |

**Lưu ý về thứ tự:** Thoại tạm, nhạc và âm thanh sơ bộ bắt đầu từ bước 11 để kiểm soát nhịp; bước 17 là hoàn thiện/thu bù và bản địa hóa sau khi đã biết timing thực của clip. Một số công đoạn song song được phép nếu đầu vào đã khóa phiên bản.


---

## 4. CHARACTER TAG SYSTEM — DANH TÍNH VÀ REFERENCE BINDING

### Quy tắc định danh

Một nhân vật = một `CHARACTER_ID` cố định từ đầu đến cuối; **tên gọi là nhãn hiển thị, không phải khóa chính**.

| Tag nội bộ | Nhân vật mẫu | Vai trò |
|---|---|---|
| `@CHAR_001` | Lan | Nữ chính |
| `@CHAR_002` | Minh | Nam chính |
| `@CHAR_003` | Ông Khang | Phản diện |
| `@CHAR_004` | An | Nhân vật phụ |
| `@CHAR_005` | Robot K-7 | Nhân vật phi con người |

Ví dụ biến thể theo câu chuyện:

- `@CHAR_001` = danh tính gốc Lan.
- `@CHAR_001:COSTUME_A` = áo mưa xanh.
- `@CHAR_001:COSTUME_B` = trang phục chiến đấu.
- `@CHAR_001:AGE_45` = Lan ở tuổi 45.
- `@CHAR_001:STATE_INJURED` = Lan bị thương.

**Biến thể không tạo ra nhân vật mới.** Các mã trên là ký hiệu chuẩn do workflow tự quy định; công cụ AI bên ngoài không tự hiểu nếu không kèm mô tả/reference thích hợp.

### Character Registry — một hồ sơ duy nhất

```yaml
character_id: CHAR_001
canonical_name: Lan
role: protagonist
identity_version: V01
reference_pack: REF_CHAR_001_V01
voice_id: VOICE_001
body_and_face:
  age_at_start: 29
  hairstyle: "black, chin-length, straight"
  distinctive_mark: "small scar above right eyebrow"
  silhouette: "slim adult build"
character_identity_lock:
  - face_structure
  - body_proportions
  - distinct_marks
approved_costumes:
  - COSTUME_001_A
  - COSTUME_001_B
current_state:
  costume: COSTUME_001_A
  left_hand_prop: PROP_001
approval_status: APPROVED
```

**Reference Pack** nên có: chính diện, 3/4 trái/phải, toàn thân, các biểu cảm và tư thế cơ bản, phục trang, bối cảnh ánh sáng đa dạng (nếu cần). Từng tài sản có tên, phiên bản, trạng thái duyệt. Không dùng các ảnh sinh ngẫu nhiên chưa duyệt làm bộ nhận dạng chính.

### Hai tầng TAG không được nhầm lẫn

**Tầng A — Internal Identity:** `@CHAR_001`, `@LOC_001`, `@PROP_001`, `@VOICE_001` do workflow kiểm soát xuyên dự án.

**Tầng B — AI Asset Reference:** `@Image1`, `@Image2`, `@Video1` **chỉ là ví dụ cú pháp** nếu AI/phiên bản đang dùng thực sự hỗ trợ và đã tải đúng tệp. Vị trí ảnh có thể thay đổi theo mỗi shot.

Ví dụ:

| Shot | Nội bộ | Tham chiếu trên AI trong lượt đó |
|---|---|---|
| Shot 15 | `@CHAR_001` = Lan | `@Image1` = ảnh Lan |
| Shot 15 | `@CHAR_003` = Khang | `@Image2` = ảnh Khang |
| Shot 16 | `@CHAR_003` = Khang | `@Image1` = ảnh Khang |
| Shot 16 | `@CHAR_001` = Lan | `@Image2` = ảnh Lan |

**Không bao giờ mặc định** `@CHAR_001 == @Image1`. Mỗi lượt phải kiểm tra bảng ánh xạ. Nếu AI không có cú pháp tag ảnh, dùng cách đính kèm reference và mô tả tương ứng theo giao diện thực tế.

### Tag mở rộng cho thế giới phim

| Loại | Ví dụ |
|---|---|
| Nhân vật | `@CHAR_001` |
| Trang phục | `@COSTUME_001_A` |
| Đạo cụ | `@PROP_001` |
| Địa điểm | `@LOC_001` |
| Giọng nói | `@VOICE_001` |
| Phong cách hình | `@STYLE_001` |
| Chuyển động | `@MOTION_001` |
| Scene / Shot | `@SCENE_015`, `@SHOT_003` |

### Character Binding cho từng shot

Một shot có từ hai người trở lên phải chỉ ra **WHO / WHERE / WHAT / WHEN / WITH WHOM**:

```yaml
shot_id: S01E01_SC015_SH003_V01
characters:
  - id: CHAR_001
    reference_id: REF_CHAR_001_V01
    ai_asset_in_this_generation: Image1
    position: screen_left
    wardrobe: COSTUME_001_A
    props:
      right_hand: PROP_SWORD_001
    action: "single controlled forward sword strike"
  - id: CHAR_002
    reference_id: REF_CHAR_002_V01
    ai_asset_in_this_generation: Image2
    position: screen_right
    wardrobe: COSTUME_002_A
    props:
      left_hand: PROP_FLASHLIGHT_001
    action: "one backward reaction step"
timing:
  - "00-02s: CHAR_001 raises sword; CHAR_002 watches"
  - "02-04s: CHAR_001 strikes; CHAR_002 steps backward"
  - "04-06s: CHAR_001 stops; CHAR_002 stabilizes"
camera: "stable medium-wide, both visible"
constraints:
  - "Do not swap faces, costumes, roles or props"
  - "Preserve screen direction and body continuity"
```

Tag phải đi kèm **hành động và chủ thể rõ ràng**; không chỉ đưa danh sách nhân vật rồi viết đại từ “anh ấy/cô ấy” mơ hồ.

### Liên kết thoại và tương tác (cơ bản; xem chương 9 để khóa đầy đủ)

```yaml
dialogue_id: DIALOGUE_015
speaker: CHAR_001
voice: VOICE_001
text: "Anh phải rời khỏi đây!"
interaction:
  actor: CHAR_001
  recipient: CHAR_002
  type: LOOK_AT_AND_WARN
  target_screen_position: right
```

Phim nhiều nhân vật phải theo dõi cả **Character Interaction**: ai nhìn ai, ai chạm ai, ai trao đạo cụ cho ai, ai bắt đầu hành động và ai phản ứng. Với cảnh phức tạp, chia thành các shot có ít mục tiêu hơn.

### Pre-flight + Post-flight validation

**Trước khi tạo:** `CHAR_ID` tồn tại → đúng variant/costume → đúng ảnh reference → mapping image/character chuẩn → mỗi hành động và lời thoại gắn đúng nhân vật → giới hạn đầu vào tương thích nền tảng AI.

**Sau khi tạo:** xem video thật → có đúng người không → có đổi mặt không → đúng tay/đạo cụ không → đúng người nói/hành động không → vị trí/hướng có hợp lý không → frame cuối có nối được shot sau không.

Nếu sai mapping trước khi tạo: **STOP**. Nếu sai danh tính hoặc hành động quan trọng sau khi tạo: **REGENERATE hoặc sửa shot**, không tự động duyệt.

---

---

## 5. MASTER ASSET DESIGN 360° — ĐÚNG NHÂN VẬT, BỐI CẢNH, ĐẠO CỤ

### Character Master — bắt buộc với nhân vật chính/tái xuất

Tạo **một thiết kế chuẩn**, sau đó từ thiết kế đã duyệt phát triển thành nhiều góc; không sinh độc lập các góc rồi giả định chúng cùng một người.

- `IDENTITY_MASTER`: khuôn mặt, cấu trúc đầu, tóc, tỷ lệ cơ thể, silhouette, dấu hiệu nhận dạng.
- `TURNAROUND`: chính diện, sau lưng, profile trái/phải, 3/4 trái/phải, toàn thân; các góc bổ sung khi cần.
- `EXPRESSION_SHEET`: trung tính, vui, buồn, giận, sợ, mệt, các biểu cảm đặc trưng.
- `POSE_SHEET`: đứng, ngồi, đi, chạy, quay đầu, cầm đạo cụ; vị trí tay thuận.
- `COSTUME_VARIANTS`: outfit theo cảnh và trạng thái (rách, ướt, bẩn, thay mới...).
- `AGE/ERA_VARIANTS`: phiên bản theo thời gian vẫn dùng chung `CHAR_ID` nhưng `LOOK_VARIANT_ID` riêng.
- `VOICE_MASTER`: tuổi giọng, chất giọng, tốc độ, accent, ngôn ngữ, mẫu phát âm; phiên bản lồng tiếng.
- `APPROVAL`: tệp gốc/nguồn, người duyệt, thời điểm, phiên bản, thay đổi được cho phép.

Với live-action chân thực, có thể cần nhiều ảnh reference chụp cùng tạo hình và ánh sáng khác nhau; với 3D nếu có mô hình 3D chính thức thì xuất các góc từ cùng model sẽ giảm sai hình học. Bộ ảnh đa góc **không tự động đảm bảo** AI giữ nhân vật trong chuyển động; vẫn cần video test.

### Environment Master — khóa bố trí không gian

- `FLOOR_PLAN`: mặt bằng nhìn từ trên xuống, tỷ lệ và cửa ra vào.
- `ELEVATIONS`: từng bức tường, cửa sổ, cầu thang, kiến trúc quan trọng.
- `MULTI_VIEW`: toàn cảnh bốn hướng, các góc chủ đạo, trần/sàn nếu cần.
- `LANDMARK_MAP`: vị trí đồ đạc cố định, lối đi, vật thể nhận diện.
- `CAMERA_MAP`: vị trí các camera có thể quay, độ cao tương đối, hướng nhìn, trục hành động.
- `LIGHTING_VARIANTS`: ngày/đêm, thời tiết, đèn hiện trường, thay đổi sau sự kiện trong phim.
- `CULTURE/ERA_CHECK`: đúng quốc gia/vùng/niên đại đã khóa.

**Với cảnh có camera chạy dài, nhiều phòng hoặc tương tác chính xác:** bổ sung layout 3D sơ bộ, model không gian, sơ đồ độ sâu, blocking và mô phỏng camera khi khả thi. Đây là reference để định hướng, không phải bảo đảm mô hình video tái tạo chính xác 3D.

### Prop Master — vật thể liên tục

Mỗi đạo cụ quan trọng có `PROP_ID`, ảnh nhiều góc, kích thước tương đối, vật liệu, trạng thái (nguyên vẹn/hỏng/ướt...), nơi để, người sở hữu/đang cầm, tay cầm và mốc chuyển giao. Ví dụ `@PROP_COMPASS_001` ban đầu trong tay trái `@CHAR_001`, sau trao cho `@CHAR_002` phải có **sự kiện chuyển quyền sở hữu** rõ ràng.

### Phân tầng để tránh chi phí quá lớn

| Mức | Tài sản | Bộ tham chiếu |
|---|---|---|
| HERO | Nhân vật chính, bối cảnh thường xuyên, props trung tâm | Đa góc sâu + trạng thái/biểu cảm + test chuyển động |
| SUPPORTING | Nhân vật phụ tái xuất, bối cảnh xuất hiện vài tập | Các góc cần dùng + 1–2 biến thể + test phù hợp |
| BACKGROUND | Quần chúng, đạo cụ thoáng qua | Reference tối thiểu đúng phong cách, không bắt buộc turnaround 360° |

**Cổng Master Approval:** Cảnh nào phụ thuộc hero assets mà những tài sản ấy chưa duyệt thì không được sản xuất hàng loạt.


---

## 6. CHARACTER PERFORMANCE & INTERACTION GRAPH

Bộ nhận dạng không làm nhân vật tự diễn xuất tốt. Với mỗi scene, có `ACTING_BEATS`: mục tiêu diễn xuất, cảm xúc đầu/cuối, ánh mắt, nhịp thở, cử chỉ, người tương tác, ý đồ và cường độ biểu cảm. Không gán cảm xúc chỉ bằng một từ khóa chung cho cả cảnh.

### Interaction Graph (quan hệ trong thời gian)

```yaml
scene_id: S01E01_SC015
beats:
  - beat_id: BEAT_01
    actor_char_id: CHAR_001
    action: LOOK_AT
    recipient_char_id: CHAR_002
    start: 0.0
    end: 1.5
  - beat_id: BEAT_02
    actor_char_id: CHAR_001
    action: SPEAK
    dialogue_id: DIA_S01E01_SC015_001
    listener_char_ids: [CHAR_002]
    start: 1.5
    end: 4.0
  - beat_id: BEAT_03
    actor_char_id: CHAR_002
    action: REACTION_SILENT
    trigger_dialogue_id: DIA_S01E01_SC015_001
    start: 2.0
    end: 4.0
```

Đối với cảnh đánh nhau, ôm, bắt tay, trao đồ, ngồi cùng bàn, tiếp xúc vật thể: mô tả **ai thực hiện, ai nhận, tay nào, vị trí nào và thời điểm nào**. Với cảnh đông người hoặc prompt liên tục bị nhầm, ưu tiên chia thành shot đơn người, reverse shot và reaction shot nhưng vẫn giữ mạch không gian/âm thanh.

**Hard Fail diễn xuất:** một nhân vật làm thay hành động cốt truyện của người khác; phản ứng xảy ra trước thông tin kích hoạt mà không có chủ ý nghệ thuật; tay/đạo cụ chuyển nhầm người.


---

## 7. LAYOUT, CAMERA BLOCKING, PREVIS & ANIMATIC

**Trước khi tốn lượt AI video:** dựng sơ đồ người và đồ vật trong không gian, quy hoạch camera theo shot, dựng animatic (ảnh tĩnh/stills + thoại tạm) và xem như một phân đoạn thật.

Camera Bible cần có: `SHOT_SIZE` (wide/medium/close-up), `EYE_LINE`, `SCREEN_DIRECTION`, `ACTION_AXIS`, `LENS_LOOK`, `CAMERA_HEIGHT`, `CAMERA_PATH`, `CAMERA_SPEED_PROFILE`, `SHOT_DURATION`, `CUT_POINT`. Tham chiếu máy thật gồm tripod, dolly, truck, pan, tilt, crane, tracking, handheld có kiểm soát.

- **Dolly ≠ Zoom:** dolly làm thay đổi tương quan phối cảnh; zoom thay đổi cỡ hình theo tiêu cự. Khi muốn máy di chuyển vật lý, chỉ rõ đường đi và parallax.
- **24 fps** có thể là chuẩn timeline thẩm mỹ của dự án; không có nghĩa AI sẽ mô phỏng shutter/motion blur chính xác chỉ nhờ ghi text.
- **Trục hành động 180°** liên quan hướng nhìn giữa các máy, khác **shutter angle 180°** liên quan phơi sáng.
- Chuyển động máy nên có điểm đầu, đường đi và điểm dừng hoặc tiếp tục có chủ ý; tránh camera bay tự do nếu kịch bản không cần.

### Previs Gate

Animatic phải kiểm tra: shot coverage đủ chưa, thoại có chỗ thở và phản ứng chưa, hành động dài bao nhiêu, camera có vượt trục máy không, ánh sáng/bối cảnh có phù hợp shot tiếp theo không, vị trí cắt có cho phép nối hành động không.

Nếu cảnh thiếu góc phản ứng, shot tay chạm cửa, establishing shot hoặc pickup insert, bổ sung tại bước này trước khi tạo phim chất lượng cao.


---

## 8. MOTION BIBLE — CHUYỂN ĐỘNG MƯỢT VÀ CONTINUITY

### Định nghĩa chất lượng chuyển động theo phong cách

| Phong cách | Tiêu chuẩn chính |
|---|---|
| Live-action | Trọng lượng, quán tính, chuyển trọng tâm, tiếp xúc vật lý, vi biểu cảm, motion blur hợp lý |
| Anime 2D | Key poses rõ, timing/spacing, nét vẽ không morph, hold frames có chủ đích |
| Hoạt hình 2D | Silhouette đọc được, timing nhất quán, không trôi nét |
| Hoạt hình 3D | Animation arcs, anticipation, follow-through, easing, tương tác vật thể |
| Bán hiện thực | Hài hòa giữa vật lý đáng tin và biểu cảm cách điệu |
| Stop-motion | Nhịp từng khung có chủ đích; không ép mượt đến mức mất phong cách |

**Không đánh đồng “mượt” với fps cao.** Video đúng ngôn ngữ chuyển động của phim và không có lỗi hình học quan trọng mới là mục tiêu.

### Motion Pipeline 7 bước

1. **Action Blocking:** chủ thể, vị trí, đường đi, tư thế đầu/cuối, ai tương tác với ai.
2. **Key Poses:** các tư thế mốc đã định; ảnh khung đầu/cuối khi cần.
3. **Timing & Spacing:** thời điểm chuẩn bị, tăng tốc, giảm tốc, dừng và phản ứng.
4. **Camera Choreography:** trục quay, hướng màn hình, loại chuyển động máy.
5. **Motion Reference:** clip tham chiếu nếu nền tảng hỗ trợ; không giả định luôn có.
6. **Generate:** shot có mục tiêu vừa sức mô hình; tránh nhồi quá nhiều hành động nối tiếp.
7. **Motion QC:** xem 1×, xem vùng nhanh/chỗ chạm vật thể, đối chiếu trạng thái đầu/cuối.

**Với cảnh phức tạp:** Chia thành nhiều shot có điểm cắt dựng hợp lý thay vì yêu cầu một clip thực hiện nhiều hành động lớn. Không dùng nội suy frame/upscale như giải pháp mặc định cho lỗi động học; nó có thể gây ghosting, biến dạng hoặc phá nét anime.

### Continuity giữa shot

Ghi trước và sau mỗi shot:

- Vị trí nhân vật; hướng thân/ánh mắt; hướng di chuyển trên màn hình.
- Tay trái/phải giữ gì; trạng thái cửa, vũ khí, quần áo, vết thương.
- Trạng thái hành động (đang bắt đầu, đang thực hiện, hoàn tất).
- Góc máy và điểm cắt.
- Khung hình cuối đã **quan sát thật**, không chỉ hình dung trong prompt.

Ví dụ: Shot A Lan bước đến cửa → Shot B Lan đẩy cửa → Shot C Lan đi vào. **Không bắt buộc frame A cuối giống frame B đầu từng pixel** vì có thể đổi góc; nhưng logic động tác, trạng thái cửa, tay cầm la bàn và hướng di chuyển phải phù hợp.

**Các kỹ thuật dựng:** match-on-action, reaction shot, cutaway, shot chi tiết và âm thanh nối cảnh. Chỉ kéo dài video từ frame cuối khi thực sự cần một chuyển động liên tục cùng bối cảnh/góc máy.

---

---

## 9. DIALOGUE OWNERSHIP & VOICE LOCK — KHÔNG NHẦM LỜI THOẠI

> **Nguyên tắc bất di bất dịch:** Một câu thoại không được “thuộc về người gần camera”, “người đang há miệng” hoặc nhân vật được nhắc đến trong câu. **Chủ sở hữu câu thoại luôn là `SPEAKER_CHAR_ID` trong `DIALOGUE_REGISTRY`.** Không được tự ý gán lại người nói để khớp video lỗi.

### 9.1. Sáu lớp khóa lời thoại

1. **Speaker Identity Lock:** Mỗi sự kiện thoại có `DIALOGUE_ID` bất biến và `SPEAKER_CHAR_ID` trỏ tới `CHARACTER_REGISTRY` đã duyệt.
2. **Voice Casting Lock:** Mỗi `CHAR_ID` có một `VOICE_PROFILE_ID` ổn định (có thể có biến thể theo tuổi/cốt truyện/thị trường được duyệt). `VOICE_ASSET_ID` trỏ đúng bản thu gắn với profile.
3. **Language Lock:** Từng câu ghi ngôn ngữ (ví dụ `ja-JP`, `vi-VN`, `en-US`), phương ngữ, kính ngữ, mức độ thành thạo, cách phát âm tên riêng; không suy từ quốc gia bối cảnh.
4. **Timing Lock:** Từng câu có `START_TC`/`END_TC`, đoạn ngắt, ngắt lời, chồng thoại, tốc độ, cảm xúc; timecode chuẩn theo bản dựng đã duyệt.
5. **Spatial & Mouth Lock:** Ghi ai đang ở trên màn hình, vị trí, ai là người nghe, ai phải **chuyển động miệng**, ai phải **ngậm miệng**, câu off-screen/voiceover/phone/PA (loa) có nguồn âm nào.
6. **Playback & QC Lock:** Nghe/nhìn video thật ở cấp shot, sequence và master; nếu giọng/lời/khẩu hình gán sai người → `HARD_FAIL_SPEAKER_SWAP`.

### 9.2. DIALOGUE REGISTRY — nguồn dữ liệu duy nhất

Mỗi câu thoại là một **event có ID riêng**. Không đánh số lại hoặc đổi người nói khi chia shot; thay đổi lớn phải có phiên bản và ảnh hưởng được ghi nhận.

```yaml
# DIALOGUE_REGISTRY — ví dụ minh họa
scene_id: S01E01_SC015
dialogue_id: DIA_S01E01_SC015_003
speaker_char_id: CHAR_001                # LAN, KHÔNG THAY
listener_char_ids: [CHAR_002]          # MINH
line_type: IN_SCENE                     # thoại trong bối cảnh phim
language: vi-VN
original_text: "Anh phải rời khỏi đây!"
intent: "Lan cảnh báo Minh về nguy hiểm"
emotion: urgent_but_controlled
social_register: familiar
voice_profile_id: VOICE_CHAR_001_MAIN_V01
voice_asset_id: AUD_DIA_S01E01_SC015_003_V02
shot_ids: [S01E01_SC015_SH004, S01E01_SC015_SH005]
start_tc: "00:12:08:10"               # HH:MM:SS:FF trong episode timeline
end_tc: "00:12:10:18"
timecode_fps: 24
speaker_visible: true
speaker_lips_visible: true
listener_visible: false
lip_sync_required: true
audio_source: "recorded_voice_or_approved_tts"
approval_status: APPROVED
```

**Lưu ý timecode:** `HH:MM:SS:FF` phải ghi kèm fps và thống nhất non-drop/drop-frame khi phù hợp. Có thể quản lý thêm thời gian tính theo giây để tránh nhầm số frame trong các dự án trộn fps. Timecode ví dụ không phải kết quả đo thực.

**Không sửa cốt truyện bằng cách gán câu thoại của Lan cho Minh**, dù AI video đã tạo ra khuôn miệng Minh đang cử động. Phải sửa shot, xử lý off-screen hợp lý được duyệt hoặc tái tạo video/lip-sync.

### 9.3. CHARACTER → VOICE PROFILE → VOICE TAKE

```text
CHAR_001 (Lan)
  └── VOICE_CHAR_001_MAIN_V01
       ├── LANGUAGE: vi-VN [giọng phù hợp nhân vật]
       ├── LANGUAGE: ja-JP [nếu diễn viên/AI hỗ trợ đã được thử]
       └── AUDIO TAKES
            ├── DIA_..._001_TK01.wav  (REJECTED)
            └── DIA_..._001_TK02.wav  (APPROVED)

CHAR_002 (Minh)
  └── VOICE_CHAR_002_MAIN_V01
       └── DIA_..._002_TK03.wav (APPROVED)
```

- Dùng giọng khác biệt và nhất quán theo nhân vật; **cấm dùng cùng một voice asset cho hai nhân vật** trừ khi câu chuyện có lý do được duyệt (giả giọng, robot chung tổng hợp...).
- Khi thay diễn viên/giọng nhân tạo, tạo `VOICE_PROFILE_V02`, xác định phạm vi thay đổi và rà lại cả tập/series có liên quan.
- Phim đa ngữ có thể cần voice actor/voice model khác cho từng thị trường, nhưng vẫn giữ `CHAR_ID` và mapping `DIALOGUE_ID` xuyên phiên bản; không khẳng định cùng một mô hình giữ được timbre chuẩn ở mọi ngôn ngữ nếu chưa thử.
- `VOICE_REFERENCE` chỉ dùng nguồn có quyền sử dụng/đồng ý thích hợp. Không tự nhận giọng người thật không được phép sử dụng.

### 9.4. AUDIO ROUTING — định tuyến tiếng trong phân cảnh

```text
EPISODE SCRIPT + DIALOGUE REGISTRY
       ↓ kiểm tra SPEAKER_CHAR_ID / LANGUAGE / VOICE_PROFILE_ID
VOICE CAST / PHIÊN BẢN BẢN THU THEO DIALOGUE_ID
       ↓ duyệt từng take + đặt tên file mang CHAR_ID
TIMECODED DIALOGUE / DIALOGUE EDIT
       ↓ ràng vào shot xuất hiện người nói và loại line
ON-SCREEN LIP-SYNC / OFF-SCREEN AUDIO / PHONE / VOICEOVER
       ↓ nghe & xem phản ứng đúng nhân vật
SEQUENCE MIX + DIALOGUE QC
       ↓
MASTER + LOCALIZED VARIANTS (DUYỆT RIÊNG)
```

Không nên để AI dựng phim tự suy luận người nói từ thứ tự câu hoặc tên file kiểu `voice1.wav`. Sử dụng ID gắn người nói trong tên file và metadata; kiểm tra nghe bằng tai người thật.

**Quy ước tên file:** `S01E01_SC015_DIA003_CHAR001_vi-VN_TK02_APPROVED.wav`. Tên file giúp tra cứu; bản ghi chính thức vẫn là `DIALOGUE_REGISTRY`.

### 9.5. Quy tắc dựng cảnh hai hoặc nhiều người đang nói

| Tình huống | Speaker | Ai cần lip-sync? | Ai phải phản ứng? | Quy tắc QC |
|---|---|---|---|---|
| Lan nói, Minh nghe trong shot hai người | `CHAR_001` | Lan; Minh không vô cớ nhép miệng theo lời Lan | Minh | Không hoán đổi giọng/khuôn miệng |
| Cắt sang cận mặt Minh khi Lan tiếp tục nói | `CHAR_001` | Không bắt Minh nhép miệng; Lan đang nói ngoài hình | Minh phản ứng | Audio Lan tiếp tục xuyên cut |
| Minh trả lời | `CHAR_002` | Minh nếu thấy miệng | Lan nghe | Giọng Minh, không đổi qua giọng Lan |
| Thoại ngoài khung hình (OFFSCREEN) | Nhân vật phát ra lời nói | Không ép miệng người đang ở hình | Người thấy trên hình nghe/phản ứng | Nguồn âm/không gian hợp lý |
| Voiceover/Narration | Người kể theo ID riêng | Không ép miệng nhân vật trên hình | Theo kịch bản | Phân biệt thoại với độc thoại dẫn chuyện |
| Điện thoại/loa | Người bên kia/nhân vật phát loa | Không ép người nghe lip-sync | Người cầm điện thoại nghe | Có thể áp xử lý âm sắc/diegetic sound |
| Hai người nói chồng lời | Hai `DIALOGUE_ID` riêng | Cần xác minh rõ từng người nếu thấy miệng | Theo acting beats | Cho phép overlap có chủ ý, không đảo người |
| Nhân vật chuyển tiếng Việt→Nhật trong một cảnh | Cùng `SPEAKER_CHAR_ID` | Người đó nói, nếu trên hình | Người nghe phù hợp | Gắn ngôn ngữ theo từng câu; giọng có continuity |

**Chiến thuật an toàn cho AI yếu ở multi-speaker:** ưu tiên một người nói trong mỗi shot cận; dựng shot–reverse-shot, reaction shot và thoại off-screen trong bản dựng. Với shot rộng có hai người, nếu AI tạo tiếng/khẩu hình lộn xộn, có thể tạo video không thoại hoặc âm thanh tham chiếu rồi bổ sung ADR/lip-sync theo từng nhân vật. Không hứa rằng chỉnh prompt đơn thuần sẽ giải quyết mọi lỗi.

### 9.6. Pre-flight: kiểm tra trước khi tạo tiếng/video

- [ ] Mọi `DIALOGUE_ID` tồn tại và có đúng **một** `SPEAKER_CHAR_ID` (trừ hệ thống hợp xướng được định nghĩa bằng group ID).
- [ ] Người nói có trong scene hoặc đã được đánh dấu off-screen, narration, phone, PA.
- [ ] `VOICE_PROFILE_ID` khớp `CHAR_ID`, đúng bản duyệt; voice model hỗ trợ ngôn ngữ đang dùng hoặc có phương án bản thu khác.
- [ ] Lời thoại đã có ý nghĩa gốc và văn bản theo ngôn ngữ thoại; không mất ngữ cảnh văn hóa.
- [ ] Có người nghe và beats phản ứng nếu kịch bản yêu cầu.
- [ ] Phân biệt thời lượng dự kiến với timing thực; không ghi timecode giả thành timecode đã đo.
- [ ] Tệp ảnh tham chiếu, người nói trên hình, vị trí và camera đã được xác thực.
- [ ] Không có hai `DIALOGUE_ID` trỏ tới cùng `VOICE_ASSET_ID` khác chủ sở hữu mà không có chấp thuận.
- [ ] Nếu AI native audio không hỗ trợ kiểm soát speaker rõ ràng: chuyển sang workflow video im lặng/ADR hoặc chia nhỏ shot.

### 9.7. Post-flight: kiểm tra sau khi tạo (bắt buộc nghe + xem)

- [ ] So khớp từng câu trong âm thanh thực với `DIALOGUE_REGISTRY`.
- [ ] So giọng thực với mẫu `VOICE_PROFILE_ID` đã duyệt; không đổi giọng giữa cảnh/tập vô lý.
- [ ] Người nào đang nói phải là người có khẩu hình hoặc giọng off-screen hợp lý; không nhầm người trên hình với người đang nói.
- [ ] Miệng người nghe không cử động theo lời nhân vật khác, trừ chủ ý diễn xuất rõ.
- [ ] Timing bắt đầu/kết thúc, ngắt lời, overlap phù hợp video và phụ đề.
- [ ] Câu nói đúng ngôn ngữ, phát âm tên riêng, địa danh, quan hệ xưng hô.
- [ ] Cắt shot/camera không làm giọng nhảy nhân vật; âm lượng/vị trí âm/room tone liên tục.
- [ ] Mỗi phiên bản dub/subtitle được duyệt độc lập; không đổi speaker do dịch thuật.

**Hard Fail thoại:** `SPEAKER_SWAP`, `WRONG_VOICE`, `WRONG_LINE_OWNER`, `WRONG_LANGUAGE_CRITICAL`, `LIPSYNC_MISASSIGNED`, `UNCLEAR_OVERLAP_CRITICAL`, `DIALOGUE_MEANING_CHANGED_CRITICAL`.

### 9.8. Ví dụ hai người nói và người nghe không bị nhầm

```yaml
scene_id: S01E01_SC015
shot_id: S01E01_SC015_SH004
references:
  CHAR_001: REF_LAN_APPROVED
  CHAR_002: REF_MINH_APPROVED
blocking:
  CHAR_001: {screen_position: left, status: speaking}
  CHAR_002: {screen_position: right, status: listening}
dialogue:
  - dialogue_id: DIA_S01E01_SC015_003
    speaker_char_id: CHAR_001
    listener_char_ids: [CHAR_002]
    voice_profile_id: VOICE_CHAR_001_MAIN_V01
    language: vi-VN
    text: "Anh phải rời khỏi đây!"
    mouth_activity: CHAR_001_ONLY
  - dialogue_id: DIA_S01E01_SC015_004
    speaker_char_id: CHAR_002
    listener_char_ids: [CHAR_001]
    voice_profile_id: VOICE_CHAR_002_MAIN_V01
    language: vi-VN
    text: "Tôi sẽ không bỏ cô lại!"
    mouth_activity: CHAR_002_ONLY
qc:
  fail_if:
    - CHAR_002 speaks dialogue 003
    - CHAR_001 speaks dialogue 004
    - one character uses the other's voice profile
```

Chú ý: các khóa `mouth_activity`, `fail_if` ở đây là **quy ước của workflow**, không phải lệnh kỹ thuật chắc chắn được Muse ở chế độ đang dùng hiểu. Chỉ khi clip được kiểm chứng bằng nghe/nhìn và (nếu cần) ADR/lip-sync hậu kỳ mới duyệt được.


---

## 10. SHOT PACKAGE — GÓI GIAO VIỆC CHO TỪNG AI

Mỗi shot cần tối thiểu các trường:

```yaml
shot_id: S01E01_SC012_SH004_V01
source_script_version: EP01_SCRIPT_V03
visual_style: STYLE_ANIME_001
motion_style: MOTION_ANIME_CINEMATIC_001
characters:
  - character_id: CHAR_001
    identity_reference: REF_CHAR_001_V01
    costume: COSTUME_001_A
location: LOC_LIGHTHOUSE_002
props:
  - id: PROP_COMPASS_001
    owner: CHAR_001
    hand: left
start_state: "Lan standing before closed wooden door"
action: "Lan slowly pushes the door inward"
end_state: "Door partly open; Lan peers into darkness"
camera:
  shot_size: medium
  angle: rear_three_quarter
  movement: subtle_dolly_in
lighting: stormy_night_cold_blue
duration_target_seconds: 6
aspect_ratio: "16:9"
timeline_fps: 24
references:
  character_images: ["REF_CHAR_001_FRONT.png", "REF_CHAR_001_3Q.png"]
  location_image: "REF_LOC_LIGHTHOUSE_002.png"
  first_frame: "KEYFRAME_START_V01.png"
  end_frame: "KEYFRAME_END_V01.png"
  motion_video: null
continuity_in: "compass in left hand; door closed"
continuity_out: "compass still in left hand; door partly open"
dialogue_binding:
  dialogue_ids: [DIA_S01E01_SC012_001]
  speaker_char_ids: [CHAR_001]
  voice_profile_ids: [VOICE_CHAR_001_MAIN_V01]
  line_type: ON_SCREEN
  lip_sync_required: true
  dialogue_registry_version: DIA_REG_V03
review_status: PENDING
```

**Chuyển sang các chế độ Muse khác:** Film Master Package → Shot Package → `AI Adapter` (nghĩa là **cách soạn prompt/tham chiếu theo nền tảng**, không nhất thiết là phần mềm) → tải tài sản thật lên AI → xác nhận thứ tự ảnh/video → tạo clip → lưu kết quả và kiểm định.

### Các chế độ sản xuất khi nền tảng hỗ trợ

| Chế độ | Dùng trong trường hợp |
|---|---|
| Text-to-Video | Thử ý tưởng, cảnh không có nhân vật cố định |
| Image-to-Video | Giữ tạo hình khung đầu |
| First/Last Frame | Cần kiểm soát trạng thái đầu và cuối |
| Multi-Reference | Cảnh nhiều nhân vật/bối cảnh/đạo cụ |
| Motion/Video Reference | Hành động/camera phức tạp |
| Video Extension | Kéo dài đoạn liên tục đã duyệt |

**Cảnh báo:** Các nền tảng/phiên bản có cú pháp, giới hạn số reference và tính năng khác nhau; **không coi `@Image1`, `@Video1` hoặc bất cứ tính năng nào là phổ quát**. Khi không hỗ trợ, dùng chế độ khả dụng nhất và kiểm duyệt tương ứng. Không nền tảng nào bảo đảm giữ nhân vật/chuyển động hoàn hảo chỉ nhờ prompt.

---

### Bắt buộc thêm `SPEAKER_BINDING` cho shot có thoại

Bản shot package phải có `dialogue_ids`, `speaker_char_ids`, `voice_profile_ids`, `language`, `line_type`, `lip_sync_required`, `audio_asset_id` khi đã có bản thu; và `dialogue_registry_version`. Nếu shot không có thoại thì ghi `dialogue_ids: []` và `speaker_binding: NONE`, tránh AI tự tạo lời nói ngoài kịch bản.


---

## 11. MUSE CAPABILITY MATRIX — KIỂM THỬ ĐÚNG CHẾ ĐỘ MUSE

Với **mỗi tài khoản Muse, phiên bản và chế độ Muse cụ thể**, phải chạy bài thử khả năng trước khi dùng sản xuất chính thức. **Không suy ra tính năng chỉ từ tên website hoặc prompt mẫu.** `muse.ai` được người dùng cung cấp nhưng năng lực tạo video và API/kiểu reference trong môi trường của người dùng chưa được kiểm chứng trong tài liệu này.

| Năng lực | Bài test thực tế | Khi không đạt/không hỗ trợ |
|---|---|---|
| Character ref | Một nhân vật 5 góc, biến đổi ánh sáng | Khóa keyframe tốt hơn/chuyển AI hỗ trợ ref |
| Multi-character binding | Hai người đổi vị trí, trao đạo cụ | Chia shot, compositing, ref per speaker |
| Environment consistency | Cùng phòng từ nhiều góc | Layout/previs/ảnh tham chiếu riêng theo góc |
| Motion/camera control | Theo camera dolly, tracking, nhân vật đi | Motion reference hoặc đổi cách dựng |
| First/last frame | Đúng trạng thái đầu/cuối | Chia shot, dùng điểm cắt hành động |
| Native audio / speaker control | Hai người thay phiên nói | Xuất clip không thoại + ADR/lip-sync hậu kỳ |
| Multilingual voice | Một nhân vật nói hai ngôn ngữ | Bản thu/phần mềm giọng phù hợp và duyệt riêng |
| Video extension | Nối 2 clip không đổi nhân vật | Dựng shot mới, match-on-action |
| Export/format | File đúng FPS, âm thanh, độ dài | Transcode có QC và hậu kỳ kiểm định |

Mỗi bài thử lưu `MODEL_VERSION`, `MODE`, `REFERENCES_USED`, `PROMPT`, `OUTPUT`, `ERRORS`, `HUMAN_DECISION`, `DATE`. Chỉ dùng khả năng được đánh dấu `VERIFIED` ở đúng bối cảnh kiểm tra, không coi nó là bảo đảm cho mọi cảnh.

**Quy trình chuyển AI:** `Internal Shot + Master Assets` → `Platform capability checklist` → `Asset upload` → `Reference mapping verification` → `Platform-tailored prompt` → `Video/audio outcome` → `QC`. Tag `@Image1` chỉ được dùng nếu đúng nền tảng và lượt tạo hỗ trợ dạng ấy; không gán cứng `CHAR_001 = @Image1` qua toàn series.


---

## 11A. TÍCH HỢP 4 SKILL MUSE VÀO PIPELINE CHÍNH — BẢN V3.4

**Trạng thái tích hợp:** đã phân tích nội dung `SKILL.md` của bốn kho GitHub, rồi **chuyển các nguyên tắc phù hợp thành quy tắc sử dụng trong tài liệu**. Không cài mã bên thứ ba, không bật API, không tạo video tự động và không cấp quyền tài khoản.

### 11A.1. Bốn nguồn và phạm vi ứng dụng chính xác

| Nguồn | Phần áp dụng từ skill | Bổ sung/bảo vệ của workflow V3.4 |
|---|---|---|
| [masonmosen/muse-video-prompt-skill](https://github.com/masonmosen/muse-video-prompt-skill/blob/master/SKILL.md) | Prompt phân đoạn có nhịp thời gian, thiết kế chuyển động/camera, tạo clip ngắn, nối đoạn và trích khung hình để kiểm tra | Không lấy lời hứa “giữ mặt” từ prompt. Chỉ nối snapshot khi **cùng một hành động liên tục**; quay góc mới phải tạo shot mới. Không lấy snapshot làm bằng chứng continuity khi chưa kiểm tra. |
| [sonlovinbot-team/Muse-animated-short-film](https://github.com/sonlovinbot-team/Muse-animated-short-film/blob/main/SKILL.md) | Character sheet, story bible, keyframe, prompt theo cảnh, kiểm tra khung hình/tỷ lệ, âm thanh gốc, chuẩn hóa clip trước ghép | Phim dài gồm nhiều **scene**, mỗi scene gồm nhiều **shot**; 10 giây là độ dài clip sản sinh tham khảo chứ **không phải độ dài của scene**. Quy tắc frame cuối = frame đầu chỉ dùng với nối hành động thật sự, không áp đặt cho mọi kiểu cắt phim. |
| [LuoJiangYong/muse-video-skill](https://github.com/LuoJiangYong/muse-video-skill/blob/main/SKILL.md) | Đoàn phim ảo sáu vai trò, Creative Package, art direction, storyboard, biên dịch prompt theo mô hình, khâu duyệt đạo diễn | Dùng sáu vai trò làm quy trình tư duy/đầu ra trên ChatGPT; không tự nhận là đã thực thi script, dựng video hoặc chạy bất kỳ model compiler nào khi chưa làm thật. Quy tắc duyệt từng scene A/B/C của người dùng **luôn có ưu tiên cao hơn fast-track**. |
| [czg86389-hub/muse2api](https://github.com/czg86389-hub/muse2api) | Gateway FastAPI cục bộ, API chat/ảnh/video, account pool, task poll và media URL; từ source đọc được nhưng browser driver cần nghiệm thu với tài khoản thật | **Không tự kích hoạt**. Chỉ kết nối loopback; `mock` không phải Muse thật. Tự kiểm tra code/cookie bảo mật, hạn mức, tài khoản, reference video và quyền sử dụng trước khi sản xuất. |

**Thứ tự ưu tiên khi mâu thuẫn:** Chỉ thị duyệt của người sản xuất → Master đã APPROVED → khóa Identity/Voice/Continuity/Culture → đặc tả shot → kỹ thuật tham khảo của skill. Không áp dụng những mặc định riêng của tác giả skill (ví dụ một giọng địa phương cố định) cho phim đa quốc gia.

### 11A.2. Vai trò sáu người trong “Virtual Film Crew”

- **Showrunner / Director:** quyết định mục tiêu kể chuyện, nhịp phim, cấu trúc scene, xét duyệt creative package.
- **Writer / Script Supervisor:** viết kịch bản, thoại, giữ mạch truyện, chronology, continuity và quan hệ nhân vật.
- **DP / Camera Director:** chọn shot size, lens feel, trục máy, camera path, điểm cut, blocking.
- **Art Director:** Character/Environment/Costume/Prop Master, palette, phong cách 2D/3D/live-action và văn hóa địa phương.
- **VFX / Motion Supervisor:** tư thế đầu/cuối, vật lý tương tác, hiệu ứng, chuyển động phụ, kiểm tra lỗi AI.
- **Sound / Dialogue Supervisor:** voice actor identity, voice take, tiếng nền, âm nhạc, mix, sub Việt/Anh, dub và lip-sync.

Đầu ra của sáu vai trò được hợp nhất vào **Scene Creative Package**. Mỗi lần thay đổi có người chịu trách nhiệm, trạng thái DRAFT/APPROVED và ảnh hưởng tới những shot liên quan.

### 11A.3. Routing: từ ý tưởng đến đúng công đoạn

| Đầu vào | Route | Không được làm |
|---|---|---|
| Ý tưởng phim | Director + Writer → Brief → Series Bible → Country/Culture | Không tạo ngay hàng loạt video |
| Kịch bản đã duyệt | Art + Camera + Script Supervisor → Scene A rồi B | Không sửa âm thầm lời thoại/nhân vật |
| Scene B đã được duyệt | Shot Compiler → Character/Asset Bindings → chọn chế độ Muse đã xác minh | Không gửi prompt nếu thiếu tài sản đã duyệt |
| Video do AI trả về | VFX/Motion + Dialogue QC → khớp shot → dựng sequence → Scene C | Không tuyên bố PASS khi chưa xem/nghe file thật |
| Scene C đã duyệt | Episode Edit → Mix → Sub VI/EN → Episode QC | Không coi scene đã duyệt là master tập nếu chưa nghiệm thu toàn tập |

### 11A.4. MUSE SHOT COMPILER — tạo 1 gói hợp lệ trước khi gửi Muse

**Đầu vào bắt buộc:** `SHOT_ID`, `SCENE_ID`, `STYLE_ID`, `CHARACTER_ID`+Identity Reference, `LOCATION_ID`+Environment Reference, trạng thái hành động đầu/cuối, `CAMERA_PLAN`, `MOTION_BEATS`, `CONTINUITY_IN/OUT`, thời lượng mục tiêu, định dạng hình, cấu hình lời thoại.

**Đầu ra:** `SHOT_PACKAGE_Vxx.md`, `MUSE_PROMPT_Vxx.txt`, bảng `REFERENCE_MAPPING_Vxx`, `MEDIA_MANIFEST`, `QC_EXPECTATIONS`, `ADAPTER_CAPABILITY_STATUS`.

Bảng ánh xạ ví dụ (không được đoán thứ tự):

| Định danh nội bộ | Asset tham chiếu | Cú pháp khi nền tảng hỗ trợ |
|---|---|---|
| `@CHAR_001` | `LAN_FACE_AND_BODY_REF_V03.webp` | `image` data URL (muse2api; tối đa 4 ảnh/ảnh sinh) |
| `@CHAR_002` | `HARUTO_FACE_AND_BODY_REF_V02.webp` | `image[]` tham chiếu thứ hai (ảnh sinh; nếu hỗ trợ) |
| `@LOC_001` | `TOKYO_ROOM_LAYOUT_V02.webp` | `image[]` tham chiếu thứ ba (ảnh sinh; nếu hỗ trợ) |
| `@PROP_001` | `PHONE_BROKEN_V01.webp` | `image[]` tham chiếu thứ tư (ảnh sinh; nếu hỗ trợ) |

Cần lập bảng binding riêng cho **mỗi lượt tạo**. Nếu không thể nạp đúng reference, đánh dấu `BLOCKED_REFERENCE_BINDING`; không chỉ viết `@CHAR_001` trong prompt rồi nói đã khóa được nhân vật.

**Quy tắc dùng ảnh:** (1) Character Master phải đa góc và thống nhất; (2) storyboard/keyframe phù hợp khung hình mục tiêu; (3) reference toàn thân có thể có tỷ lệ riêng nếu model hỗ trợ, nhưng *keyframe đóng vai trò first/last frame* phải kiểm tra tỷ lệ và framing; (4) luôn kiểm tra ảnh có thực sự được nạp trước khi bấm tạo.

### 11A.5. Bộ prompt sáu phần thích ứng Muse

```text
[1. SHOT + FORMAT]
Shot ID, intended screen ratio, duration target, one continuous take or planned cut.

[2. WHO + REFERENCE]
Only approved characters and environments. Map exact uploaded assets to roles.
Specify costume version, props, face, silhouette, character positions.

[3. WHERE + LIGHTING]
Architecture/scene geometry, time, cultural details, lighting setup, spatial anchors.

[4. ACTION BEATS + MOTION]
0-2s: one observable action.
2-5s: reaction, contact, weight transfer.
5-8s: finish action and settle into explicit end-state.
Describe plausible physics, acceleration and deceleration.

[5. CINEMATOGRAPHY]
Camera axis, lens perspective, frame size, camera path, stability, direction.
Do not add arbitrary orbit/pan/zoom or sudden scene changes.

[6. AUDIO + RESTRICTIONS + END STATE]
Who can speak, voice route and language (if verified); otherwise keep dialogue separate.
Allowed ambience, prohibited identity swaps, extra objects, costume changes.
Exact end pose, hand/prop state, screen direction, QC acceptance criteria.
```

Sáu phần trên là **bản diễn giải dành cho workflow V3.4**, tham khảo cách cấu trúc prompt của skill 1, **không chép nguyên mẫu**. Không áp thời lượng 8/10 giây nếu model được kiểm chứng cho thời lượng khác.

### 11A.6. CHẾ ĐỘ XỬ LÝ PHIM CÓ THOẠI — ĐÚNG NGƯỜI, ĐÚNG GIỌNG

**Cấp dữ liệu bắt buộc:** `DIALOGUE_ID → SPEAKER_CHAR_ID → VOICE_PROFILE_ID → AUDIO_ASSET_ID → TIME_IN/OUT → LIPSYNC_TARGET_CHAR_ID`.

**Phương án được ưu tiên với cảnh nhiều người nói:**

1. Viết/duyệt lời thoại gốc theo Character ID và ngôn ngữ trước khi tạo video.
2. Tạo/duyệt bản voice take riêng theo từng `SPEAKER_CHAR_ID`, giữ giọng nhiều ngôn ngữ có liên kết chung.
3. Khi model không đáng tin về speaker assignment, tạo video **không có lời nói**, dựng thoại vào track riêng rồi dùng lip-sync/ADR tương thích, giữ reaction shot và off-screen voice theo người nói thực.
4. Chỉ dùng lời thoại trực tiếp trong Muse cho shot đã vượt bài thử đúng người nói và giọng. Với cú cắt sang người nghe, không nhập câu của người nói như thể người nghe đang phát âm.
5. Sau clip: xem khẩu hình + nghe voice + đối chiếu `DIALOGUE_REGISTRY`; nếu nhầm speaker/voice, `HARD_FAIL_SPEAKER_SWAP`.
6. Sub VI/EN đi theo `DIALOGUE_ID`, không đi theo người đang ở chính giữa khung hình.

**Cảnh nhiều giọng:** không gộp 2 nhân vật vào một prompt thoại nếu chưa kiểm chứng cách model phân vai; ưu tiên các shot đơn diễn viên, over-shoulder hoặc reaction shot và audio được dựng độc lập.

### 11A.7. Quy tắc nối clip theo logic điện ảnh

- **CONTINUOUS_EXTENSION:** dùng frame cuối/snapshot của shot N làm reference cho N+1 **nếu cùng góc máy, cùng chuyển động, cùng vị trí** và cần kéo dài take. Kỹ thuật skill 1/2 hữu ích ở đây.
- **MATCH_ON_ACTION:** khác góc máy nhưng cùng hành động, nối trên chuyển động tay/chân hoặc đạo cụ; dùng storyboard + continuity state, **không bắt buộc hai frame giống nhau**.
- **CUTAWAY / REACTION / ESTABLISHING:** phải tạo shot mới với camera/framing đúng ý đồ; không “kéo tiếp snapshot” của shot trước.
- **MULTI-CHARACTER INTERACTION:** chỉ cho duyệt nếu người, đạo cụ, vị trí tương tác, nhịp phản ứng và âm thanh khớp.
- **SEQUENCE QC:** xem trọn scene và sequence ở 1×; các clip đạt riêng lẻ chưa chắc đủ để nối mượt.

### 11A.8. Kiểm định Muse theo đúng công cụ được dùng

**Bảng kiểm thử bắt buộc trước sản xuất hàng loạt** (điền `PASS / FAIL / UNKNOWN`, video bằng chứng và ngày thử):

| Test ID | Bài thử | Điều kiện PASS |
|---|---|---|
| `MUSE_T01` | 1 nhân vật, 5 góc mặt | Nhận dạng ổn định qua các khung hình |
| `MUSE_T02` | Đi / dừng / quay người | Không trượt chân, không đổi tỷ lệ cơ thể |
| `MUSE_T03` | 2 nhân vật trao vật | Đúng người, đúng tay, đúng chuyển vật |
| `MUSE_T04` | Dolly/Tracking | Có camera path hợp lý, không chỉ zoom giả |
| `MUSE_T05` | Cùng shot nối liên tục | Trạng thái cuối/đầu hợp lý, không nhảy |
| `MUSE_T06` | Cắt đổi góc máy | Giữ vị trí, đạo cụ, trục hành động |
| `MUSE_T07` | Thoại 1 người | Đúng giọng/khẩu hình/lời nói |
| `MUSE_T08` | Thoại 2 người + reaction | Không giao nhầm câu, giọng, người nhép miệng |
| `MUSE_T09` | 2 ngôn ngữ + sub | Lời thoại và sub đúng câu, timecode |
| `MUSE_T10` | Kiểm tra media | Thời lượng, FPS, tỷ lệ, codec, audio thật được xác minh |

**Giới hạn chưa được coi là năng lực chính thức:** czg86389-hub/muse2api có ví dụ yêu cầu video 5 giây, ảnh tham chiếu 1–4 chiếc trong nhánh tạo ảnh, task async và URL media. Không suy diễn năng lực reference video, độ dài clip, số lượng job, âm thanh hoặc tính nhất quán gương mặt từ ví dụ API. Trước khi đưa vào phim dài phải thử tạo video thật và kiểm tra kết quả ở chế độ browser.

**An toàn khi API:** Người dùng phải chủ động quyết định kết nối dịch vụ bên thứ ba. Không tự ý đưa tài khoản Muse, mật khẩu, token, cookie cho dịch vụ; không yêu cầu gửi bí mật vào chat. Nếu sử dụng API do người dùng cấu hình bên ngoài, lưu `job_id` trước khi chờ/tải file, tránh gửi lại khi không biết job cũ đã chạy (để không tiêu hao hạn mức lần nữa). Cần kiểm tra quyền sử dụng của video/ảnh tạo ra theo chính sách hiện hành của tài khoản và nền tảng.

### 11A.9. Cấu trúc `MUSE_JOB_MANIFEST` để không mất liên kết

```yaml
project_id: FILM_001
scene_id: S01E01_SC015
shot_id: S01E01_SC015_SH004
scene_gate_a: APPROVED
scene_gate_b: APPROVED
scene_gate_c: PENDING
adapter: muse_manual_or_verified_api
adapter_capability_status: TESTED_FOR_THIS_SHOT_TYPE
prompt_version: MUSE_PROMPT_V03
style_id: STYLE_001
references:
  - internal_id: CHAR_001
    ref_version: LAN_MASTER_V03
    runtime_reference: VIDEO_REFERENCE_UNVERIFIED
  - internal_id: CHAR_002
    ref_version: HARUTO_MASTER_V02
    runtime_reference: VIDEO_REFERENCE_UNVERIFIED
spoken_dialogue_ids: [DIA_000145]
speaker_binding:
  DIA_000145: CHAR_001
voice_binding:
  DIA_000145: VOICE_LAN_001
job_id: null                   # ghi lại nếu công cụ có trả job ID
source_video_file: null
actual_media_specs: null      # điền sau khi đo media
video_qc: NOT_REVIEWED
speaker_qc: NOT_REVIEWED
human_scene_gate_c: PENDING
```

**Không được điền APPROVED/PASS khi chưa có bằng chứng hình/tiếng tương ứng.** Trước khi chạy lại một shot đã có `job_id`, kiểm tra trạng thái job và tệp output tránh sinh trùng.

---

## 11B. KỸ THUẬT GITHUB BỔ SUNG — V3.5, BIÊN TẬP CHO MUSE2API

### 11B.1. Kết quả xác minh nguồn — đã đọc skill công khai, không chỉ đọc README

| Kho GitHub | Đã kiểm tra | Bổ sung vào workflow | Không áp dụng mù quáng |
|---|---|---|---|
| [dichenxiang/muse-video-prompt](https://github.com/dichenxiang/muse-video-prompt) · [SKILL.md](https://github.com/dichenxiang/muse-video-prompt/blob/main/SKILL.md) | Prompt Director + `director-intake.md` + `visual-parameters.md` | Hỏi đạo diễn một vấn đề còn thiếu mỗi lượt; phân biệt góc mở đầu/kết thúc; mô tả chuyển động camera có đường đi, tốc độ, khoảng cách, cảnh nền và điểm dừng; reverse-shot analysis tách quan sát với suy đoán | Không bắt người dùng trả lời lại điều đã nói; không tự gửi job Muse khi người dùng chỉ muốn prompt; số chữ prompt mẫu không phải giới hạn chuẩn |
| [corporealinc/muse-video-master-skill](https://github.com/corporealinc/muse-video-master-skill) · [SKILL.md](https://github.com/corporealinc/muse-video-master-skill/blob/main/SKILL.md) | Six-part prompt, Creative Package, segment stitching, frame verification, notes on face-lock | Fast route cho teaser/tập thử; full route cho phim dài; case card theo shot; trích frame kiểm tra; snapshot continuation có điều kiện | **Hook Formula/trend gate chỉ cho trailer, quảng bá, video ngắn**, không áp cứng lên phim nghệ thuật; không buộc mọi shot 10 giây; không hứa face-lock; bỏ mặc định tiếng Quan thoại Đài Loan của tác giả |
| [Git-FED/MuseAi-Skill-video-editing](https://github.com/Git-FED/MuseAi-Skill-video-editing) · [video-editor SKILL.md](https://github.com/Git-FED/MuseAi-Skill-video-editing/blob/main/skills/muse-video-editor/SKILL.md) | FFmpeg/ffprobe vertical editor | Check media trước/sau ghép; xuất teaser bản dọc 9:16 có phụ đề burn-in, audio/codec check và chính sách không ghi đè bản cũ | Không ép phim chính 16:9 thành 9:16; không tự xem đây là NLE chuyên nghiệp cho phim dài; script mẫu chỉ là tham chiếu |
| [TScadden/muse-skills](https://github.com/TScadden/muse-skills) · [catalog.json](https://github.com/TScadden/muse-skills/blob/main/catalog.json) | `real-sfx`, `sound-design-pass` | SFX Cue Sheet, âm thanh thực được cấp phép, mono check, chống chồng tiếng, kiểm tra nghe bằng tai; tách WAV SFX và MP4 mới | Không đưa toàn bộ thư viện cá nhân/SSH/automation vào dự án; `sound-design-pass` chỉ là wrapper của `real-sfx`, **không tính như engine độc lập**; không mặc định cấm âm thanh synth nếu bộ phim cho phép |

**Phạm vi:** Giữ kỹ thuật điện ảnh từ masonmosen, sonlovinbot, LuoJiangYong và các skill hữu ích đã nghiên cứu, nhưng **thay toàn bộ adapter API thực thi** bằng czg86389-hub/muse2api. Danh mục GitHub cũ chỉ có giá trị lịch sử nghiên cứu, không phải danh sách các gateway được phép chạy. Trong TScadden đã đọc thêm `real-sfx` và `sound-design-pass`, không tính thành hai kho mới. `Muse Video Master` có nhiều phần trùng Muse Video Prompt, nên gộp luồng thay vì nhân đôi các bước. Không sao chép nguyên văn hoặc đóng gói mã của tác giả; đây là áp dụng nguyên tắc được đọc và kiểm chứng về mặt tài liệu.

### 11B.2. Khai thác skill theo vai trò — một nguồn dữ liệu phim thống nhất

| Mô-đun V3.5 | Skill cung cấp kỹ thuật | Đầu ra phải có |
|---|---|---|
| DIRECTOR INTAKE | dichenxiang + Virtual Film Crew | `CREATIVE_DECISIONS.md` với GIVEN / DIRECTOR_CHOICE / USER_REVIEW / UNKNOWN |
| SCREENPLAY/SHOT DESIGN | LuoJiangYong + dichenxiang | `SCENE_SCRIPT`, blocking, shot list, điểm đầu/cuối, target beats |
| CHARACTER & ENVIRONMENT | sonlovinbot + V3.4 asset bible | Turnaround nhiều góc, Character/World/Prop Master APPROVED |
| MUSE PROMPT COMPILER | masonmosen + dichenxiang + corporealinc | `MUSE_SHOT_PACKET` gồm input assets, sáu thành phần prompt, mapping và giới hạn đã test |
| MUSE RENDER | Muse web hoặc Muse2API local (browser driver, cần xác nhận thật) | task ID, media URL, prompt, input, output, verification |
| CLIP QC | masonmosen + corporealinc | frame samples + kiểm tra full playback, người nói, identity, motion, score và lỗi |
| SCENE ASSEMBLY | FFmpeg/video-editor (chỉ kỹ thuật phù hợp) | bản cắt của Scene, audio routing, continuity report |
| SOUND PASS | TScadden real-sfx + sound-design-pass | cue sheet, WAV SFX, audio mix proof, user listening notes |
| FINAL SUB / DELIVER | V3.4 VI/EN + video-editor | SRT/VTT đúng timecode, MP4 master kiểm chứng, optional vertical trailer |

**Ưu tiên khi xung đột:** (1) chỉ dẫn rõ của người dùng và quyền duyệt, (2) master registry APPROVED, (3) source thật và năng lực Muse đã test, (4) quy tắc V3.5, (5) đề xuất từ các skill. Các thủ thuật ghi trong skill **không được thay thế bằng chứng kiểm tra video**.

### 11B.3. Dàn ý phỏng vấn đạo diễn thông minh — không ép người dùng làm hết

Khi ý tưởng đến, tách: thời lượng, format phim, genre và style, quốc gia/thời đại/ngôn ngữ, nhân vật và hành động, cảm giác góc máy, mở cảnh/đóng cảnh, thiết kế âm thanh, giới hạn sản xuất. Với thông tin đã rõ → không hỏi lại. Với phần người dùng muốn AI tự quyết → tạo đề xuất, ghi `DIRECTOR_CHOICE`, trình duyệt tập trung ở Project/Scene Gate A/B. Chỉ hỏi thêm khi thiếu một quyết định không thể suy ra; **không áp** quy tắc 1 câu hỏi cho mỗi shot nếu làm phim dài nhiều cảnh.

### 11B.4. MUSE SHOT PROMPT SIX-PART + ACTION TIMELINE

Mỗi shot dùng đúng một gói:

1. **SUBJECT/IDENTITY:** CHAR ID, reference thật, costume/age/state, vị trí/định hướng.
2. **ACTION/MOTION:** 0–N giây các key poses, vector, contact, acceleration, end state.
3. **CAMERA:** lens feel, camera height, track/dolly/pan, tốc độ, parallax và stopping.
4. **WORLD/STYLE:** layout bối cảnh, ánh sáng, texture, phong cách live-action/anime/3D.
5. **AUDIO/DIALOGUE:** `DIALOGUE_ID`, `SPEAKER_CHAR_ID`, voice profile, intended on/off-screen, sound events; nếu chế độ Muse không chứng minh hỗ trợ input audio/speaker → không cam kết phát đúng thoại.
6. **CONTINUITY/DELIVERY:** frame opening/closing, screen direction, aspect ratio, duration target, observable QC criteria.

Ví dụ rút gọn:

```yaml
shot_id: S01E01_SC012_SH004
scene_gate_A: APPROVED
scene_gate_B: APPROVED
muse_mode: UNKNOWN_UNTIL_TESTED
character_binding:
  - character_id: CHAR_001
    reference_asset: REF_CHAR_001_FACE_3Q_V02
    runtime_reference_slot: UNCONFIRMED
camera: "slow stabilized dolly-back, eye-level, maintain subject distance"
action_beats:
  - "0-2s: approach door, measured footfalls"
  - "2-5s: hand grips handle, stable physical contact"
  - "5-8s: opens door slowly, body and door decelerate"
dialogue_ids: [DIA_0012]
voice_profile_ids: [VOICE_001]
continuity_in: ST_121
continuity_out: ST_122
critical_checks: [face_identity, door_hand_contact, no_jump, speaker_owner]
```

Nếu slot reference chưa kiểm chứng, trạng thái `REFERENCE_BINDING_UNVERIFIED` và **chưa cho phép xử lý cảnh nhân vật chính dài tập**. Với keyframe/ảnh đầu/cuối không hỗ trợ, không tuyên bố đã truyền được; thử trên giao diện Muse thật trước.

### 11B.5. Continuation ≠ Edit Cut

- **Continuation (nối trực tiếp cùng take):** có thể dùng Muse snapshot/resume nếu chế độ đang dùng hỗ trợ; kiểm chứng nhân vật, camera và trạng thái cuối/đầu.
- **Cut (đổi góc máy):** dựng theo shot kế tiếp, thiết kế reference và trạng thái nối cảnh; không lấy frame cuối làm frame đầu máy móc.
- **Montage / Time jump:** khóa style/identity/location nhưng cho phép nhảy thời gian có chủ đích.
- **Fast motion:** tách thành các action beats vừa sức mô hình; không cố nội suy che lỗi biến dạng.

### 11B.6. Muse Video Master — điều chỉnh video ngắn sang phim dài

`Hook + Trend Relevance + Value + Production` được dùng **tùy chọn** cho trailer, thumbnail video, teaser hoặc nội dung quảng bá. Với phim điện ảnh, mở đầu phải phục vụ diễn biến/đạo diễn, không buộc câu chuyện có hook 3 giây hoặc ăn theo xu hướng. “Clip khoảng 10 giây” là giới hạn tác giả ghi lại khi thử **ngày 05/10/2026**, không mặc định mọi chế độ Muse hiện tại đều giống vậy. Đo khả năng bằng account/mode đang sử dụng, ghi `MAX_DURATION_TESTED` và `NATIVE_AUDIO_INPUT_TESTED`. Tài liệu tác giả ghi face lock yếu ngay cả khi có reference; chưa có cơ sở cam kết 100% đồng nhất. Với rủi ro này, phải test một nhân vật ít nhất 5 góc, 2 ánh sáng, 3 chuyển động; hard fail nếu đổi người. Không dùng AI tạo video khác để bù vì scope **Muse-only**; thay đổi cách tạo/dựng bằng Muse, nếu vẫn không đạt thì báo `BLOCKED_FOR_PRODUCTION` và yêu cầu quyết định của bạn.

### 11B.7. Muse2API cục bộ là adapter duy nhất của tool R2

- **Mặc định:** xuất Shot Packet, không gửi video khi chưa có phê duyệt và gateway thật.
- **Khi người dùng bật Muse2API local:** kiểm tra driver browser, client key, account pool, giới hạn tác vụ và reference video đã được nghiệm thu.
- **Không dùng dịch vụ API trung gian thuê bao khác** trong phiên bản này. Truy cập Github công khai **không cho phép tự tạo kết nối** tới tài khoản Muse của bạn.
- Không đưa token, cookie, proxy hay session vào tài liệu Project, chat hoặc log công khai.
- Nếu API job tạo thành công nhưng file trống/sai MIME hoặc lỗi âm thanh → chưa được coi là hoàn thành; giữ job ID, kiểm tra kết quả thật.
- Retry job không chắc chắn đã tạo thành công có thể tiêu phí/nhân bản; không gửi lại job trả phí nếu chưa xác minh và chưa có quyền.

### 11B.8. Dựng phim & SFX — chỉ dùng những kỹ thuật thích hợp với phim

**Muse Video Editor từ Git-FED** được viết cho vertical 9:16 + burned captions. Khi dự án là 16:9, chỉ áp dụng nguyên tắc dùng ffprobe để kiểm tra video/audio và FFmpeg để dựng; giữ khung hình gốc khi xuất master. Chỉ dùng 9:16 cho trailer/short khi có mục tiêu phát hành riêng và quy hoạch lại framing; tránh crop che nhân vật.

**TScadden real-sfx:** có thể sử dụng event list theo shot/scene, gắn sound cues theo frame/timecode, giữ lời thoại và music, chống double SFX, xuất WAV SFX riêng và video mix. Sound library, license và chất lượng cần được kiểm tra; không có file nguồn không giả vờ đã đặt tiếng. `sound-design-pass` chỉ tổng hợp thứ tự kiểm tra, không cần cài thêm 1 engine. Với phim có tiếng động tổng hợp theo phong cách giả tưởng, không cấm máy móc; tôn trọng `SOUND_BIBLE` của bộ phim, chỉ phân biệt sound thật/tổng hợp/AI theo provenance.

**Đầu ra Sound Pass mỗi Scene:** `SCENE_SFX_CUES.csv`, `SCENE_SFX_STEM.wav`, `SCENE_AUDIO_QC.md`, `SCENE_MIX_PREVIEW.mp4` (khi có media thật và môi trường dựng). Khi clip không có âm thanh, ghi thiếu thay vì tự suy rằng đã có giọng.

### 11B.9. Trạng thái thực thi công việc — không đánh đồng tài liệu với kỹ năng đã cài

| Trạng thái | Định nghĩa |
|---|---|
| `SOURCE_REVIEWED` | Đã đọc GitHub SKILL.md/README hoặc references công khai |
| `GUIDELINES_INTEGRATED` | Đã bổ sung kỹ thuật phù hợp vào file workflow này |
| `SKILL_INSTALLED_IN_MUSE` | Chỉ ghi khi Muse đã xác nhận có skill và kiểm tra được |
| `MUSE_CONNECTED` | Chỉ ghi khi đã có quyền và kiểm tra truy cập thật |
| `VIDEO_PRODUCED` | Chỉ ghi khi thực sự có file video và thông tin nguồn |
| `QC_PASSED` | Chỉ ghi sau khi xem/nghe/đo phù hợp với tiêu chí và người dùng duyệt |

Ở thời điểm lập V3.5: **9 kho = SOURCE_REVIEWED + GUIDELINES_INTEGRATED; `SKILL_INSTALLED_IN_MUSE` / `MUSE_CONNECTED` / `VIDEO_PRODUCED` = CHƯA XÁC NHẬN**.

## 11C. MUSE-ONLY OPERATING ROUTER — NGĂN KẾ HOẠCH LỆCH NỀN TẢNG

```text
Ý tưởng → Brief/Culture/Series Bible → Character, World, Prop, Voice Master
[Bạn duyệt Master]
→ Scene A: script + speaker/dialect/language lock [BẠN DUYỆT]
→ Scene B: storyboard/previs + shot list + camera + sound cue [BẠN DUYỆT]
→ MUSE-SPECIFIC SHOT PACKETS (các kỹ thuật skill phù hợp; Muse2API local là gateway duy nhất)
→ XÁC MINH CHẾ ĐỘ MUSE, REF SLOTS & DURATION
→ TẠO VIDEO BẰNG MUSE (giao diện web hoặc adapter được phép)
→ SHOT QC: identity, motion, prop, scene geography, lip-sync, speaker
→ SCENE ASSEMBLY + MIX/DUB/SUB TEST
→ Scene C: bạn xem nghe và duyệt video ghép hoàn chỉnh
→ Sequence/episode QC → Master & VI/EN subtitles/dub
```

**Quy tắc khóa:** Với cảnh dài hoặc nhiều tập, không xuất job hàng loạt khi `CHARACTER_REFERENCE_TEST = FAIL/UNKNOWN`, hoặc nhầm `SPEAKER_CHAR_ID`, hoặc chưa duyệt A+B. Chỉ dùng Muse làm nguồn video. FFmpeg, audio editor và subtitle editor là hậu kỳ có thể dùng; không xem đó là các AI sinh video thay thế.

**Nếu Muse không hỗ trợ đủ:** (1) giảm số người cùng shot; (2) chia camera/shot để bớt action; (3) làm reference chặt hơn; (4) dùng single-character close-ups + reaction + ADR; (5) nếu vẫn không đạt, đánh `BLOCKED` và báo rủi ro thực tế. Không mặc định hứa chất lượng phim chiếu rạp nếu chưa có pilot được duyệt.

## 12. BỘ PROMPT SẢN XUẤT VÀ KIỂM DUYỆT

Thay `[...]` bằng thông tin của dự án; đính kèm **tệp reference thật** khi công cụ có hỗ trợ. Mẫu bằng tiếng Anh có thể dùng để viết prompt Muse; chỉ sử dụng tính năng reference/camera/audio đã được kiểm chứng trong Muse.

### PROMPT A — SHOWRUNNER (TẠO SERIES)

```text
Bạn là Showrunner, biên kịch trưởng và nhà sản xuất phim dài tập.
Dữ liệu: [PROJECT_BRIEF], [GENRES], [VISUAL_STYLE],
[SỐ TẬP], [THỜI LƯỢNG/TẬP], [ĐỐI TƯỢNG KHÁN GIẢ].

Hãy tạo: logline, bối cảnh/luật thế giới, nhân vật và động cơ,
season arc, tóm tắt từng tập, bước ngoặt, timeline câu chuyện,
các mâu thuẫn logic và rủi ro khó sản xuất bằng AI.
Phân biệt dữ liệu đã khóa với đề xuất.
Không tự thay đổi quyết định đã duyệt.

Đầu ra: PROJECT_BRIEF, SERIES_BIBLE, SEASON_OUTLINE,
CHARACTER_REGISTRY sơ bộ, OPEN_ISSUES.
```

### PROMPT B — SCREENWRITER (KỊCH BẢN TẬP)

```text
Bạn là biên kịch điện ảnh.
Đầu vào: [SERIES_BIBLE], [SEASON_OUTLINE],
[CONTINUITY_TRẠNG_THÁI_TẬP_TRƯỚC], [TẬP SỐ].
Viết từng SCENE với INT/EXT, địa điểm, thời gian,
nhân vật bằng CHAR_ID, hành động có thể quay,
lời thoại SPEAKER=CHAR_ID, cảm xúc, mục tiêu scene,
thời lượng ước tính, trạng thái nhân vật/đạo cụ đầu-cuối.
Không cho nhân vật biết điều chưa thể biết.
Đầu ra: EPISODE_SCRIPT, SCENE_BREAKDOWN, CONTINUITY_NOTES.
```

### PROMPT C — DIRECTOR (PHÂN SHOT)

```text
Bạn là đạo diễn, DOP và storyboard artist.
Đầu vào: [EPISODE_SCRIPT], [CHARACTER_BIBLE], [STYLE_BIBLE],
[CONTINUITY_LEDGER].
Cho từng shot ghi: SHOT_ID, CHAR_ID tham gia, vị trí trái/phải,
loại khung hình, lens/góc máy, camera movement,
hành động có chủ thể rõ, start/end states, thời lượng,
key poses, lời thoại, đạo cụ, continuity, độ khó sản xuất.
Đề xuất chia nhỏ nếu hành động quá phức tạp.
Đầu ra: SHOT_LIST, STORYBOARD_DESCRIPTION, ANIMATIC_PLAN.
```

### PROMPT D — CHARACTER REFERENCE

```text
Create an approved character identity reference sheet.
CHARACTER ID: [CHAR_ID]
Exact description: [IDENTITY_BIBLE]
Visual style: [STYLE_BIBLE]
Views: frontal, left/right three-quarter, full-body,
consistent silhouettes, expressions and approved costume.
Preserve one individual across every view.
No additional character, unauthorized accessory or text.
Output is a candidate for human approval, not an identity lock by itself.
```

### PROMPT E — KEYFRAME

```text
Create the [FIRST/LAST] cinematic keyframe for [SHOT_ID].
Character(s): [CHAR_ID + ACTUAL APPROVED REFERENCE FILES].
Location: [LOC_ID + REFERENCE].
Wardrobe: [COSTUME_ID]. Props: [PROP_ID + HAND/OWNER].
Precise pose: [START_OR_END_STATE].
Camera: [SHOT_SIZE / ANGLE / COMPOSITION].
Light/style: [STYLE_BIBLE + LIGHTING].
Preserve identity, position, hands and environmental layout.
Do not introduce unplanned people or objects.
```

### PROMPT F — MULTI-CHARACTER VIDEO (CÓ BINDING)

```text
SHOT: [SHOT_ID]
VISUAL STYLE: [APPROVED_STYLE]
ASSET MAPPING: [CONFIRMED UPLOADED IMAGE REFERENCES]

IDENTITY BINDING:
LAN (CHAR_001) = [ACTUAL LAN REFERENCE]
MINH (CHAR_002) = [ACTUAL MINH REFERENCE]
Do not exchange their faces, outfits, roles or props.

LAN: screen-left, sword in right hand, faces screen-right.
MINH: screen-right, flashlight in left hand, faces screen-left.

0-2 seconds: LAN raises sword; MINH watches.
2-4 seconds: LAN executes ONE forward sword strike;
             MINH reacts with ONE backward step.
4-6 seconds: Both stabilize at their planned ending positions.

Stable medium-wide shot. No sudden camera cuts.
Maintain anatomy, physical contact, balance and cinematic timing.
Final state must match [CONTINUITY_OUT].
```

> Nếu AI dùng cú pháp `@Image1/@Image2`, chỉ chuyển sang cú pháp này **sau khi** đã kiểm tra rằng tài sản thực sự được tải đúng vị trí. Không gán cứng một Character ID vào một vị trí ảnh trên mọi shot.

### PROMPT G — VIDEO REALITY REVIEW

```text
Bạn là Video Supervisor và Continuity Editor.
Chỉ phân tích VIDEO THỰC TẾ được cung cấp; không suy diễn từ prompt.
Đối chiếu [SHOT_LIST], [CHARACTER_BIBLE], [CONTINUITY_LEDGER].
1. Ghi thời lượng thực.
2. Ghi ACTUAL_ACTION_TIMELINE theo timecode.
3. Kiểm tra đúng người, mặt, tay, trang phục, đạo cụ.
4. Kiểm tra hành động đúng ai làm và đúng người nhận tương tác.
5. Kiểm tra vật lý, độ mượt, camera, style, nối shot trước/sau.
6. Ghi khác biệt với kịch bản.
7. Đề nghị KEEP / TRIM / REGENERATE / REWRITE.
Nêu rõ điều không thể kiểm chứng nếu không xem/nghe được clip.
Không tự phê duyệt thay người sản xuất.
```

### PROMPT H — VOICE / ADR

```text
Bạn là Dialogue Director và ADR Supervisor.
Đầu vào: [FINAL_SCRIPT], [SPEAKER CHAR_ID + VOICE_ID],
[VERIFIED_CLIP_TIMELINE], [CHARACTER_EMOTION].
Ghi từng câu với người nói, in/out timecode, nhịp, cảm xúc,
on-screen/off-screen, kiểm tra khẩu hình và thời lượng thật.
Nếu lời thoại không phù hợp cảnh, đề xuất đổi cách dựng,
thu lại lời hoặc tạo lại cảnh — không âm thầm đổi cốt truyện.
Đầu ra: TIMECODED_DIALOGUE, VOICE_DIRECTION, LIPSYNC_NOTES.
```

### PROMPT I — EDITOR

```text
Bạn là Film Editor.
Chỉ sử dụng VERIFIED_CLIPS và AUDIO_ASSETS đã duyệt.
Lập edit decision list, in/out, nhịp phim, match-on-action,
reaction/cutaway shot, cue nhạc và SFX, phụ đề, tổng thời lượng.
Ghi shot thiếu, lỗi continuity, giải pháp pickup shot.
Đầu ra: EDL, EPISODE_TIMELINE, MISSING_SHOTS_REPORT,
ROUGH_CUT_REVIEW_CHECKLIST.
```

### PROMPT J — FINAL QC

```text
Bạn là Final Film QC Supervisor.
Phân tích bản master thật (hình + tiếng), đối chiếu Bible/script.
Kiểm tra: cốt truyện, identity, style, motion, continuity,
đạo cụ, camera, thoại/lip-sync, âm thanh, phụ đề, lỗi kỹ thuật.
Với mỗi lỗi ghi: timecode, bằng chứng, mức độ nghiêm trọng,
phạm vi ảnh hưởng, công đoạn cần sửa.
Không PASS nếu còn lỗi nghiêm trọng.
Không khẳng định đã xem/nghe phần chưa thể kiểm chứng.
Đầu ra: FINAL_QC_REPORT, REWORK_LIST, APPROVAL_RECOMMENDATION.
```

---

### PROMPT K — DIALOGUE ROUTING & SPEAKER VERIFICATION (BẮT BUỘC)

```text
Bạn là Dialogue Script Supervisor và Voice Continuity Supervisor.
Dữ liệu: EPISODE_SCRIPT, CHARACTER_REGISTRY, VOICE_REGISTRY,
COUNTRY_CULTURE_BIBLE, DIALOGUE_REGISTRY, SHOT_LIST.

NHIỆM VỤ:
- Với TỪNG DIALOGUE_ID, ghi SPEAKER_CHAR_ID cố định.
- Ghi LISTENER_CHAR_IDS, LANGUAGE, ACCENT/REGISTER,
  EMOTION, VOICE_PROFILE_ID, LINE_TYPE (ONSCREEN/OFFSCREEN/
  VOICEOVER/PHONE/PA), và MOUTH_ACTIVITY_EXPECTED.
- Ghi khoảng thời gian ước tính; chỉ xuất timecode thực
  sau khi xem bản cut/video thực tế.
- Bảo đảm người nói và người nghe không bị đánh tráo.
- Nhắc lỗi nếu nhân vật nói bằng giọng người khác,
  nói câu thuộc người khác, hoặc ai đó nhép miệng nhầm.
- Không đổi speaker để hợp thức hóa video sai.
- Lời thoại bản địa hóa phải giữ DIALOGUE_ID và CHAR_ID gốc.

ĐẦU RA: DIALOGUE_BINDING_SHEET, AUDIO_ASSET_PLAN,
MOUTH_ACTIVITY_MAP, SPEAKER_SWAP_RISKS, HUMAN_REVIEW_ITEMS.
Không tự phê duyệt; không tuyên bố đã kiểm tra khi chưa có audio/video.
```

### PROMPT L — MULTI-CHARACTER VIDEO WITH DIALOGUE LOCK

```text
PRODUCTION BINDING — APPROVED REFERENCES ATTACHED:
CHAR_001 = LAN = [actual approved image/reference]
CHAR_002 = MINH = [actual approved image/reference]
VOICE_CHAR_001 = LAN voice reference, if supported
VOICE_CHAR_002 = MINH voice reference, if supported

CAMERA: a steady over-the-shoulder shot from MINH's side.
LAN is on screen-left. MINH is listening on screen-right.

DIA_SC015_003 belongs ONLY to LAN (CHAR_001):
"Anh phải rời khỏi đây!"
LAN speaks this line with urgent restrained emotion.
Only LAN should speak and move her lips for this line.
MINH stays silent and responds with a worried expression.

The next line, DIA_SC015_004, belongs ONLY to MINH (CHAR_002):
"Tôi sẽ không bỏ cô lại!"
Only MINH speaks this line; LAN listens silently.

Preserve the identity and voice of each character.
No role swaps. No extra lines. No random mouth movement.
One continuous physically coherent camera move.
```

**Lưu ý:** Đây là ràng buộc ý định; chỉ có tác dụng nếu mô hình thực tế hỗ trợ đủ reference, multi-speaker và audio control. Nếu không, xuất video không thoại hoặc tách shot theo người nói, thu thoại riêng và thực hiện ADR/lip-sync hậu kỳ.

### PROMPT M — FINAL DIALOGUE / LIP-SYNC QC

```text
Bạn là Dialogue QC Supervisor.
Chỉ dựa trên bản âm thanh, video và timeline THỰC TẾ được cung cấp.
Đối chiếu từng DIALOGUE_ID với SPEAKER_CHAR_ID và VOICE_PROFILE_ID.
Ghi bằng chứng timecode khi:
- câu thuộc người A nhưng giọng/người B phát ra;
- người nghe nhép miệng theo lời của người nói;
- giọng nhân vật thay đổi không có chủ ý;
- câu sai ngôn ngữ, cách xưng hô, phát âm quan trọng;
- lời thoại bị cắt, chen tiếng, chồng lấn không đúng;
- bản dịch làm đổi ý nghĩa hoặc đổi người nói.
Trả về PASS / FIX_AUDIO / FIX_LIPSYNC / REGENERATE_SHOT /
REWRITE_WITH_HUMAN_APPROVAL cùng mã lỗi, bằng chứng, timecode.
Nếu không xem/nghe được file thật, báo NOT_VERIFIED.
```


---

## 13. MƯỜI CỔNG DUYỆT TOÀN DỰ ÁN V3.2 (BỔ SUNG BẮT BUỘC DUYỆT SCENE)

- [ ] **G1 — Creative Brief:** thể loại, phong cách, thời lượng, mục tiêu, thị trường.
- [ ] **G2 — Series/Culture Bible:** thế giới, quốc gia, văn hóa, timeline, nhân vật.
- [ ] **G3 — Script & Dialogue:** kịch bản, **SPEAKER_CHAR_ID**, ngôn ngữ, xưng hô, voice casting sơ bộ.
- [ ] **G4 — Master Assets:** tạo hình nhân vật/bối cảnh đa góc, trang phục, đạo cụ và giọng nói.
- [ ] **G5 — Storyboard/Previs:** diễn xuất, camera layout, animatic, thoại tạm và blocking.
- [ ] **G6 — AI Input Readiness:** mapping nhân vật/reference/voice, năng lực chế độ AI, shot package.
- [ ] **G7 — Shot QC:** xem và nghe video thật, đúng người, đúng hành động, đúng lời, mượt.
- [ ] **G8 — Sequence QC:** nối shot, thoại không đổi người nói qua camera cuts, continuity, pickup shots.
- [ ] **G9 — Fine Cut & Localization:** dựng, ADR/lip-sync, mix, màu, lồng tiếng/phụ đề đa quốc gia.
- [ ] **G10 — Final Master:** QC toàn tập, quyền sử dụng, file và archive; người sản xuất ký duyệt.

Mỗi cổng ghi `APPROVED | REVISION_REQUESTED | REJECTED`, ai duyệt, ngày, bản/tài sản, các điều kiện treo. Một sự kiện được duyệt không có nghĩa mọi phiên bản mới sau đó tự động được duyệt. **V3.2: ngoài 10 cổng chung, mỗi Scene phải qua riêng A/B/C ở mục 13A.**


---

## 13A. QUY TẮC V3.2 — DUYỆT TỪNG SCENE LÀ BẮT BUỘC

**Bổ sung có ưu tiên cao hơn G1–G10 ở cấp toàn dự án.** Mỗi scene phải có ba lần duyệt riêng, ngoài các cổng duyệt series, tập, master và final. `SHOT` là đơn vị tạo video; `SCENE` là đơn vị duyệt bắt buộc; `SEQUENCE` là đơn vị nối nhiều shot/scene, cần QC tổng thể.

### 13A.1. Ba cổng duyệt của MỖI scene

| Cổng | ChatGPT chuẩn bị | Người sản xuất xem và quyết định | Khi nào được chuyển bước |
|---|---|---|---|
| **S-A — Script** | `SCENE_SCRIPT`, hành động, cast/tag, thoại có SPEAKER, quốc gia-ngôn ngữ, continuity IN/OUT | Nội dung và lời thoại đúng ý | `SCRIPT_APPROVED` cho đúng scene version |
| **S-B — Storyboard & Previs** | Storyboard bằng reference đã duyệt, shot list, camera, acting, key poses, thoại tạm, animatic | Góc máy, bố cục, diễn xuất, thời lượng, nhịp | `STORYBOARD_APPROVED`; **mới được giao tạo video chính thức** |
| **S-C — Final Scene Video** | Clip các shot đã kiểm tra + một bản scene ghép có thoại, tiếng, continuity, QC | XEM/NGHE SCENE THẬT và chọn quyết định | `FINAL_SCENE_APPROVED`; **mới được phép khóa scene cho bản dựng tập** |

**Không được coi storyboard đẹp là video đã đạt.** Nếu ChatGPT chưa nhận được video/âm thanh hoặc dữ liệu quan sát đáng tin, cổng S-C để `AWAITING_MEDIA`, không được ghi PASS.

### 13A.2. Trạng thái và các lệnh phê duyệt

- `DRAFT` — AI đang đề xuất, chưa trình duyệt.
- `READY_FOR_REVIEW` — có bản cụ thể, file/đầu ra để người duyệt xem.
- `APPROVED_SCRIPT` — đã duyệt nội dung scene, chưa cho phép dùng video.
- `APPROVED_STORYBOARD` — storyboard và kế hoạch shot đã duyệt, được phép tạo video.
- `IN_PRODUCTION` — đang tạo các shot, chưa duyệt scene.
- `READY_FOR_FINAL_SCENE_REVIEW` — đã có bản scene ghép kèm QC và audio tạm/cuối.
- `APPROVED_FINAL` — người dùng đã xem/nghe và duyệt đúng bản scene.
- `REVISION_REQUESTED` / `HOLD` / `REJECTED` — chưa được đi tiếp.

Các quyết định hợp lệ: `APPROVE`, `REVISE`, `REGENERATE`, `RETURN_TO_SCRIPT`, `HOLD`. `APPROVE` phải chỉ định scene, phiên bản, cấp duyệt (A/B/C). Mặc định khi không nói rõ là **không duyệt**.

Ví dụ các lệnh chat:

```text
DUYỆT SCENE S01E01_SC003 / A / V02.
SỬA SCENE S01E01_SC003 / B / V01: giữ SH001–SH003; sửa góc máy SH004 và phản ứng SH005.
DUYỆT SCENE S01E01_SC003 / B / V03. XUẤT SHOT PACKAGE cho SC003.
GIỮ SCENE S01E01_SC003 / C: cần kiểm tra voice/lip-sync.
DUYỆT SCENE S01E01_SC003 / C / V04, sau khi đã xem video ghép có tiếng.
```

### 13A.3. Scene Review Packet — hồ sơ duyệt tối thiểu

```yaml
project_id: FILM_001
scene_id: S01E01_SC003
scene_version: V02
approval_level: A                # A | B | C
status: READY_FOR_REVIEW
country: JP
region: Tokyo
era: 2026
location_id: LOC_004
character_ids: [CHAR_001, CHAR_002]
master_ref_versions:
  character: [REF_CHAR_001_V01, REF_CHAR_002_V01]
  environment: LOC_004_V02
  style: STYLE_001_V01
scene_in_state: "Lan ở hành lang, tay trái cầm điện thoại"
scene_out_state: "Lan đứng trong phòng, điện thoại vẫn ở tay trái"
shots: [S01E01_SC003_SH001, S01E01_SC003_SH002]
dialogue_ids: [DIA_003_001, DIA_003_002]
media_versions: []
hard_fail_count: null
requested_decision: APPROVE_OR_REVISE
approver: null
approved_at: null
```

**Ở lần A:** đính kèm kịch bản scene, bảng thoại SPEAKER, continuity. **Ở lần B:** đính kèm storyboard/previs, shot list, time plan, reference. **Ở lần C:** đính kèm media scene có hình/tiếng, các shot đã PASS, điểm QC và lỗi còn lại.

### 13A.4. Scene Control Board

| Scene | Script A | Storyboard B | Final C | Phạm vi công việc kế tiếp |
|---|---|---|---|---|
| SC001 | APPROVED | APPROVED | APPROVED | Khóa phiên bản; theo dõi continuity tập |
| SC002 | APPROVED | APPROVED | REVISION_REQUESTED | Sửa audio của SH004, không làm lại shot khác |
| SC003 | APPROVED | READY_FOR_REVIEW | NOT_STARTED | Người dùng duyệt storyboard |
| SC004 | READY_FOR_REVIEW | NOT_STARTED | NOT_STARTED | Người dùng duyệt kịch bản |

Không dùng chat lịch sử thay cho bảng trạng thái hiện hành. Sau mỗi vòng duyệt, cập nhật **SCENE_REGISTRY** và **DECISION_LOG** thành một phiên bản có thể tải về. Nếu Project file cũ chưa được cập nhật thì nhắc người dùng thay bằng bản mới.

### 13A.5. Hậu quả khi sửa scene

- Sửa SCRIPT của scene: kiểm tra lại lời thoại, shot, master asset, continuity IN/OUT, các scene sau có phụ thuộc.
- Sửa SHOT của scene: giữ nguyên bản SHOT đã duyệt khác; kiểm tra cut points và scene ghép.
- Sửa người nói/VOICE: bắt buộc cập nhật `DIALOGUE_REGISTRY` và asset audio, timecode/lip-sync, subtitles/dub; không tự chuyển SPEAKER.
- Sửa bối cảnh/trang phục: duyệt các asset version liên quan và các scene có cùng trạng thái.
- Thay đổi một scene APPROVED_FINAL: tạo version mới, chuyển về cổng thích hợp; bản cũ vẫn lưu để rollback.

### 13A.6. Không nhầm lời thoại (Hard-Fail Gate)

Một `DIALOGUE_ID` có `SPEAKER_CHAR_ID` bất biến trong phiên bản đã duyệt. Giọng là `VOICE_PROFILE_ID` đã chấp thuận và tệp `AUDIO_ASSET_ID` thuộc đúng `DIALOGUE_ID`. Nhân vật được quay trên hình **không đương nhiên là người nói**; nếu camera quay sang người nghe, lời nói vẫn của nhân vật đang nói (off-screen). Người nghe không được phát lời hoặc nhép miệng thay; ngoại lệ cố ý như nhại giọng, truyền thông phát lại hoặc đối thoại chồng lấn phải được ghi rõ và duyệt. Bản lồng tiếng đa ngôn ngữ thay giọng phát hành nhưng không đổi chủ sở hữu câu thoại. Nhầm speaker/voice/lip-sync là HARD FAIL độc lập với điểm đẹp của hình ảnh.

---

## 13B. CỔNG DUYỆT SCENE KHI SỬ DỤNG SKILL MUSE (V3.4)

**Một Scene có thể dài nhiều phút; một Scene gồm nhiều shot; một shot có thể cần 1 hoặc nhiều lượt tạo video.** Không đánh đồng ba khái niệm này.

| Thời điểm | AI chuẩn bị | Bằng chứng để người sản xuất duyệt | Lệnh duyệt hợp lệ |
|---|---|---|---|
| **A. Scene Script** | Nội dung, hành động, Character IDs, quốc gia, thoại theo `DIALOGUE_ID/SPEAKER_CHAR_ID` | `SCENE_SCRIPT_Vxx`, thoại gốc và continuity in/out | `DUYỆT SCENE S01E01_SC015 A V02` |
| **B. Storyboard / Previs** | Character/Environment refs, shot list, camera, key poses, animatic, prompt dự kiến | `SCENE_STORYBOARD_Vxx`, `SHOT_LIST_Vxx`, reference mapping | `DUYỆT SCENE S01E01_SC015 B V01` |
| **C. Video có tiếng** | Video thực của tất cả shot, sequence cắt dựng, voice/ambience/sub preview, báo cáo QC | File video phát được + âm thanh nghe được + QC và thời lượng đo thực | `DUYỆT SCENE S01E01_SC015 C V03` |

**Luật chặn:** Không phát sinh các tác vụ video chính thức cho Scene khi Gate B chưa APPROVED; không tuyên bố scene hoàn tất/ghép vào master phim khi Gate C chưa APPROVED. Mỗi `REVISE` chỉ mở khóa phạm vi liên quan và rà hậu quả continuity, giữ các shot/câu thoại được duyệt không bị ảnh hưởng.

**Phiếu duyệt C phải hiển thị:** tổng thời lượng, toàn bộ `SHOT_ID`, nhân vật và reference dùng, `DIALOGUE_ID → SPEAKER_CHAR_ID → VOICE_ID`, ngôn ngữ, lời thoại nghe thực, lỗi hình, lỗi nói, sai phụ đề, các đoạn chuyển động giật và quyết định PASS/FIX/REGENERATE/HOLD.

**Không thể tự động kết luận video và âm thanh đạt** nếu ChatGPT không truy cập được file thực hoặc không có khả năng kiểm tra nó. Đánh dấu `HUMAN_VIDEO_REVIEW_REQUIRED` / `HUMAN_AUDIO_REVIEW_REQUIRED` với thông tin thời điểm chưa xác minh.

---

## 13C. KIỂM DUYỆT SCENE KHI ÁP DỤNG ĐỦ 9 KHO MUSE (V3.5)

| Gate | Đầu vào tối thiểu | Điều kiện duyệt của bạn | Nếu sai |
|---|---|---|---|
| **A — Kịch bản Scene** | Scene Script, Country/Culture context, Character/Dialogue ID, sở hữu lời thoại và mạch diễn biến | Nội dung, ngôn ngữ, người nói, hành động, ý nghĩa chính xác | REVISE SCRIPT, không tạo storyboard |
| **B — Storyboard/Previs Scene** | Character/Environment ref, 2D/3D layout, motion path, camera, timing, sound cue, shot list | Hình ảnh và cách đạo diễn đúng mong muốn | REVISE SHOT/BLOCKING; chưa gửi Muse |
| **C — Video Scene hoàn chỉnh** | Các clip Muse thật, bản ghép, audio/voice/sub tạm, frame/motion QC, continuity + evidence | Bạn đã xem/nghe Scene, không đổi mặt, sai thoại/giọng hay giật cục nghiêm trọng | REVISE hoặc REGENERATE shot lỗi, không đánh APPROVED |

**Định danh phê duyệt:** `SCENE_ID`, `GATE`, `VERSION`, `HASH/ASSET IDS`, người duyệt và ngày giờ; thay đổi ảnh/giọng/kịch bản làm invalid các approval phụ thuộc, nhưng không xóa lịch sử. Trạng thái: `DRAFT`, `READY_FOR_REVIEW`, `APPROVED`, `REVISE`, `HOLD`, `BLOCKED`. `APPROVE` nghĩa là duyệt **đúng phiên bản**, không phải mặc định duyệt tất cả.

**Dialogue anti-swap preflight:** Một `DIALOGUE_ID` chỉ gắn với một `SPEAKER_CHAR_ID` ở một phiên bản, `VOICE_PROFILE_ID` đã duyệt; mỗi cue audio có timecode và speaker; người đang hiển thị trên màn hình có thể khác người nói. Khi render Muse có người không nói nhưng bị gắn thoại, đó là `HARD_FAIL`, xử lý bằng dựng audio/ADR/shot mới, không sửa bằng cách đổi Speaker ID sai.

## 14. SEQUENCE CONTINUITY — NGHIỆM THU CHUỖI CẢNH

Một shot đẹp không đồng nghĩa một **sequence** mượt. Nghiệm thu nhóm shot liên tiếp ở tốc độ phát thực, có tiếng, thay vì chỉ xem clip tách rời.

### Sequence Assembly Checklist

- [ ] Thứ tự shot hỗ trợ câu chuyện và đường đi hành động.
- [ ] Hướng nhìn, trục máy, vị trí màn hình phù hợp hoặc có chủ ý phá trục.
- [ ] Match-on-action: hành động trong shot trước và sau nối được theo cảm giác thời gian.
- [ ] Đạo cụ, trang phục, vết thương, thời tiết, ánh sáng giữ đúng trạng thái.
- [ ] Camera không giật vì hai shot có tốc độ chuyển động xung đột.
- [ ] Có reaction shot khi cần; nhân vật nghe đúng lời của người nói.
- [ ] **Dialogue timeline không đổi người nói khi cắt camera.**
- [ ] Room tone, âm thanh nền, thoại và tiếng động liền mạch qua điểm cắt.
- [ ] Kết thúc sequence tạo đúng trạng thái đầu của sequence tiếp theo.

### Pickup shot

Khi sequence bị đứt, có thể ghi `PICKUP_SHOT_REQUEST`: insert tay mở cửa, close-up đạo cụ, establishing shot, reaction shot, reverse shot, cutaway hoặc shot chuyển tiếp được duyệt. **Không tự tạo tình tiết mới hoặc đổi người nói** để che lỗi continuity.

### Sequence QC report mẫu

```yaml
sequence_id: S01E01_SEQ004
source_shots: [SH010, SH011, SH012]
observed_cut_error:
  at_tc: "00:08:22:06"
  type: ACTION_DIRECTION_JUMP
  evidence: "nhân vật ở shot sau đột ngột đổi phía màn hình"
dialogue_binding_check: PASS
proposed_fix: "tạo reaction cutaway giữa SH011 và SH012"
approval: REVISION_REQUESTED
```


---

## 15. QUALITY CONTROL — ĐIỂM CHẤT LƯỢNG VÀ HARD FAIL

### Thang điểm tham khảo nội bộ (100 điểm)

| Hạng mục | Điểm tối đa |
|---|---:|
| Nhất quán nhân vật | 25 |
| Chuyển động, vật lý, độ mượt | 25 |
| Continuity giữa các shot | 20 |
| Camera và bố cục | 10 |
| Phong cách, ánh sáng, chất liệu | 10 |
| Âm thanh và đồng bộ | 10 |
| **Tổng** | **100** |

Mốc đề xuất: **95–100** đủ điểm xem xét nghiệm thu; **85–94** cần rà; **dưới 85** ưu tiên sửa/tạo lại. **Lỗi nghiêm trọng là điều kiện loại độc lập**, dù tổng điểm cao. Thang này là quy ước quản lý, không phải tiêu chuẩn phổ quát của ngành.

### Lỗi nghiêm trọng (Hard Fail)

- Đổi khuôn mặt hoặc nhân vật khác người đã duyệt.
- Hoán đổi danh tính, thoại, trang phục hoặc đạo cụ giữa nhiều người.
- Biến dạng tay/chân/mặt, xuyên vật thể, mất trọng lượng nghiêm trọng.
- Sai hành động cốt truyện hoặc trạng thái cuối không thể nối cảnh.
- Nhảy vị trí/hướng/ánh sáng vô lý khi phim không có lý do dàn dựng.
- Giật/nhấp nháy, morph nét vẽ, biến động vật thể rõ rệt.
- **Nhầm người nói, sai VOICE_ID, sai câu của nhân vật, lip-sync gán sang người nghe**, lệch thoại/khẩu hình nghiêm trọng hoặc nhạc/hiệu ứng sai ngữ nghĩa.

### Quy trình xử lý clip lỗi

`FAIL → xác định lỗi → kiểm tra reference/mapping → chỉnh blocking/key poses → chia shot nếu cần → tạo phiên bản mới → xem video thật → duyệt hoặc lặp.`

Ưu tiên điều chỉnh **dàn dựng** thay vì lặp lại mãi cùng một prompt. Khi không thể tạo hoàn chỉnh một hành động, có thể dựng bằng insert shot, reaction shot, cutaway hoặc thay góc máy nếu vẫn giữ đúng nội dung phim.

**FPS:** Chọn fps timeline theo mục tiêu xuất bản (ví dụ 24 fps cho nhịp điện ảnh), nhưng kiểm tra nguồn 24/25/30 fps và cách chuyển đổi thực tế. Tăng fps/upscale không giải quyết được lỗi động học gốc.

---

**Ghi chú V3.0:** Thang 100 điểm bên trên chỉ là công cụ hỗ trợ sàng lọc hình/tiếng. `SPEAKER_SWAP`, `WRONG_VOICE`, `DIALOGUE_OWNER_CHANGE` hoặc câu thoại quan trọng phát từ nhầm người là **HARD FAIL độc lập**, bất kể điểm đạt 100/100. Bản dub phải được QC speaker routing lại, không thừa hưởng PASS từ bản gốc.


---

## 16. HẬU KỲ: DỰNG, LỒNG TIẾNG, MÀU, ÂM THANH VÀ PHỤ ĐỀ

**Dựng thô → Dựng tinh → Dialogue Edit/ADR → Lip-sync khi cần → Compositing/VFX → Color → Sound design/Music/Mix → Subtitle/Dub variants → QC Master.** Âm thanh tạm đã có từ animatic để shot không bị dàn dựng sai nhịp nói.

### Lời thoại, âm thanh và người nói

- Quản lý thoại như những track/event có `DIALOGUE_ID`, `SPEAKER_CHAR_ID`, `VOICE_ID`; mỗi bản thu giữ tệp gốc, bản duyệt và các biến thể ngôn ngữ.
- Khi cắt sang mặt người đang **nghe**, âm thanh của người nói có thể tiếp tục trên J-cut/L-cut; không đổi giọng chỉ vì hình đổi người.
- Đối thoại qua điện thoại, radio, loa hoặc voiceover được đánh dấu loại nguồn; người nghe trên hình không cần nhép miệng.
- Trộn nhạc và hiệu ứng không được che thoại chủ chốt; kiểm tra mức nghe được và cách khớp âm môi trường.
- Phụ đề phải gắn đúng `DIALOGUE_ID` và (khi cần) người nói; timecode đồng bộ bản cut đang xuất.

### Hậu kỳ đa quốc gia

Giữ một `ORIGINAL_LANGUAGE_MASTER` có thể có nhiều ngôn ngữ trong cùng phim. Tạo riêng `DUB_MASTER_vi-VN`, `DUB_MASTER_ja-JP`, `DUB_MASTER_en-US`... và phụ đề tương ứng. Kiểm tra lại cách xưng hô, tên riêng, phát âm và nhịp lời theo thị trường. `CHAR_ID` và `DIALOGUE_ID` không đổi giữa các bản; `VOICE_PROFILE_ID` theo ngôn ngữ có thể là phiên bản được phê duyệt riêng.

### Độ mượt kỹ thuật

Timeline dùng fps thống nhất theo lựa chọn dự án (ví dụ 24 fps); clip đầu vào khác fps cần được chuyển và kiểm tra duplicate/drop/interpolation artifacts. Không dùng tăng FPS/upscale để che lỗi hình học, trượt chân hoặc đổi mặt. Kiểm tra master hình/tiếng bằng cách phát lại toàn bộ, không chỉ đọc metadata file.


---

## 16A. PHỤ ĐỀ TIẾNG VIỆT / TIẾNG ANH / SONG NGỮ (V3.4)

**Cấu hình ở Project Brief, có thể override theo tập hoặc bản phát hành:** `SUB_MODE = VI | EN | VI_AND_EN_TRACKS | VI_EN_DUAL_BURN | NONE` (khuyến nghị mặc định `VI_AND_EN_TRACKS`). Bản phụ đề độc lập không bắt người xem xem đồng thời hai thứ tiếng; dual burn chỉ tạo nếu người dùng chọn.

1. **Bản gốc:** lấy `DIALOGUE_REGISTRY` (SPEAKER_CHAR_ID, ngôn ngữ câu nói, text đã duyệt, `DIALOGUE_ID`). Giữ bản nội dung gốc, không sửa mất nghĩa.
2. **Phiên dịch bản địa:** tạo `SUB_VI` và `SUB_EN` phù hợp quan hệ/cấp độ văn hóa, tránh dịch sát chữ, dùng đúng tên riêng/thuật ngữ trong Series Bible.
3. **Đồng bộ:** timecode từ **audio master thực của bản dựng cuối**; không dùng mốc ước tính từ kịch bản làm thời gian xuất phụ đề chính thức.
4. **Ràng buộc speaker:** phụ đề thuộc `DIALOGUE_ID` và `SPEAKER_CHAR_ID`, kể cả khi camera đang quay người nghe/off-screen. Hai người nói chồng phải xử lý vị trí/nhận diện rõ ràng.
5. **Kiểm tra:** nghe từng câu và đối chiếu bản dịch, lỗi chính tả, timecode, ngắt dòng, an toàn vùng chữ, ký hiệu âm thanh khi phù hợp.
6. **Đầu ra:** `S01E01.vi.srt`, `S01E01.en.srt` và/hoặc `.vtt`; chỉ xuất bản burn-in sau khi đã duyệt bố cục. Cấu hình khác thì xuất tương ứng.
7. **Duyệt:** xem sub preview ở Scene Gate C; khi tổng phim được dựng lại thì chạy kiểm tra phụ đề toàn tập và duyệt bản phát hành cuối.

```yaml
subtitle_profile:
  release: INTERNATIONAL
  mode: VI_AND_EN_TRACKS
  original_dialogue_language: MULTI
  outputs: [SRT_VI, SRT_EN]
  audio_timing_source: FINAL_EDIT_AUDIO
  scene_preview_required: true
  per_language_qc: REQUIRED
```

**Không giao lời thoại cho nhân vật đang hiện trên màn hình theo cách máy móc.** Quyền sở hữu câu thoại luôn cố định theo `SPEAKER_CHAR_ID` đã duyệt; khi sửa thoại/giọng/nhịp dựng phải cập nhật sub tương ứng.

---

## 16B. BẢO ĐẢM ÂM THANH + PHỤ ĐỀ MUSE (V3.5)

1. Phát hành bản **picture lock** của Scene sau khi được dựng đủ clip và chuyển cảnh; khóa revision ID trước khi căn chính xác audio/sub.
2. Ghi `DIALOGUE_ID → SPEAKER_CHAR_ID → VOICE_PROFILE_ID → ORIGINAL_AUDIO → FINAL_AUDIO → AUDIO_TIMECODES → SUB_VI/EN`; mỗi thay đổi thoại phải lan sang bản dịch, phụ đề, kiểm định khẩu hình.
3. SFX cue ghi `SHOT_ID`, event, time/frame, asset licensed, duration, gain target và `PROVENANCE`; âm thanh địa phương đúng Country/Culture Bible.
4. QC: không double FX, không mất tiếng thoại khi nhạc nổi, không tiếng của nhân vật B ở miệng A, không người nghe tự nói, không âm thanh biến mất do mono downmix.
5. Sub cuối căn theo **audio master thật**; xuất SRT/VTT VI, EN, dual (nếu yêu cầu); kiểm dấu, ngắt câu, tốc độ đọc, timeline và thông tin nói ngoài hình.
6. Trước master, `ffprobe` kiểm tra codec, resolution, fps, audio track, thời lượng; phát thử file thật. Không coi exit code =0 là đủ nếu chưa có file nghe/xem được.
7. Tách master 16:9 khỏi trailer 9:16. Burn-in chỉ cho bản phát hành yêu cầu; mặc định lưu track phụ đề rời để chọn Việt/Anh.

**Lưu ý:** Git-FED video-editor mặc định là 1080×1920 H.264/AAC với caption gắn sẵn. Đó là profile video dọc, **không phải mặc định của toàn bộ phim**. Bộ real-sfx yêu cầu kho hiệu ứng âm thanh có bản quyền hợp lệ và phụ thuộc ffmpeg/Python nếu muốn thực thi script; chưa cài thì chỉ dùng checklist.

## 17. PRODUCTION MANAGEMENT — HÀNG TRĂM/HÀNG NGHÌN SHOT

### Cấp độ quản lý

`PROJECT → SEASON → EPISODE → SEQUENCE → SCENE → SHOT → TAKE → ASSET`. Mỗi lần sửa là phiên bản mới với nguồn gốc, không ghi đè bản đã duyệt.

| Đối tượng | Khóa tối thiểu | Trạng thái |
|---|---|---|
| Kịch bản | `SCRIPT_VERSION`, `SCENE_ID`, `DIALOGUE_ID` | DRAFT/REVIEW/APPROVED/LOCKED |
| Nhân vật | `CHAR_ID`, `LOOK_VARIANT`, `VOICE_ID` | CANDIDATE/APPROVED/RETIRED |
| Bối cảnh/prop | `LOC_ID`/`PROP_ID`, `STATE_VERSION` | CANDIDATE/APPROVED/RETIRED |
| Shot | `SHOT_ID`, `TAKE_ID`, `REFERENCE_SET` | PENDING/GENERATING/QC/APPROVED/REWORK |
| Sequence | `SEQ_ID`, `CUT_VERSION`, `DIALOGUE_MAP_VERSION` | ASSEMBLY/QC/APPROVED |
| Episode master | `EPISODE_ID`, `MASTER_VERSION`, `LOCALE` | ROUGH/FINE/QC/RELEASED |

### Thay đổi có kiểm soát

Khi sửa một câu thoại: tìm `DIALOGUE_ID` và các bản lồng tiếng/phụ đề, shot khẩu hình, sequence, cut, tập bị ảnh hưởng. Không tự sửa câu thoại của nhân vật khác. Khi thay trang phục/ngoại hình: truy lại các shot tham chiếu sau mốc thay đổi, cần phê duyệt continuity theo timeline câu chuyện.

### Theo dõi sản xuất thực tế

Ghi từng shot: AI/model dùng, bộ reference, số lần tạo, clip cuối được chọn, thời lượng thực, người duyệt, lỗi, cách sửa, số phút/lượt tài nguyên tiêu thụ. Đặt ngân sách và giới hạn số lần thử trước khi đổi phương án dàn dựng. Theo dõi bản quyền nguồn tham chiếu, ảnh/nhạc/voice và đồng ý sử dụng giọng.

### Chống mất tiến độ khi làm thủ công

Lưu lại các phiên bản đã duyệt và backup độc lập; quản lý manifest bằng Markdown/CSV/Sheet cũng được. Nếu phải dừng dự án vài tuần, có thể tiếp tục từ quyết định và tài sản đã khóa, không cần yêu cầu AI nhớ tất cả các phiên chat trước.


---

## 18. PILOT GATE — BÀI TEST BẮT BUỘC TRƯỚC SERIES

**Đợt 1:** khóa kịch bản pilot, Country/Culture Bible, nhân vật chính, môi trường, đạo cụ, giọng, diễn xuất và storyboard/animatic.

**Đợt 2:** sản xuất đoạn thử 60–90 giây có:

1. Một nhân vật qua ít nhất 5 góc camera.
2. Hai nhân vật nói luân phiên với **hai giọng khác nhau** và hai `SPEAKER_CHAR_ID` rõ ràng.
3. Một reaction shot: camera cắt sang người nghe nhưng giọng của người nói tiếp tục, **người nghe không nhép miệng sai**.
4. Một câu thoại off-screen/qua điện thoại (nếu phù hợp câu chuyện) để kiểm chứng routing.
5. Một câu code-switch hoặc bản dub thứ hai (với phim đa ngữ); bản gốc phải giữ đúng người nói.
6. Đi/chạy/dừng, tay chạm đạo cụ, camera tracking/dolly, ít nhất một match-on-action.
7. Cùng phòng từ hai góc, thay đổi ánh sáng, kiểm tra không đổi kiến trúc.
8. Toàn đoạn được dựng cùng thoại, SFX, ambience, nhạc và phụ đề; QC nghe nhìn ở tốc độ thực.

**Đợt 3:** hoàn thiện một tập pilot với đầy đủ 20 công đoạn; ghi tỉ lệ shot lỗi, số lượt tạo lại, các loại speaker swap, kết quả consistency, chi phí và QC master.

**Đợt 4:** chỉ nhân rộng sản xuất các tập sau khi test và pilot được duyệt. Nếu không đạt, điều chỉnh cách làm shot/AI trước, không ép sản xuất hàng loạt.


---

## 19. CẤU TRÚC TÀI LIỆU / TÀI SẢN (KHÔNG PHẢI CẤU TRÚC PHẦN MỀM)

```text
FILM_PROJECT/
├── 00_MASTER/
│   ├── PROJECT_BRIEF.md
│   ├── SERIES_BIBLE.md
│   ├── SEASON_OUTLINE.md
│   ├── STYLE_BIBLE.md
│   ├── MOTION_BIBLE.md
│   ├── COUNTRY_CULTURE_BIBLE.md
│   └── CONTINUITY_LEDGER.md
├── 01_CHARACTERS/
│   ├── CHARACTER_REGISTRY.md
│   └── CHAR_001/
│       ├── CHARACTER_BIBLE.md
│       ├── TURNAROUND_APPROVED/
│       ├── EXPRESSIONS_POSES/
│       ├── COSTUMES_STATES/
│       └── VOICE_MASTER/
├── 02_ENVIRONMENTS/
│   └── LOC_001/{FLOOR_PLAN, MULTI_VIEW, CAMERA_MAP, LIGHTING}/
├── 03_PROPS/
│   └── PROP_001/{MASTER_VIEWS, STATE_VARIANTS}/
├── 04_VOICE_AND_DIALOGUE/
│   ├── VOICE_REGISTRY.md
│   ├── DIALOGUE_REGISTRY.md
│   ├── PRONUNCIATION_LEXICON.md
│   ├── ORIGINAL_AUDIO/
│   ├── DUB_VARIANTS/
│   └── DIALOGUE_QC/
├── 05_EPISODES/
│   └── S01E01/
│       ├── EPISODE_SCRIPT.md
│       ├── SHOT_LIST.md
│       ├── STORYBOARD/
│       ├── PREVIS_ANIMATIC/
│       ├── SHOTS/
│       │   └── S01E01_SC015_SH004/
│       │       ├── SHOT_PACKAGE.md
│       │       ├── CHARACTER_VOICE_ASSET_BINDING.md
│       │       ├── REFERENCES/
│       │       ├── KEYFRAMES/
│       │       ├── PROMPTS/
│       │       ├── RAW_CLIPS/
│       │       ├── VERIFIED_CLIPS/
│       │       └── SHOT_QC.md
│       ├── SEQUENCES/
│       ├── AUDIO_ADR_LIPSYNC/
│       ├── EDIT_COLOR_MIX/
│       ├── SUBTITLE_DUB/
│       └── EPISODE_QC.md
├── 06_AI_CAPABILITY_TESTS/
├── 07_FINAL_MASTERS/
├── 08_RIGHTS_AND_RELEASES/
└── 09_ARCHIVE_BACKUPS/
```

Lưu ảnh reference gốc, phiên bản file và quyết định duyệt đi kèm. Với tài sản quan trọng nên ghi checksum (ví dụ SHA-256), metadata và ngày duyệt để tránh nạp nhầm phiên bản vào AI.


---

## 20. ĐẦU RA, NGHIỆM THU VÀ DANH SÁCH CHỐT

### Một tập phim được coi là hoàn thành khi

- **MỌI SCENE thuộc tập đã được duyệt C `APPROVED_FINAL`** với đúng bản video có hình/tiếng; không có scene HOLD hoặc REVISION_REQUESTED.

- Có `FINAL_MASTER` đã xem nghe từ đầu đến cuối, bản dựng đúng hình/tiếng.
- Nhân vật/đạo cụ/bối cảnh giữ đúng master; không còn lỗi continuity nghiêm trọng.
- **Mỗi câu thoại gắn đúng `DIALOGUE_ID`, `SPEAKER_CHAR_ID`, `VOICE_ID` và file audio**; lip-sync hoặc off-screen hợp lý; không sai người nói.
- Lời thoại hợp văn hóa/ngôn ngữ, phụ đề/phiên bản dub được duyệt riêng khi phát hành nhiều thị trường.
- Phân đoạn nối mượt, motion, camera và nhịp dựng có chủ ý; không còn lỗi vật lý/giật nhảy nghiêm trọng.
- Shot list, sequence QC, audio manifest, voice registry, continuity cuối tập, licenses và bản archive đầy đủ.
- Được người sản xuất ký duyệt `G10` cho **đúng phiên bản master và locale**; tất cả scene có phiếu duyệt A/B/C.

### Checklist điều kiện mở rộng sản xuất

- [ ] Có master thiết kế đa góc cho nhân vật/bối cảnh/đạo cụ quan trọng.
- [ ] Có danh sách `CHARACTER_ID`, `VOICE_PROFILE_ID`, `DIALOGUE_ID` và ngôn ngữ của từng câu.
- [ ] Có storyboard, camera layout, acting beats và animatic với thoại tạm.
- [ ] Đã test đúng năng lực AI/reference/giọng nói trong chế độ dùng thực tế.
- [ ] Đoạn test 60–90 giây không nhầm người nói, không đổi mặt, không giật đáng kể.
- [ ] Pilot một tập đã được duyệt cả shot, sequence, phim hình/tiếng và các bản ngôn ngữ liên quan.
- [ ] Có lịch sử phiên bản, giải pháp tạo lại shot lỗi, quyền sử dụng và backup.

### Quyết định thiết kế cuối cùng

1. Đây là **workflow**, không tự thiết kế/tạo phần mềm.
2. Hỗ trợ nhiều thể loại, anime/2D/3D/live-action và nhiều quốc gia/ngôn ngữ.
3. Khóa nhân vật và môi trường bằng bộ master đa góc + reference và QC thực tế.
4. Khóa lời thoại ở cấp `DIALOGUE_ID → SPEAKER_CHAR_ID → VOICE_PROFILE_ID → AUDIO_ASSET_ID` và timecode.
5. Khi camera cắt sang người nghe, lời thoại vẫn thuộc người nói ban đầu; **không tự chuyển tiếng sang người xuất hiện trên màn hình**.
6. AI video không có speaker control đáng tin cậy thì dùng shot tách người nói, video im lặng hoặc ADR/lip-sync phù hợp và duyệt lại.
7. Duyệt cả clip, sequence, tập và master bản địa hóa. Hard Fail không được bỏ qua dù điểm hình ảnh cao.
8. Chỉ sản xuất nhiều tập khi đoạn thử và pilot đạt mục tiêu đã chốt với video/âm thanh thật.

---

**Ghi chú phiên bản:** V3.2 kế thừa V3.0 và V2.1 cùng các phần mới: `COUNTRY/CULTURE`, `MASTER ASSET 360°`, `ACTING/INTERACTION`, `SPATIAL LAYOUT/PREVIS`, `AI CAPABILITY TEST`, `SEQUENCE QC`, `PRODUCTION MANAGEMENT`, `MULTILINGUAL POST`, và đặc biệt `DIALOGUE OWNERSHIP & VOICE LOCK`. Đây là bản quy trình dự thảo để vận hành/kiểm chứng, **chưa phải giấy chứng nhận đạt chuẩn điện ảnh hoặc cam kết mô hình AI tạo đúng 100%**.


---

## 21. THỰC HÀNH TRÊN CHATGPT (KHÔNG CẦN VIẾT PHẦN MỀM)

### 21.1. ChatGPT làm được gì?

| Công việc | Thao tác trên ChatGPT | Điều kiện / giới hạn |
|---|---|---|
| Phân tích ý tưởng, xây dựng series/tập/scene | Chat + tài liệu trong Project | AI đề xuất, bạn duyệt; rà logic và sự kiện |
| Nghiên cứu văn hóa, ngôn ngữ, phong tục | Yêu cầu tra nguồn, đánh dấu độ chắc chắn | Chi tiết nhạy cảm nên nhờ người bản địa xác nhận |
| Tạo Character/Environment Bible, prompt ảnh | Chat và công cụ hình ảnh khi có | Ảnh khác góc có thể lệch; không cam kết khóa 100% |
| Tạo storyboard, shot package, voice/dialogue registry | Chat + file MD/CSV/tệp tham chiếu | Người dùng duyệt; lưu file phiên bản mới |
| Gửi gói tạo video sang Muse | Xuất prompt & reference; thao tác trong nền tảng video | Không mặc định ChatGPT điều khiển trực tiếp dịch vụ ngoài |
| QC video/audio | Tải file/đoạn thực tế vào ChatGPT nếu tính năng hỗ trợ; cung cấp timecode và báo cáo | Không khẳng định đã xem/nghe nếu không truy cập tệp |
| Dựng, ADR, mix, xuất phim | Chuẩn bị edit decision list / bảng cue | Dùng editor hay công cụ phù hợp để xử lý media thật |

**Muse phân biệt sản phẩm:** URL https://muse.ai/ hiện được trang chủ mô tả là AI agent có cloud computer/browser, không phải bằng chứng chế độ text-to-video. Đừng đặt toàn bộ workflow trên giả định tài khoản Muse hỗ trợ khóa nhân vật hay rendering video nếu chưa thử trực tiếp. Các tính năng video Muse phải được thử nghiệm thực tế theo đúng chế độ và tài khoản đang dùng.

### 21.2. Tạo ChatGPT Project

1. Mở ChatGPT trên web → thanh bên → **New project**.
2. Đặt tên **AI MOVIE — [TÊN PHIM]**; mỗi series là một Project độc lập để tránh lẫn thế giới/nhân vật.
3. Trong Project, dùng menu **••• → Project settings** để dán toàn bộ `PROJECT_INSTRUCTIONS_V3_2.md` đi kèm.
4. Thêm `AI_MOVIE_FULL_WORKFLOW_V3_2.md` vào tài liệu của Project; khi sản xuất, bổ sung lần lượt `PROJECT_BRIEF`, `SERIES_BIBLE`, `CHARACTER_REGISTRY`, các ảnh reference đã duyệt, `DIALOGUE_REGISTRY`, `SCENE_REGISTRY`, `CONTINUITY_LEDGER`.
5. Tạo các chat theo nhiệm vụ: `00_SHOWRUNNER`, `01_WORLD_ASSETS`, `S01E01_SCRIPT`, `S01E01_SC001`, `S01E01_SC002`, `S01E01_QC` ... Mỗi chat dùng cùng nguồn master; nên xuất bản cập nhật vào Project sau mỗi cổng duyệt.
6. Khi AI đưa ra bản bạn thích, có thể dùng **Add to project sources** (nếu hiện trong menu tin nhắn), hoặc tải tệp Markdown đã xuất lên Project.

**Lưu ý:** Project giúp dùng chung context, nhưng không thay thế hệ thống quản lý phiên bản chắc chắn. Bản `APPROVED` được gắn mã phiên bản rõ ràng, lưu ngoài ChatGPT thêm một bản sao, và yêu cầu ChatGPT nêu file/version đã đọc. Đừng coi memory tự động là sổ cái phê duyệt.

### 21.3. Bắt đầu phim từ đúng một ý tưởng

Gửi vào chat `00_SHOWRUNNER`:

```text
BẮT ĐẦU DỰ ÁN PHIM theo AI MOVIE FULL WORKFLOW V3.2.
Ý tưởng của tôi: [VIẾT Ý TƯỞNG]
Phong cách hình ảnh (nếu có): [ĐIỆN ẢNH / ANIME / 2D / 3D ...]
Thể loại (có thể nhiều): [HÀNH ĐỘNG / TÌNH CẢM / ...]
Thời lượng / số tập (nếu biết): [ ... ]
Quốc gia / ngôn ngữ (nếu biết): [ ... ]

Chỉ làm giai đoạn PROJECT BRIEF; suy luận các chi tiết rõ ràng,
đề xuất lựa chọn khi thiếu dữ liệu, ghi DRAFT; chưa viết toàn bộ
phim, chưa tạo video. Trình tôi duyệt G1 trước khi tiếp tục.
```

Tiếp theo, nói `DUYỆT G1 V01` hoặc nêu phần muốn chỉnh. Chỉ khi bạn duyệt mới làm Series Bible, culture, season outline, script. Nhờ cách này bộ phim không bị AI tự quyết toàn bộ từ một câu ý tưởng.

### 21.4. Chạy quy trình cho từng scene

Sau khi episode script được duyệt, yêu cầu:

```text
Tạo SCENE REGISTRY cho S01E01. Liệt kê toàn bộ scene theo thứ tự,
độ dài dự kiến, mục tiêu truyện, địa điểm, cast, ngôn ngữ, và
continuity IN/OUT. Mỗi scene ở trạng thái DRAFT. Chỉ trình
SC001 / A (SCRIPT REVIEW), chưa làm storyboard hay video.
```

Tại chat scene `S01E01_SC001`:

```text
MỞ SCENE S01E01_SC001 — CỔNG A.
Đọc bản SERIES/EPISODE/CHARACTER/DIALOGUE hiện hành đã duyệt.
Trình SCENE SCRIPT, tên nhân vật, từng câu thoại với SPEAKER ID,
ngôn ngữ, người nghe, mục đích cảm xúc, continuity IN/OUT,
các điểm cần xác minh văn hóa. Xuất một SCENE REVIEW PACK V01.
CHỜ tôi duyệt A.
```

Sau duyệt A:

```text
DUYỆT SCENE S01E01_SC001 / A / V01.
Làm storyboard, shot list, camera blocking, acting beats,
key poses, thoại tạm, animatic PLAN và continuity.
Trình CỔNG B; không xuất gói sản xuất chính thức trước khi tôi duyệt.
```

Sau duyệt B:

```text
DUYỆT SCENE S01E01_SC001 / B / V01.
Xuất SHOT PACKAGE cho từng shot: character refs, environment refs,
asset map, camera & motion prompt, start/end state, duration,
dialogue routing và checklist QC. Tách prompt cho từng AI khi
đã biết chế độ. KHÔNG phát biểu đã tạo video.
```

Khi có video thật tạo bởi Muse: tải media thực tế (hoặc phần bằng chứng có thể kiểm tra) và nhắn:

```text
QC SHOT S01E01_SC001_SH004.
Đây là file video thật và shot package đã duyệt.
Kiểm tra người, ngoại hình, motion, camera, lời thoại,
voice, lip-sync, continuity. Nếu không truy cập được hình/tiếng,
trả NOT_VERIFIED và nêu dữ liệu cần kiểm tra; không tự PASS.
```

Khi tất cả shot hợp lệ, dựng scene ghép bên ngoài hoặc bằng công cụ phù hợp, rồi yêu cầu đánh giá bản scene có tiếng:

```text
MỞ SCENE S01E01_SC001 — CỔNG C.
Đánh giá bản VIDEO SCENE hoàn chỉnh tôi gửi (hình/tiếng).
Đối chiếu screenplay/shot/dialogue registry; báo lỗi có timecode,
các shot nào giữ, shot nào sửa. Trình tôi lựa chọn APPROVE,
REVISE, REGENERATE, RETURN_TO_SCRIPT hoặc HOLD. Không tự duyệt.
```

Cuối cùng: `DUYỆT SCENE S01E01_SC001 / C / V03` chỉ khi **bạn đã xem và nghe** bản scene tương ứng.

### 21.5. Điều hành và kiểm soát dài tập

- Cuối mỗi phiên: yêu cầu **CẬP NHẬT SCENE_REGISTRY, DIALOGUE_REGISTRY, CONTINUITY_LEDGER, DECISION_LOG**; chỉ sửa mục liên quan, xuất bản mới có số version.
- Đầu phiên mới: yêu cầu **BÁO CÁO TRẠNG THÁI PHIM** từ các file hiện hành, còn scene nào ở A/B/C, media nào thiếu và bước duyệt kế tiếp.
- Sửa scene: `SỬA SCENE S01E01_SC015 / B / V02: [ý kiến]`, yêu cầu báo cáo phạm vi ảnh hưởng và giữ shot approved không liên quan.
- Trước khi khóa episode: xuất `EPISODE_CONTINUITY_QC` và `DIALOGUE_COVERAGE_REPORT`, xác nhận **mọi scene C đã APPROVED**.
- Không đánh dấu sản xuất hoàn thành chỉ vì prompt và danh sách đã đủ; phải có file media thực tế và người duyệt.

### 21.6. Work mode (nếu tài khoản hiển thị)

Có thể dùng **Work** cho tác vụ dài nhiều tài liệu hoặc thao tác qua ứng dụng được hỗ trợ. Tuy nhiên nó không thay thế điều kiện phê duyệt scene; yêu cầu Work dừng ở từng gate và trình kết quả. Work trên web không tự đọc được mọi file cục bộ; cần tải/chia sẻ tài liệu hoặc dùng chế độ có quyền truy cập phù hợp. Dùng **Chat trong Project** là cách bắt đầu nhẹ nhàng nhất; không bắt buộc tạo GPT riêng hoặc viết code.

### 21.7. Vòng sản xuất thử nhỏ bắt buộc

Trước 10 tập x 30 phút: dựng một đoạn 60–90 giây có ít nhất 2 nhân vật, 2 ngôn ngữ nếu phim cần, cảnh góc đổi, hành động trao đạo cụ, camera tracking, thoại người nói ngoài khung hình. QC shot + scene + sequence, sau đó làm một tập pilot. Nếu ảnh nhân vật đa góc, giọng, lip-sync hoặc motion chưa đạt, quay lại sửa master/reference hoặc chế độ AI trước khi mở rộng.

---

## 21A. SỬ DỤNG V3.4 TRONG CHATGPT PROJECT — ĐÃ TÍCH HỢP CÁC SKILL

**Cách cập nhật từ V3.2:** 1) Trong Project, thêm file `AI_MOVIE_FULL_WORKFLOW_V3_4_MUSE_INTEGRATED.md` như nguồn mới; 2) cập nhật phần Project Instructions bằng nội dung `PROJECT_INSTRUCTIONS_V3_4.md`; 3) đánh dấu V3.2 là lưu trữ và tránh dùng đồng thời làm nguồn quy tắc ưu tiên. Không có chuyện tải file `.md` là một skill bên ngoài được cài tự động hoặc Muse được cấp quyền điều khiển.

**Trình tự dùng thật:**

1. `BẮT ĐẦU PHIM: [ý tưởng]` → AI phân tích và đề xuất brief, phong cách, quốc gia, ngôn ngữ, sub; bạn duyệt brief.
2. `XÂY SERIES BIBLE` → chuyện toàn mùa + nhân vật + master voice/identity; bạn duyệt và khóa.
3. `MỞ TẬP S01E01` → kịch bản tập, danh sách scene, bản đồ continuity; bạn duyệt cấu trúc tập.
4. `MỞ SCENE S01E01_SC001 - GATE A` → AI trình script, người nói/giọng, thoại bản địa; bạn `DUYỆT ... A Vxx` hoặc `SỬA ...`.
5. `LẬP STORYBOARD SCENE ... - GATE B` → nhóm đạo diễn tạo shot breakdown, camera, multi-view references, previs; bạn duyệt B.
6. `XUẤT MUSE SHOT PACKAGE SCENE ...` → AI biên dịch **prompt cho từng shot**, mapping refs, tệp cần tải, bảng giới hạn và phương án thoại. Bạn chuyển thủ công sang Muse hoặc công cụ đã kết nối/được phép.
7. `KIỂM TRA MEDIA SCENE ...` → bạn đưa video/audio thật; AI báo cáo phần đã kiểm được và phần cần người xem/nghe.
8. `TRÌNH DUYỆT SCENE ... GATE C` → phát lại scene có hình/tiếng/sub preview; bạn duyệt hoặc yêu cầu sửa shot có lỗi.
9. `GHÉP SEQUENCE / KIỂM TRA CONTINUITY` → sau C, dựng sequence và rà liên tục;
10. `XUẤT SUB VI EN / NGHIỆM THU TẬP` → tạo SRT/VTT, kiểm tra audio master, QC toàn tập rồi xuất bản.

**Lệnh điều khiển chính xác:**

```text
BẮT ĐẦU PHIM: [ý tưởng]
DUYỆT PROJECT_BRIEF V01
MỞ SCENE S01E01_SC001 GATE A
DUYỆT SCENE S01E01_SC001 A V01
LẬP STORYBOARD SCENE S01E01_SC001 GATE B
DUYỆT SCENE S01E01_SC001 B V01
XUẤT MUSE SHOT PACKAGE S01E01_SC001
KIỂM TRA VIDEO SHOT S01E01_SC001_SH001
TRÌNH DUYỆT SCENE S01E01_SC001 GATE C
SỬA SCENE S01E01_SC001: giữ SH001/SH003, sửa SH002 vì sai mặt Lan
DUYỆT SCENE S01E01_SC001 C V02
XUẤT SUB VI EN CHO S01E01
```

**Yêu cầu minh bạch:** `CHƯA TẠO` ≠ `ĐÃ GỬI JOB` ≠ `JOB HOÀN TẤT` ≠ `ĐÃ XEM MEDIA` ≠ `ĐÃ DUYỆT`. Chỉ ghi trạng thái mà bằng chứng hiện có hỗ trợ.

**Nguồn tham khảo:**

- Skill 1: https://github.com/masonmosen/muse-video-prompt-skill/blob/master/SKILL.md
- Six-part prompt: https://github.com/masonmosen/muse-video-prompt-skill/blob/master/references/prompt-template.md
- Skill 2: https://github.com/sonlovinbot-team/Muse-animated-short-film/blob/main/SKILL.md
- Bài học phim mẫu: https://github.com/sonlovinbot-team/Muse-animated-short-film/blob/main/references/08-lessons.md
- Skill 3: https://github.com/LuoJiangYong/muse-video-skill/blob/main/SKILL.md
- Skill 4: https://github.com/czg86389-hub/muse2api

**Nguồn bên thứ ba không được coi là tài liệu chính thức chứng minh tính năng được bật trong tài khoản Muse của người dùng.** Đặc tả V3.4 là một quy trình áp dụng kỹ thuật đã nghiên cứu, chưa phải bằng chứng nghiệm thu video thực.

---

## 21B. CẬP NHẬT CHATGPT PROJECT V3.5 — KHÔNG CẦN BẠN TẢI TỪNG SKILL GITHUB

1. Nhận `AI_MOVIE_FULL_WORKFLOW_V3_5_MUSE_ONLY.md` và `PROJECT_INSTRUCTIONS_V3_5_MUSE_ONLY.md` được tạo từ quá trình đọc GitHub công khai.
2. Trong Project ChatGPT của bạn, thêm bản V3.5 vào **Sources**, thay **Instructions** bằng nội dung file Instructions V3.5. Đánh dấu V3.4/V3.2 là archive để tránh ưu tiên xung đột. Tôi **không thể tự sửa Sources/Instructions của Project chỉ bằng việc tạo MD tại cuộc trò chuyện này**.
3. ChatGPT đọc tài liệu này và các Asset Master của dự án, dùng lệnh `BẮT ĐẦU PHIM: ...`, `MỞ SCENE <ID> GATE A`, `DUYỆT SCENE <ID> A Vxx`, `XUẤT MUSE SHOT PACKET <ID>`, `KIỂM TRA VIDEO <ID>`, `TRÌNH DUYỆT SCENE <ID> GATE C`.
4. Bạn có thể gửi video Muse hoặc kết quả ra ngoài vào Project để ChatGPT hỗ trợ đánh giá. Nếu không đọc được audio/video thì ghi UNKNOWN hoặc yêu cầu bạn duyệt bằng mắt/tai, không bịa đã xem.
5. Các kho skill có đường dẫn trong Chương 11B. **Bạn không cần lên GitHub tự tải hay chọn file để tôi hoàn thiện tài liệu**: tôi đã đọc nguồn công khai và tổng hợp vào V3.5. Nhưng để **cài skill chạy bên trong tài khoản Muse** hoặc kết nối API bên thứ ba, cần khả năng cài đặt thực tế của Muse, quyền truy cập và hành động cho phép; không khẳng định đã cài.
6. Trước pilot, xác minh 3 nhóm: `CHARACTER_REF_5_ANGLE`, `2_PERSON_DIALOGUE_LOCK`, `MOTION_CAMERA_STABILITY`. Nếu không đạt, dừng sản xuất hàng loạt và báo độ chênh lệch.

**Lệnh để bắt đầu sau khi thêm Sources:**

```text
Dùng AI MOVIE FULL WORKFLOW V3.5 MUSE ONLY.
Đọc toàn bộ master/registry hiện có; báo mức độ sẵn sàng Muse theo từng nhóm kỹ năng.
Bắt đầu từ ý tưởng của tôi và trình cổng duyệt Project hoặc Scene phù hợp.
Không gọi dịch vụ trả phí, không cài skill hay tự gửi job Muse nếu chưa có quyền.
Mỗi Scene phải được tôi duyệt A, B, C; tuyệt đối không tráo nhân vật, giọng, câu thoại.
```

## PHỤ LỤC A. DANH MỤC PHONG CÁCH VÀ STYLE BIBLE CHI TIẾT

**Không gộp lẫn ba khái niệm:**

| Thành phần | Ví dụ lựa chọn | Vai trò |
|---|---|---|
| **Thể loại nội dung** (`GENRE`) | Hành động, phiêu lưu, tình cảm, kinh dị, trinh thám, hài, giả tưởng, khoa học viễn tưởng, lịch sử, võ thuật, gia đình | Chọn nhiều thể loại kết hợp được |
| **Phong cách hình ảnh** (`VISUAL_STYLE`) | Điện ảnh người thật (live-action), anime 2D, hoạt hình 2D, hoạt hình 3D, bán hiện thực, stop-motion | Ấn định ngôn ngữ tạo hình |
| **Phong cách chuyển động** (`MOTION_STYLE`) | Realistic biomechanics, anime timing, stylized 3D arcs, 2D limited animation, stop-motion cadence | Ấn định luật vận động |

Ví dụ: `GENRE = Fantasy + Adventure + Horror`, `VISUAL_STYLE = Anime 2D`, `MOTION_STYLE = Anime cinematic timing`.

**Quy tắc:** Khóa phong cách chủ đạo sau khi duyệt `STYLE_BIBLE`. Nếu chủ đích phim thay đổi style trong hồi ức/giấc mơ, phải khai báo `STYLE_VARIANT` theo phân đoạn, không để AI tự đổi ngẫu nhiên.

### STYLE BIBLE chứa tối thiểu

- Thiết kế nhân vật (khuôn mặt, tỉ lệ, chất liệu, nét vẽ, đổ bóng).
- Bảng màu, ánh sáng, tương phản, kết cấu, mức độ chân thực.
- Loại khung hình, ống kính/góc máy, độ sâu trường ảnh (nếu áp dụng).
- Chuẩn chuyển động theo phong cách; nguyên tắc motion blur, hold frames, timing.
- Tỷ lệ khung hình, độ phân giải mục tiêu, fps timeline và chính sách đồng bộ fps nguồn.
- Các đặc điểm **không được thay đổi**, các biến thể **được phép thay đổi**.

---


---

## NGUỒN SKILL GITHUB BỔ SUNG (ĐÃ TRUY CẬP NGÀY 23/11/2026)

- https://github.com/dichenxiang/muse-video-prompt/blob/main/SKILL.md
- https://github.com/dichenxiang/muse-video-prompt/blob/main/references/director-intake.md
- https://github.com/dichenxiang/muse-video-prompt/blob/main/references/visual-parameters.md
- https://github.com/corporealinc/muse-video-master-skill/blob/main/SKILL.md
- https://github.com/corporealinc/muse-video-master-skill/blob/main/references/model-notes.md
- https://github.com/corporealinc/muse-video-master-skill/blob/main/references/dialogue.md
- https://github.com/czg86389-hub/muse2api/blob/main/skills/muse-video/SKILL.md
- https://github.com/Git-FED/MuseAi-Skill-video-editing/blob/main/skills/muse-video-editor/SKILL.md
- https://github.com/TScadden/muse-skills/blob/main/catalog.json
- https://github.com/TScadden/muse-skills/blob/main/skills/real-sfx/SKILL.md
- https://github.com/TScadden/muse-skills/blob/main/skills/sound-design-pass/SKILL.md

Các đường dẫn GitHub là tài liệu tham khảo; không đồng nghĩa đã clone/cài/chạy script, có credential hay được phép truy cập tài khoản người dùng. Các skill có thể thay đổi sau ngày này. Ưu tiên thử nghiệm trực tiếp Muse trước khi quyết định tính năng sản xuất.

## NGUỒN THAM KHẢO CHO THAO TÁC CHATGPT VÀ XÁC MINH MUSE

- OpenAI — Projects in ChatGPT: https://help.openai.com/en/articles/10169521-projects-in-chatgpt
- OpenAI — ChatGPT Work and Codex: https://help.openai.com/en/articles/20001275-chatgpt-work-and-codex
- OpenAI — Custom GPT retirement / migration FAQ (11/12/2026): https://help.openai.com/en/articles/20001519-custom-gpt-retirement-and-migration-faq
- Muse, trang chủ do người dùng cung cấp: https://muse.ai/

*Lưu ý: khả năng và giao diện dịch vụ có thể thay đổi sau ngày biên soạn. Chỉ áp dụng mô tả tính năng khi đã kiểm tra ở tài khoản/chế độ đang dùng.*
