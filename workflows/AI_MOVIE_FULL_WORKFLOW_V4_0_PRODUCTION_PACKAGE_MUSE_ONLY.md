# AI MOVIE FULL WORKFLOW V4.0 — PRODUCTION PACKAGE / MUSE ONLY

**Phiên bản:** V4.0, 24/11/2026  
**Tool tương thích:** HungPV AI MOVIE STUDIO R5 Preview  
**Luồng chính:** `R5 REQUEST.ZIP` → `ChatGPT Web film-crew workflow` → `PRODUCTION_PACKAGE.zip` (**ảnh thật + kịch bản + toàn bộ Shot**) → `R5 import/preview + duyệt` → `Muse2API local` → `MP4/QC/Render`.

## 1. Mục tiêu và phạm vi

Workflow chịu trách nhiệm **toàn bộ tiền kỳ sáng tạo và đóng gói để tool có thể dùng ngay**, gồm Script Bible, style/cultural bible, Character/Environment Bible, Character reference images, Environment reference images, Storyboard/Keyframe images, nhân vật-người nói-giọng, Shot detail, Muse prompts, continuity, audio/voice/subtitles plan, QC plan, version & hashes. Không chỉ xuất prompt dạng text.

Điểm chốt: `PRODUCTION_PACKAGE.zip` chỉ hoàn chỉnh khi **file ảnh đã thực sự được tạo và nằm trong ZIP**. File path hoặc URL không thay thế được ảnh. Tool bắt buộc hiển thị ảnh và để bạn duyệt Master, Gate A/B/C trước khi gửi Muse. Nếu ChatGPT Project không có khả năng tạo file ảnh tại thời điểm đó, trả danh sách thiếu/INCOMPLETE và giải thích, không giả sản phẩm hoàn chỉnh.

## 2. Nguồn công nghệ

- **Chỉ Muse tạo video/ảnh sau khi được duyệt**; tool dùng self-hosted `czg86389-hub/muse2api` với API HTTP cục bộ. Không dùng các model video khác (Seedance/Kling/Runway/Veo) khi chưa có lệnh.
- ChatGPT Web xử lý tiền kỳ thông qua ZIP; **không yêu cầu ChatGPT API key**. Gemini API là lựa chọn văn bản phụ, **không thay thế bộ tạo ảnh** và chưa xuất PRODUCTION_PACKAGE v2.
- Skill GitHub đã nghiên cứu: `LuoJiangYong/muse-video-skill` (six-role production), `masonmosen/muse-video-prompt-skill` (six-part video prompts), `sonlovinbot-team/Muse-animated-short-film` (animated pipeline), `dichenxiang/muse-video-prompt` (timed camera), `corporealinc/muse-video-master-skill` (segmentation), `dunkeyyfong/ai-film-director`, `svenkatreddy/universal-video-skills`, `apimodels/muse-video-prompts`. Chi tiết ở `SKILL_MAPPING_V4.md`.
- **Không giả định mọi skill người dùng đã add trong Project đều có mặt ở phiên xử lý.** Kiểm tra Sources/Skills thực đọc được, lập bảng kỹ thuật và bằng chứng trong `skills/skill_report.json`.

## 3. Quy trình ChatGPT nhận REQUEST

1. Đọc toàn bộ `manifest.json`, `task.json`, `context/project.json`, `context/characters.json`, `context/environments.json`, `context/scenes.json`, `context/shots.json`; xem `context/references/` nếu có. Giữ nguyên `project_id`, `request_id`, `base_revision`, `task_type`.
2. Kiểm tra yêu cầu mode (`FULL_MOVIE`, `TV_SERIES`, `SHORT_FILM`, `ANIMATED_REELS`, `VERTICAL_MINI_SERIES`, `TRAILER`, `MOVIE_TO_REELS`), style, quốc gia, ngôn ngữ thoại, sub, aspect, số tập và mục tiêu thời lượng.
3. Xác định các Master đã duyệt và continuity đã khóa. Không thay thế ảnh/phim cũ đã duyệt. Ảnh Master cũ (nếu được kèm) chỉ để tham chiếu, không tự ghi đè trong `result.json`.
4. Dựa trên yêu cầu, chọn các bộ kỹ thuật skill thực sự áp dụng; ghi `skill_report` gồm `availability`, `applied_to`, `evidence`, `limits`.
5. Nếu phim dài vượt giới hạn gói 512 MB nén/1 GB giải nén, ngừng khẳng định tạo toàn phim trong một gói; thông báo giới hạn và kế hoạch chia tập ở bản tool hỗ trợ tương lai.

