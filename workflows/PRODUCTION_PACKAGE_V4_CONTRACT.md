# HUNGPV AI MOVIE STUDIO — PRODUCTION PACKAGE v2.0 (MUSE ONLY)

**Đây là hợp đồng DỮ LIỆU bắt buộc cho Workflow V4.0 và tool R5.** Workflow chỉ xuất gói khi thực sự có file ảnh nhân vật/bối cảnh/storyboard. Tool không thể dùng một đường dẫn hoặc mô tả văn bản thay cho file ảnh.

## 0. Đầu vào và đầu ra

- INPUT: `REQUEST.ZIP` được R5 Tab 02 xuất, `manifest.json` có `schema_version: "2.0"`, `package_type: "REQUEST"`, `task_type: "PRODUCTION_PACKAGE"`.
- OUTPUT: `PRODUCTION_PACKAGE.zip`, `schema_version: "2.0"`, `package_type: "PRODUCTION_PACKAGE"`, `task_type: "PRODUCTION_PACKAGE"`.
- BẮT BUỘC giữ nguyên `project_id`, `request_id`, `base_revision`, `task_type` từ task. Không tự tạo ID khác.
- Công cụ chỉ nhận `production_readiness: "READY_FOR_REVIEW"` sau kiểm tra đầy đủ. Dù READY_FOR_REVIEW, **mọi ảnh và Gate A/B/C vẫn là DRAFT** cho tới khi người dùng duyệt.
- Gói thiếu ảnh thực tế không được tự nhận là COMPLETE; trình bày thiếu sót và chỉ xuất gói INCOMPLETE để tham khảo, R5 sẽ cố ý chặn import như PRODUCTION_PACKAGE.
- Toàn bộ ZIP là dữ liệu: **cấm** API key, proxy, cookie, mã thực thi, file HTML/JS, `.exe`, `.bat`, `.py`, `.dll`, `.ps1`, symlink, đường dẫn ngoài ZIP, ảnh URL thay ảnh thật.
- Giới hạn R5 Preview: ZIP nén <=512 MB; tổng giải nén <=1 GB; tối đa 2300 file; mỗi ảnh <=12 MiB, PNG/JPG/WEBP, mỗi tài liệu <=3 MiB, tên an toàn chỉ `A-Z a-z 0-9 _ . / -`; ảnh tối thiểu 64×64 pixel.
- Với dự án dài vượt giới hạn, cần chia batch REQUEST theo tập/Scene ở bản sau; không tự chia gói rồi tự nhận R5 có thể nhập nhiều chunk cùng `request_id`.

## 1. Cấu trúc bắt buộc

```text
PRODUCTION_PACKAGE.zip
├── manifest.json
├── result.json
├── script/story_bible.md
├── script/screenplay.md
├── script/continuity.md
├── script/audio_plan.md
├── qc/checklist.json
├── skills/skill_report.json
└── assets/
    ├── CHAR_HERO/portrait.png
    ├── CHAR_HERO/fullbody.png
    ├── LOC_GATE/courtyard.png
    └── SC_OPEN/storyboard.png
```

Có thể thêm các tài liệu text khác, ảnh được đăng ký trong `assets`, `script/episodes.json`, `subtitle/draft_vi.srt` và `subtitle/draft_en.srt` nếu cần. `manifest.json` phải kê **tất cả file còn lại**, kể cả tài liệu mở rộng. Tool không thực thi bất kỳ file nào.

## 2. Manifest và hash

```json
{
  "contract": "HUNGPV_MOVIE_ZIP",
  "schema_version": "2.0",
  "package_type": "PRODUCTION_PACKAGE",
  "project_id": "MOV_XXXXXXXXXX",
  "request_id": "REQ_XXXXXXXXXXXXXX",
  "base_revision": 0,
  "task_type": "PRODUCTION_PACKAGE",
  "created_at": "2026-11-24T00:00:00Z",
  "files": [
    {"path": "result.json", "bytes": 12345, "sha256": "<64 hex lowercase>"},
    {"path": "assets/CHAR_HERO/portrait.png", "bytes": 10000, "sha256": "<64 hex lowercase>"}
  ]
}
```

Tính SHA-256 trên đúng bytes sau khi đóng gói (UTF-8 khi là text), không dùng hash của tên file. `manifest.json` không liệt kê chính nó. Khi có file sửa, tính lại bytes/hash. Tool từ chối ZIP không khớp.

## 3. result.json: field bắt buộc

