# SKILL MAPPING — HUNGPV MOVIE MUSE ONLY V4.0

Tài liệu này ghi **kỹ thuật áp dụng**, không phải bằng chứng đã cài các skill vào ChatGPT Project. Mỗi lần chạy, Workflow phải khai báo phần nào thực sự có thể đọc/áp dụng trong `skills/skill_report.json`.

| Nguồn GitHub | Vai trò trong Workflow | Sản phẩm bắt buộc | Lưu ý |
|---|---|---|---|
| https://github.com/LuoJiangYong/muse-video-skill | 6-role film crew, screenplay, storyboard, review gates | `story_bible`, scenes, storyboards, shot list | Có phần tham chiếu ngoài Muse: **chỉ mượn phương pháp, không dùng engine khác** |
| https://github.com/masonmosen/muse-video-prompt-skill | 6-part prompts, camera, timing, visual continuity | `shots[].prompt` + camera/action/lighting/audio | Không hứa giữ khuôn mặt 100% |
| https://github.com/sonlovinbot-team/Muse-animated-short-film | Character sheets, keyframes, animation pipeline, VO/assembly | `assets/`, storyboard, audio plan | Keyframe phải là file ảnh thật |
| https://github.com/dichenxiang/muse-video-prompt | First/last frame, acting beats, camera blocking | `shots[].action`, `camera`, ordered refs | Kiểm tra nguồn trước khi khẳng định load |
| https://github.com/corporealinc/muse-video-master-skill | Hook, clip segmentation, stitching, QC | pacing, `qc/checklist.json` | Mẫu duration chưa chứng minh Muse giới hạn cố định |
| https://github.com/dunkeyyfong/ai-film-director | Bible, reference QA, shot cards | character/location continuity | Không gọi video model khác |
| https://github.com/svenkatreddy/universal-video-skills | Dialogue/audio, QA, scene continuity | `audio_plan`, `continuity`, QC | Lấy kỹ thuật vendor-neutral; Muse-only |
| https://github.com/apimodels/muse-video-prompts | Prompt style examples | Prompt variations, negative constraints | Không copy hàng loạt prompt chưa xác minh |
| https://github.com/czg86389-hub/muse2api | Muse Video/Image REST API, multiple ordered refs, polling | `reference_asset_keys` + video prompt | Đây là **Tool API** không phải skill biên kịch |

## Trình tự bắt buộc

1. Idea → Logline/Film Bible (director + writer)
2. Style/Character/Environment Bible + hình thật (art director)
3. Episode/Scene beats + screenplay + speaker/dialogue + pacing (writer/sound)
4. Shot board + first/last keyframe (DP/staging)
5. Muse prompt compiler + ordered references (prompt skill)
6. QC của gói + file provenance + hash (QA)
7. Chỉ khi 1–6 đạt, tạo `PRODUCTION_PACKAGE.zip` cho tool duyệt.

## Báo cáo nguồn

JSON `skills/skill_report.json`: `{"skills":[{"name":"...","source_url":"...","availability":"linked_only","applied_to":["shots"],"evidence":"README publicly checked; not loaded as installed skill"}],"conflicts_resolved":[],"limits":[]}`. Không bao giờ đánh dấu đã chạy hình/video Muse khi chỉ mới viết prompt.