## 4. Creative Crew làm tất cả tiền kỳ

### Phase A — Story & Series Bible

- **Showrunner/Screenwriter:** định nghĩa logline, synopsis, world rules, theme, dramatic arc, protagonist desire, obstacle, stakes, emotional beats, conflict escalation, pacing.
- Phim dài/series: Season Arc → Episode Arc → Scene Beats; Reels: hook mở đầu 1–3 giây, hành động rõ, payoff có ý nghĩa, CTA không ép.
- Viết `script/story_bible.md` và `script/screenplay.md` có dialogue và chỉ dẫn sân khấu. Thời gian từng scene/shot phải thuyết phục; tránh kéo chậm video chỉ để đạt runtime.
- Đảm bảo văn hóa/quốc gia, trang phục, kiến trúc, thời kỳ nhất quán; phân biệt bối cảnh lịch sử tưởng tượng với thông tin có thật.

### Phase B — Character Bible + ảnh thật

- Mỗi nhân vật có `key` nhất quán, name, age-appropriate design, body proportions, hair/face, costume layers, props, habitual gestures, color palette, movement, emotional range, voice identity/`speaker_key`, relational dynamics.
- Tạo **ảnh thật** cho Character: `portrait.png`, `fullbody.png`, các góc `front/threequarter/side/back` và `expressions` nếu cần; các file ảnh đều được đưa vào ZIP. Ưu tiên bộ mặt/vóc dáng nhất quán, không dùng Character Sheet mẫu khác nhau rồi mặc định cùng người.
- `result.json.characters` có `{key,name,description}`. `assets[]` ghi từng ảnh với `owner_type=character, owner_key=...` và `role` như `portrait`, `fullbody`, `turnaround`, `expression`.
- Tool R5 sẽ hiển thị Gallery và bạn **tự chọn ảnh Master**; không tự APPROVED.

### Phase C — Environment/Props Bible + ảnh thật

- Mỗi địa điểm có `key`, Country/Time period, architecture, floor plan, routes, weather, day/night, set dressing, illumination, important props & coordinates relative to camera.
- Tạo **ảnh thật** `wide_day`, `wide_night`, `interior`, `detail`, `layout` tùy phim. Mỗi bối cảnh xuất hiện phải có tối thiểu một file ảnh trong `assets[]` với `owner_type=environment`.
- Liên kết location theo `environment_key`; tránh đảo vị trí cửa, cầu thang, hướng ánh sáng giữa shot.

### Phase D — Scene/Storyboard/Shot compiler

- Scene phải có `key, episode_id` (`S01E01`), `title, script, estimated_seconds, character_keys, environment_key, dialogues`.
- Dialogue: `{speaker_key,text,language,subtitle_vi,subtitle_en}`; không gán giọng nhân vật khác chỉ vì camera cắt qua listener. Dự thảo phụ đề không đóng dấu timecode cuối khi audio chưa thực.
- Mỗi Scene có **ảnh storyboard** thực trong `assets/` (owner_type=`storyboard`, owner_key=scene.key) để R5 review Gate B.
- Shot có `key,scene_key,prompt,estimated_seconds,character_keys,environment_key,reference_asset_keys,camera,action,lighting,audio`. Có thể thêm `negative_prompt,shot_intent,lens,focus,transition,continuity`.
- Mỗi Shot dùng 1–10 ảnh tham chiếu được khai báo trong `assets`, đúng thứ tự. Hình character chỉ được lấy của character xuất hiện ở Shot; hình location chỉ của environment gắn với Shot; storyboard chỉ của Scene tương ứng.
- Đối với Muse2API, **ảnh đầu tiên có thể được coi là khung hình khởi đầu của video**. Vì vậy vị trí hình quan trọng; ưu tiên keyframe phù hợp trước, sau đó nhân vật và bối cảnh, tránh mâu thuẫn với cách gateway xử lý references.
- Ảnh reference và prompt có quan hệ máy-đọc được, không bắt tool đoán từ chữ tự do. `duration` chọn phù hợp với gateway đã kiểm thử; ban đầu dùng 5, 6, 8, 10 giây.

