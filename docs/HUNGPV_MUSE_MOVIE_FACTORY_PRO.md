# HUNGPV MUSE MOVIE FACTORY PRO
Branch baseline: main f23ac8c0b1edef9db8dd7fa2a18c974001d1bfc0.

## Production contract
Muse AI is the sole video-generation engine. User-defined source profile: 720p (1280x720 or 720x1280). Shot planning limit: <=10 seconds. Approval does not regenerate or upscale. Final optional upscale is a separate derivative, not native higher-resolution footage. Prompt delivery and duration options must be validated against the live Muse capability contract. Center-only generation; no direct provider credentials or endpoint assumptions.

## Reuse existing postproduction
- app/media.py: probe, hashes, rendering, concatenation, subtitle export.
- app/postproduction.py: frames, dialogue alignment, edit and music mix.
- app/dialogue_r7.py: dialogue locks, coverage and local ASR evidence.
- app/hf16_cinema_qc.py: technical evidence; manual visual/continuity approval.
- app/timeline_ui.py: trim, reorder and draft audio tracks.
- app/hf12_director.py, app/hf15_render.py, app/hf15_auto.py: edit planning, render and assisted draft workflow.
- app/hf16_fix01l_post.py and app/hf16_fix01l_final.py: evidence reuse and segmented final review.
- app/cp07_postproduction_bridge.py: isolated music and text routing pilot; not a release approval.

## Current branch scope
app/muse_movie_factory.py validates imported Flow script or bundle template, verifies native 720p and source hashes, delegates shot inspection to existing QC and renders explicitly approved sources with the shared media engine. This is a foundation, not a wired desktop workflow. tests/test_muse_movie_factory.py contains offline contract cases; no CI or live acceptance asserted.
Next: wire import/asset mapping to existing store, connect authorized Center SDK + file transfer, bind QC approvals and timeline, integrate optional desktop upscale and verify on Windows with real Muse files. Keep main unchanged. Avoid duplicating the existing postproduction engine.
