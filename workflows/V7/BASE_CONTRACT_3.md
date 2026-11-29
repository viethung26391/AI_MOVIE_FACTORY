# PRODUCTION CONTRACT — SCHEMA 3.0
## Envelope
INPUT: manifest contract HUNGPV_MOVIE_ZIP, schema_version "3.0", package_type REQUEST, task_type PRODUCTION_PACKAGE; task.json + context/project.json, characters.json, environments.json, scenes.json, shots.json; optional context/references và locked asset inventory. OUTPUT: cùng contract/schema/task, package_type PRODUCTION_PACKAGE. Giữ project_id, request_id, base_revision đúng request ở manifest và result. Không tự duyệt.

## File bắt buộc
manifest.json; result.json; script/story_bible.md; script/screenplay.md; script/continuity.md; script/audio_plan.md; production/image_jobs.json; production/storyboard_plan.json; qc/checklist.json; skills/skill_report.json. Optional script/episodes.json, subtitle/draft_vi.srt, subtitle/draft_en.srt. result.json là nguồn canonical cho entity/shot; image_jobs.json canonical cho job; storyboard_plan.json canonical cho panel. Không nhân bản dữ liệu mâu thuẫn.

## manifest.json
Fields: contract, schema_version, package_type, task_type, project_id, request_id, base_revision (integer), created_at (ISO UTC), files array [{path,bytes,sha256}]. Manifest không tự kê chính nó. Kê mọi file khác, hash lowercase 64 hex trên bytes thực. Cấm path tuyệt đối, .., symlink, trùng tên kể cả case-insensitive; chỉ A-Z a-z 0-9 _ . / -; cấm mã thực thi, HTML/JS, secrets. Giới hạn ZIP 512 MiB, 1 GiB unpacked, 2300 entries; docs 3 MiB/file, ảnh 12 MiB; không folder entries; tỷ lệ giải nén tối đa 200; path tối đa 260 ký tự. UTF-8 JSON, không NaN/duplicate keys.

## result.json
Required: schema_version "3.0", project_id, request_id, base_revision, task_type, production_readiness (READY_FOR_IMPORT hoặc INCOMPLETE), missing_requirements array, characters, environments, scenes, shots, assets, asset_slots, subtitle_mode, assumptions. Chỉ READY_FOR_IMPORT với missing_requirements=[] được importer nhận. INCOMPLETE là báo cáo thiếu dữ liệu, không phải ZIP sẵn sàng nhập. assets bắt buộc []. Không dùng READY_FOR_REVIEW của v2. Không ghi APPROVED hoặc gate revision/cờ duyệt. Mọi nội dung mới DRAFT.
- characters[]: key,name,description,master_asset_key,voice_profile (object; non-speaking allowed).
- environments[]: key,name,description,master_asset_key.
- scenes[]: key,episode_id,title,script,estimated_seconds,character_keys,environment_key,dialogues,storyboard_asset_key. dialogues[]: dialogue_id,speaker_key,text,language,subtitle_vi,subtitle_en; người nói thuộc scene; không thoại dùng [].
- shots[]: key,scene_key,prompt,estimated_seconds,character_keys,environment_key,reference_asset_keys (ordered 1–10),camera (shot_size,movement,lens_intent,focus),action (timed ranges cover duration),lighting,audio (dialogue_ids,ambience,sfx,music,postproduction),negative_prompt,first_keyframe_asset_key,last_keyframe_asset_key (nullable),continuity_in,continuity_out. Dialogue IDs thuộc scene và speaker thuộc shot có thoại, kể cả offscreen phải khai báo rõ. Quy tắc ánh xạ thoại xem CONTRACT_V7.
- asset_slots[]: asset_key,owner_type (character/environment/storyboard/keyframe),owner_key (character/environment/scene/shot tương ứng),role,source (MUSE_JOB hoặc EXISTING_LOCKED). MUSE_JOB chỉ là logical slot, không chứa path/hash. EXISTING_LOCKED chỉ dành cho Master character/environment có existing_id; thêm existing_asset_id, existing_sha256 theo SHARED_ASSET_REUSE. Không tự xác nhận approval. Tool xác minh DB. Mỗi slot MUSE_JOB có đúng một producer job; tối đa 1800 slots, EXISTING_LOCKED không có producer.
- assets: []; không kèm ảnh mới hoặc ảnh cũ trong RESULT.