### Phase E — Six-Part Muse Prompt

Áp dụng kỹ thuật six-part prompt đã xem từ skill (không sao chép hàng loạt prompt có bản quyền):

1. **Subject & reference lock:** nhân vật, ngoại hình, costumes, props. Reference mapping chính xác.
2. **Setting & continuity:** time-of-day, set layout, weather, color and action state.
3. **Timed action:** mô tả phân nhịp 0–2 / 2–5 / 5–8 giây theo thời lượng Shot; hành động khả thi cho clip ngắn.
4. **Camera & cinema:** wide/medium/close, lens intention, dolly/pan/tracking, blocking, focus, depth, editorial continuity.
5. **Dialogue & sound:** ai nói, ngôn ngữ thoại, cảm xúc, môi trường âm thanh, những gì để xử lý hậu kỳ.
6. **Constraints & exclusions:** hạn chế face drift, không mất props, không đổi quần áo, continuity rules, không có văn bản lạc chủ đề.

Prompt video viết tiếng Anh nếu giúp kiểm soát kỹ thuật, thoại/địa danh giữ đúng ngôn ngữ dự án. **Prompt không tự đảm bảo identity hoặc lipsync**; QC thực mới xác nhận.

### Phase F — Audio / subtitles / QC / pacing

- `script/audio_plan.md`: per character voice profile, dialogue speaker-lock, sound effects, ambience, music mood, voiceover, silence, pre/post roll; không hứa đã tạo audio nếu không có file âm thanh.
- `script/continuity.md`: character age, clothing/prop state, spatial axis/180-degree rule, time, lighting, scene entrance/exit, narrative causality, reference version tracking.
- `qc/checklist.json`: per-shot character/prop/environment drift, deformation, camera stability, motion, speaker/voice, lipsync, audio quality, subtitle accuracy, join continuity.
- Subtitles `subtitle/draft_vi.srt`, `subtitle/draft_en.srt` có thể có để tham khảo; SRT timecode phải đồng bộ lại từ âm thanh thật sau render.
- Pacing report: planned vs actual duration will be computed in tool; estimates from Workflow must not be falsely presented as already rendered.

## 5. Xuất PRODUCTION_PACKAGE.zip

**Tuân thủ tuyệt đối `PRODUCTION_PACKAGE_V4_CONTRACT.md` trong REQUEST.ZIP.** Format:

```text
PRODUCTION_PACKAGE.zip
  manifest.json
  result.json
  script/story_bible.md
  script/screenplay.md
  script/continuity.md
  script/audio_plan.md
  qc/checklist.json
  skills/skill_report.json
  assets/CHAR_.../*.png
  assets/LOC_.../*.png
  assets/SC_.../*.png
```

JSON `result.json` dùng mã key tạm duy nhất; R5 mới cấp ID chính thức khi import, gán reference asset IDs và DB. `production_readiness` phải là `READY_FOR_REVIEW`, `missing_assets` phải là array trống, nếu gói đầy đủ. Manifest liệt kê mọi file khác `manifest.json`, mỗi file có `bytes` và SHA-256 chính xác. Không chứa `.py`, `.exe`, `.bat`, scripts khác, cookie/proxy/API key/đường dẫn cá nhân.

