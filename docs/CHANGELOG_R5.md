# HUNGPV AI MOVIE STUDIO R5 — CHANGES

**Based on R4.1 full source, all existing functionality preserved unless noted.**

- Workflow V4.0 with official `PRODUCTION_PACKAGE.zip` contract v2.0; R4.1 v1 text RESULT.ZIP still supported.
- Tab 02: export production request v2 with approved image references; import and stage production ZIP with real images; view Story Bible, Screenplay, Continuity, Audio plan, QC, Skill Report.
- Tab 03/04: image gallery preview + thumbnail grid, select Master, separately approve reference images; Muse downloads also enter gallery.
- Tab 05: storyboard preview; Show Shot direction fields and exact ordered reference assets.
- Tab 06: resolve approved package refs and send them to Muse2API `/v1/videos` `images` in deterministic order; idempotency header for images/video.
- SQLite: migration adds `asset_library`, `shots.reference_asset_ids`, `shots.production_json` with automatic backup before first R5 run.
- Import security: ZIP slip, symlinks, excessive sizes/ratios, manifest hash mismatch, fake/corrupt image content, unregistered assets, broken character/environment/scene/shot references, invalid package version and stale revisions blocked.
- Workflow skill mapping report: Cinematography/screenplay, six-part prompt, animation keyframes, continuity, audio and quality gates; no misleading claim uninstalled user Project skills were loaded.
- Muse concurrent job limit UI/backend 1–20 (default 2), **not proof 20 real Muse jobs are supported**.
- Offline regression suite includes R1–R4.1 features and R5 production ZIP pipeline. Windows PySide6/Muse live UAT still required.

## Explicit limits

- Windows GUI NOT tested in ChatGPT artifact runtime (PySide6 unavailable). No EXE already compiled.
- Does not prove actual Muse2API generation or multi-account proxy operation.
- Does not generate reference images autonomously in the tool; ChatGPT Web workflow must supply real images or Muse image workflow can still generate them manually.
- `PRODUCTION_PACKAGE` currently requires each Character, Environment, Scene to have image; each Shot 1–10 refs. For large series over the ZIP size limits a future multi-part format is necessary.
- No automatic lip-sync/face QC. User reviews Gate A/B/C.
- ZIP assets are stored in workspace; media deletion does not occur when removing DB project.

## Bổ sung cuối đợt R5: Tiến độ từng công việc và toàn dự án

- Thanh tiến độ cố định hiển thị trên **mọi Tab**: dự án theo mốc duyệt/QC, tác vụ đang chạy theo bước thực tế.
- Bảng theo dõi trên Tab 01 và **hai cột Tiến độ/Bước** trong Muse2API Jobs Tab 06.
- Hỗ trợ theo dõi yêu cầu ChatGPT Web (chờ ZIP), kiểm tra & import ảnh ZIP, Muse2API submit/poll/download, đăng nhập, cài gateway, FFmpeg dựng Scene/Episode; giữ Account ID, Scene/Shot ID.
- SQLite `workflow_progress` bền vững sau restart, đánh dấu INTERRUPTED nếu local worker mất giữa chừng; không mất Muse remote Task ID.
- Không dùng % giả cho Muse/ChatGPT khi gateway/web không trả số thực. Hiển thị `—` thay vì đoán.
- Chống lộ key/password vào progress log ở các định dạng phổ biến.
- Xem `docs/PROGRESS_R5_SPEC_VI.md` để hiểu công thức và các trường hợp chưa xác định %.
- Bổ sung theo dõi tên nhiệm vụ ở các worker cũ (Gemini, kiểm tra gateway/Account Pool/proxy/session); đồng thời đưa Xuất REQUEST và Áp dụng DRAFT vào worker có SQLite riêng, tránh khóa giao diện khi ZIP nhiều ảnh.