## production/image_jobs.json
Object {jobs:[...]}. Job fields: job_key,output_asset_key,owner_type,owner_key,role,prompt,negative_prompt,aspect_ratio,candidate_count (integer đúng 1),reference_asset_keys (ordered array <=10),depends_on_asset_keys,required_locked_asset_keys,review_required (true cho mọi job kể cả ảnh phụ),generation_engine "MUSE",initial_state "WAITING_IMAGE". Master job có thể không ref; ảnh phụ phải tham chiếu Master; storyboard/keyframe phải dùng Master của mọi subject/location liên quan. depends_on_asset_keys phải chứa mọi reference và required_locked_asset_keys; không chu trình, không self ref. Job sinh candidates vào một slot logic; tool chọn candidate thật, không tự chọn Master. Không có path/hash giả. Tool resolve slot → actual asset ID/version/hash. Aspect chỉ 16:9 / 9:16 / 1:1. Prompt ảnh 1–5000 ký tự; negative_prompt tối đa 1000. Mọi dependency phải được duyệt trước submit. Không tự gửi lại job UNKNOWN.

## storyboard_plan.json
Object {scenes:[{scene_key,storyboard_asset_key,panels:[{shot_key,composition,blocking,screen_direction,action,entry_state,exit_state,first_keyframe_asset_key,last_keyframe_asset_key}]}]}. Scenes theo thứ tự result.scenes; mỗi scene đủ panel theo thứ tự shots. Không dùng contact sheet làm first frame.

## Validation
Key regex [A-Za-z][A-Za-z0-9_-]{0,119}, key entity duy nhất toàn bộ characters/environments/scenes/shots; asset_key unique toàn gói, dialogue_id unique. Scene/shot/owner/refs tồn tại; shot character subset scene, location khớp scene; Video refs 1–10, first_keyframe đứng đầu rồi Master của đúng subject/location; không dùng storyboard, last frame, video/snapshot/audio ref. Last frame chỉ kế hoạch/ảnh review, semantics end-frame chưa xác minh. Shot duration 5/6/8/10 giây; tổng Shot đúng Scene, tổng tập khớp kế hoạch. episode_id khớp ^S[0-9]{2}E[0-9]{2}$. Prompt video 1–5000 ký tự; camera/action/lighting/audio/continuity_in/continuity_out không rỗng. Mỗi owner có master, mỗi scene có storyboard, mỗi shot có first keyframe và prompt. Kiểm DAG topo, required locks, all references resolved logically, file hash, giới hạn ZIP, tài liệu không rỗng, no approval. Tài liệu bắt buộc >=8 byte. Không ghi start_ms/end_ms như timecode đã xác minh. READY_FOR_IMPORT không đòi ảnh mới, không có nghĩa đã render. Nếu thiếu prompt/slot/dependency, INCOMPLETE, không nhập như production.

## Skill/QC
Skill Report xem CONTRACT_V7. QC: package checks và per-shot criteria với trạng thái NOT_RUN cho video chưa sinh. Không giả xác minh gateway. Tool quản lý trạng thái runtime riêng, không tin cờ duyệt từ ZIP.

## Phạm vi entity và revision
Chỉ dùng existing_id cho character/environment đúng DB; giữ nguyên name, description, voice_profile theo context. Không dùng existing_id cho Scene/Shot; CREATE_PROJECT tạo phần đầu, CONTINUE_EPISODE chỉ thêm Scene/Shot phần kế tiếp chưa có. Tối đa một tập/cụm Scene mỗi request, bảo toàn bible_history và tài nguyên cũ. Nếu đã đủ tập, báo không cần tạo thêm. Không sửa revision hoặc tạo ID REQUEST mới. Mọi nội dung mới DRAFT, không đưa cờ phê duyệt. Storyboard và first/last keyframe phải có ref và required_locked đầy đủ Master tương ứng. Quy tắc tái sử dụng chi tiết xem SHARED_ASSET_REUSE.


## HF05 negotiated extension (không đổi schema)
Chỉ với task.professional_master_policy=GPT_SHEETS_V2, thêm professional_master_prompts vào từng character/environment theo AUTO_CINEMA_HF05.md. Không tạo file, slot, job mới trong ZIP. Ngoại lệ local review-only: Studio được tạo bảng nháp từ ảnh gốc nháp cùng owner/version, chỉ dùng trong sản xuất sau duyệt thật. Các slot do GPT khai báo vẫn giữ toàn bộ quy tắc dependency locked.