```json
{
  "project_id":"MOV_XXXXXXXXXX",
  "request_id":"REQ_XXXXXXXXXXXXXX",
  "base_revision":0,
  "task_type":"PRODUCTION_PACKAGE",
  "production_readiness":"READY_FOR_REVIEW",
  "missing_assets":[],
  "characters":[
    {"key":"hero","name":"Nhân vật chính","description":"Face/Body/Costume/Voice Bible..."}
  ],
  "environments":[
    {"key":"palace","name":"Sân cung điện","description":"Floorplan/Time/Weather/Architecture Bible..."}
  ],
  "scenes":[
    {"key":"opening","episode_id":"S01E01","title":"Xuyên không","script":"Kịch bản và diễn biến...",
     "estimated_seconds":16,"character_keys":["hero"],"environment_key":"palace",
     "dialogues":[{"speaker_key":"hero","text":"Đây là đâu?","language":"vi-VN",
                   "subtitle_vi":"Đây là đâu?","subtitle_en":"Where am I?"}]}
  ],
  "shots":[
    {"key":"opening_1","scene_key":"opening","prompt":"Complete English Muse cinematic video prompt...",
     "estimated_seconds":8,"character_keys":["hero"],"environment_key":"palace",
     "reference_asset_keys":["hero_portrait","palace_wide","opening_board"],
     "camera":{"shot_size":"close_to_wide","movement":"dolly_back"},
     "action":{"0-3s":"eyes open", "3-8s":"wakes and stands"},
     "lighting":"Dawn mist, warm side light", "audio":{"dialogue_ids":["D001"],"ambience":"birds"},
     "negative_prompt":"No facial drift, no disappearing props"}
  ],
  "assets":[
    {"asset_key":"hero_portrait","owner_type":"character","owner_key":"hero",
     "role":"portrait","path":"assets/CHAR_HERO/portrait.png","sha256":"<sha256 bytes>"},
    {"asset_key":"palace_wide","owner_type":"environment","owner_key":"palace",
     "role":"wide_day","path":"assets/LOC_GATE/courtyard.png","sha256":"<sha256 bytes>"},
    {"asset_key":"opening_board","owner_type":"storyboard","owner_key":"opening",
     "role":"storyboard","path":"assets/SC_OPEN/storyboard.png","sha256":"<sha256 bytes>"}
  ]
}
```

`key` phải duy nhất trong nhóm và đúng mẫu `[A-Za-z][A-Za-z0-9_-]*`. `asset_key` duy nhất trên toàn gói; không đăng ký trùng một đường dẫn cho hai asset. Mỗi nhân vật, bối cảnh và Scene **phải có ít nhất một ảnh thật**. Mỗi Shot có 1–10 `reference_asset_keys`, theo đúng thứ tự gửi Muse, không trùng khóa. Ảnh tham chiếu chỉ được thuộc nhân vật/bối cảnh xuất hiện ở Shot hoặc storyboard của Scene đó. Các Shot chỉ dùng camera/action/lighting/audio được trình bày rõ; thời lượng lựa chọn phải nằm trong những giá trị gateway thực sự hỗ trợ (hiện ưu tiên 5/6/8/10 giây, sẽ kiểm tra trên gateway thực).

**Không ghi** `status: APPROVED` vào kịch bản, không đặt `a_rev`, `b_rev`, `c_rev` hay cờ duyệt trong ZIP. Chỉ người dùng trong tool được duyệt.

## 4. Bảo đảm continuity và dialogue

- `CHAR_ID`/key được dùng xuyên suốt; cùng nhân vật không sinh nhiều khuôn mặt làm Master khác nhau không giải thích.
- `LOC_ID`/key phải nhất quán kiến trúc, ánh sáng, hướng, đạo cụ, lịch sử thay đổi theo scene.
- Người nói trong scene.dialogues phải xuất hiện trong scene.character_keys. Nên có `dialogue_id` ổn định và `speaker_key`; hiện R5 sinh ID nội bộ khi nhập. Lập voice profile trong `script/audio_plan.md` và giữ liên kết khi cắt camera sang người nghe.
- Shot mô tả thời gian diễn tiến, camera blocking, hành động được phép, costume state, audio & negative constraints; prompt Muse ngắn gọn, có trình tự.
- Các ảnh Master phải là ảnh thực được sinh/đính kèm bằng công cụ ảnh; không dùng ảnh tìm web chưa có quyền, đường dẫn giả hay khung trống.

## 5. Skill report phải trung thực

`skills/skill_report.json` phải ghi với mỗi skill: `name`, `source_url`, `availability` (`verified_loaded`, `linked_only`, `not_available`), `applied_to`, `evidence`. Các kỹ thuật cần áp dụng gồm 6-role director, 6-part prompts, character sheets, keyframes, continuity, audio, QC. **Không khẳng định đã đọc skill chỉ vì một GitHub URL có mặt trong danh sách.** Khi skill người dùng đã add ở ChatGPT Project không thể truy cập, ghi rõ `not_available` và dùng hướng dẫn công khai đã xác minh, không giả mạo.

## 6. Chạy tiếp sau import (R5)

1. Tab 02: `IMPORT PRODUCTION_PACKAGE.ZIP`; kiểm tra schema/sha/ảnh/speaker/reference, chỉ STAGE.
2. Người dùng `ÁP DỤNG DRAFT`; ảnh copy vào `media/<project>/production/` và gallery Tab 03/04. Giữ cả thư mục staging để tham khảo tài liệu Story Bible.
3. Xem ảnh Gallery, chọn Master và duyệt; storyboard có preview Tab 05.
4. Duyệt Gate A (kịch bản), Gate B (Storyboards/Shot/Master).
5. Tab 06: gửi Muse2API `POST /v1/videos` với prompt + `images` có thứ tự, thông qua API key cục bộ; poll, download và xem video.
6. QC thủ công/Gate C rồi dựng phim. **Chưa thể tự khẳng định lời thoại/giọng nói có lip-sync chính xác nếu chưa qua QC.**

## 7. Đầu ra khi công cụ tạo ảnh không khả dụng

Không sinh một `PRODUCTION_PACKAGE.zip` giả. Có thể trả một `PREPROD_INCOMPLETE.zip` (R5 không nhập dưới dạng Production) hoặc danh sách thiếu assets; khi có chức năng tạo ảnh, xử lý tiếp. Không bắt người dùng chấp nhận gói không đủ rồi tiêu Muse để lấp tùy tiện.