**Preflight bắt buộc:** ZIP an toàn (không ZIP slip/symlink/entry trùng); tất cả ảnh thật giải mã được; every Character/Location/Scene has image; every Shot has references and camera/action/lighting/audio; các reference keys đều resolve; dialogue speaker keys đúng; script files không trống; QC & Skill report có nội dung; SHA đúng; không tự set approval/gate. Nếu lỗi, sửa ZIP trước khi bàn giao; nếu công cụ ảnh không sẵn có, báo INCOMPLETE.

## 6. R5 hoạt động sau khi import

- Tab 02: xác thực ZIP → stage proposal → xem `story_bible.md`/script/checklist trong thư mục package → bấm ÁP DỤNG DRAFT (không tự duyệt).
- Tab 03/04: Gallery thumbnail & preview, chọn Master, duyệt, duyệt ảnh phụ khi cần. Không chỉ có path.
- Tab 05: Scene/Shot storyboard preview, Camera/Action/Lighting/Audio, reference IDs có thứ tự; Gate A/B do người dùng.
- Tab 06: Muse2API LOCAL nhận approved Shot và ảnh reference theo thứ tự `images` + prompt + duration. Gateway multi-account/proxy từ R4.1 tiếp tục hoạt động; không nhập cookie/proxy vào gói ZIP; không tự gửi job.
- Tab 07: tải MP4, xem QC, chấm PASS/FAIL; sửa một Shot lỗi, không mất shot đã đạt.
- Tab 08/09: FFmpeg dựng Scene/Episode, phụ đề, kiểm tra Gate C và xuất phim.

## 7. Lỗi / Revision loop

- Không nhập ZIP sai request/revision; không overwrite master/scene đã duyệt.
- Nếu ảnh lỗi/thiếu: Workflow tạo package bổ sung theo request mới; R5 Preview hiện chặn import v2 thiếu ảnh.
- Nếu Muse video lỗi: giữ ID Shot, prompt, reference SHA; lập `REVISION_REQUEST.ZIP` vào workflow sau; hiện R5 chưa có automation rebuild v2 riêng, phải thực hiện bằng request mới với dữ liệu đã duyệt.
- Không tự retry POST Muse khi có thể gateway đã nhận job; cần kiểm tra task trước.

## 8. Ghi rõ giới hạn

- Tích hợp GitHub ở V4.0 nghĩa là **áp dụng và mô hình hóa kỹ thuật vào contract/Workflow/tool**, không có nghĩa các repo được tự động cài vào ChatGPT Project của người dùng.
- Kết quả tài liệu được kiểm tra trên GitHub, nhưng Muse thực tế và kỹ năng image_gen trong phiên ChatGPT Project còn cần người dùng nghiệm thu.
- R5 không phải công cụ đảm bảo chất lượng phim tự động; ChatGPT Workflow có thể sinh ảnh làm reference, Muse2API thực thi, nhưng vẫn cần nhiều vòng sửa và duyệt của đạo diễn.

---

**Nguyên tắc cuối:** Workflow **tạo đủ phần tiền kỳ**, trả **một ZIP thật**; tool **nhập/trình bày/duyệt/gửi Muse2API/thu MP4/dựng**. Không có chuyện trả đường dẫn ảnh giả hoặc chỉ viết prompt rồi nói đã hoàn thành gói Production.

## 9. Khả năng theo dõi tiến độ (R5)

Workflow ChatGPT Web chỉ xuất một ZIP cuối cùng; **không có đường kết nối live** để đẩy % đang suy nghĩ/tạo ảnh từ ChatGPT vào HungPV Studio. Khi người dùng chưa import ZIP, tool ghi đang chờ Workflow. Sau khi nhập, tool hiển thị % theo số tệp thực sự đã xác minh/trích xuất, và theo trạng thái xử lý Muse2API. Không mô phỏng tiến độ giả. Nếu cần báo cáo công đoạn tiền kỳ đã làm, điền `skills/skill_report.json` và Story Bible đầy đủ, nhưng không tự tuyên bố một skill chưa đọc được đã áp dụng.
