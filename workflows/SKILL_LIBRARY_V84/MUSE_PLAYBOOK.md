# D. MUSE PLAYBOOK — Compiler rules and request templates

> **Tóm tắt (VI):** Cách Tool biến `SHOT_DIRECTION` thành yêu cầu gửi Muse: tạo khung đầu, tạo video, phân tích (câu hỏi khách quan, trả JSON), viết brief nhạc. Mọi prompt dưới đây **chưa thử trên Muse** — chúng là mẫu khởi đầu để benchmark. Giới hạn Muse lấy từ `MUSE_CAPABILITIES.json`; chỉ giá trị `MEASURED_LOCAL` là ràng buộc cứng.

Operational text below is English (GPT and Muse are directed in English; locked dialogue stays in its original language).

---

## 1. Compiler principles

1. **Spec ≠ instruction.** The validated shot keeps millisecond tracks. The Muse prompt is *quantized*: beats at `compile_grain_ms` (default 1000), 500 ms only for events with `precision=critical`. Final grain is decided by the benchmark (ACCEPTANCE_GATES, Gate 4).
2. **Describe only observable change.** For each beat, list what visibly changes. Mention a hand/foot only if it changes or is critical for continuity.
3. **Must-stay-still list.** Every prompt names what must not move (S28 method). This is the cheapest defence against unscripted actions (HF14: bread bite).
4. **Verbatim blocks, every time:** STYLE LOCK, CHARACTER IDENTITY (from SCREENPLAY `identity_block_en`), SPACE LOCK (screen sides + axis), CONTINUITY LOCK (holder/condition of every prop).
5. **Dialogue:** the exact locked text in quotes, the speaker named, plus "Only <NAME> speaks."
6. **Negatives:** ≤ 6 items, concrete ("a second wallet"), never generic lists.
7. **No audio input** to video generation (`video_accepts_audio_input=false`).
8. **Coverage map is mandatory.** Every `critical_constraints[].rule_id` must map to ≥1 prompt block and ≥1 `qc_focus` check. Unmapped rule → compile FAILS (rule `MUSE.COVERAGE_001`).
9. **Tail/head:** first 0.6 s = hold the start pose; last 1 s = "everyone holds still, no new movement".
10. **Simplify, don't cram.** If a beat list needs more than ~8 lines for 10 s, or >2 critical events within 3 s, return `SHOT_SPLIT` to GPT instead of compiling.

## 2. References

- Order: character refs → environment ref → prop refs (if any) → **start frame last** (the most specific image). Text after all images (S02 note: images before text).
- File names ASCII only: `REF_TI_SHEET_v2.png`, `KF_SH003B_START_v1.png`. Tool keeps an original-name map.
- Use the *same* reference files across all shots of a scene (hash-checked) unless the bible changed (new revision).
- Start frame is mandatory for every production shot (keyframe gate passed). End frame only if `video_end_frame_image` becomes `MEASURED_LOCAL=true`.

## 3. Template K — start keyframe (image)

```text
[REFERENCES] 1) {char_ref_files} 2) {env_ref_file} 3) {prop_ref_files}
[FORMAT] {aspect}, single still frame, {style_lock_text}. Not photorealistic.
[CHARACTERS — identical to references]
{identity_blocks}
[COMPOSITION] {shot_size}, {angle}, {lens_feel}. {screen_layout_sentence}
[POSE AT 0 s]
{per_character_start_pose}   # location, facing, posture, which hand holds what, gaze, expression
[PROPS] {prop_count_sentence}  # "Exactly one brown leather wallet, in Ti's RIGHT hand. One whole baguette on the right end of the counter."
[AVOID] {negatives}
```

## 4. Template V — video

```text
[REFERENCES — in order] {numbered list; last = start frame}
[FORMAT] {aspect}, about {duration_s} seconds, {style_lock_text}. Starts exactly from the attached start frame.
[CHARACTERS — keep identical to references]
{identity_blocks}
[SPACE LOCK] {screen sides, facing, axis sentence}. {prop count + holder sentence}
[ACTION — timed]
{beats}            # "0-0.6s: hold the start pose." ... "9-10s: everyone holds still. No new movement."
[DIALOGUE] {speaker} says in {language}: "{text_locked}". Only {speaker} speaks.   # omit block if none
[MUST STAY STILL] {list}
[AUDIO] {ambience}; {sfx}; no background music.
[AVOID] {≤6 concrete negatives}
```

### 4.1. Compiled example — SH003B (insert handoff) — NOT TESTED ON MUSE

```text
[REFERENCES — in order]
1. REF_TI_SHEET_v2.png (Ti: hands, sleeve colour)
2. REF_BATU_SHEET_v2.png (Ba Tu: hands, sleeve colour)
3. REF_BREAD_STALL_MASTER_v3.png (counter surface)
4. KF_SH003B_START_v1.png (exact first frame)

[FORMAT] 16:9, about 10 seconds, stylized 3D animation matching the references. Not photorealistic. Starts exactly from the attached start frame.

[SPACE LOCK] Close-up from above the counter. Ti's small hand (yellow sleeve) enters from the LEFT of the frame. Ba Tu's hand (brown sleeve) rests on the RIGHT side of the counter. Exactly one brown leather wallet, held in Ti's hand. One whole baguette lies at the right edge of the frame.

[ACTION — timed]
0-0.6s: hold the start pose.
0.6-2s: Ti's hand slides the wallet toward the centre of the counter.
1.5-2.5s: Ba Tu's hand moves from the right and grips the wallet. For a moment both hands hold the same wallet.
3s: Ti lets go; his hand withdraws to the left and leaves the frame by 4s.
3-5.5s: Ba Tu's hand pulls the wallet toward her and lifts it out of the frame to the right.
5.5-10s: the counter stays still; the baguette stays exactly where it is.

[MUST STAY STILL] The baguette. The counter items. The camera.
[AUDIO] Quiet morning market ambience; a soft leather rub at the handoff; no background music; no speech.
[AVOID] a second wallet; anyone touching the bread; the wallet floating or jumping between hands; Ti's hand coming from the right; text on screen.
```

Coverage map for this example:

| rule_id | Prompt block | QC focus |
|---|---|---|
| PROP.COUNT.CONSERVE_001 | SPACE LOCK, AVOID | `wallet_count_1` @ [1500,4500] step 100 ms |
| HANDOFF.OVERLAP_001 | ACTION 1.5-2.5s, 3s | `handoff_overlap_visible` |
| PROP.FORBIDDEN_CONTACT_001 | SPACE LOCK, MUST STAY STILL, AVOID | `bread_untouched` @ [0,10000] step 1000 ms |
| CAM.AXIS_001 | SPACE LOCK (left/right entry) | `ti_right_hand_from_left`, `ba_tu_left_hand_from_right` |

## 5. Template A — analysis request (one MP4 or one image per request)

Rules: neutral questions only, no script, no "does it match?". Ask for an attached UTF-8 JSON file first; if Muse answers in text, Tool's collector extracts the JSON (FIX02 file-first + text fallback). Never ask Muse to compute hashes.

```text
You are a careful video observer. Watch the attached video {media_name} from start to end.
Answer ONLY with a JSON file named {request_id}.json (UTF-8). If you cannot attach a file, reply with the JSON only, in one code block.
Use exactly this structure:
{"schema":"HF16_MUSE_ANALYSIS_V1","request_id":"{request_id}","media_name":"{media_name}","media_duration_ms_observed":<int or null>,
 "answers":[{"qid":"...","answer":...,"timestamps_ms":[...],"confidence":"low|medium|high","visibility":"visible|occluded|offscreen|unclear","note":"..."}],
 "transcript_observed":[{"s":<ms>,"e":<ms>,"speaker_guess":"...","text":"...","confidence":"..."}],
 "style_observed":"...", "anomalies":[{"at_ms":<ms>,"description":"...","confidence":"..."}]}
Rules: describe only what you see/hear. If something is hidden or unclear, say so with visibility; do not guess. Times in milliseconds from the start of this video.
Questions:
{questions}
```

### 5.1. Question bank (Tool picks by `qc_focus.check`)

| check | qid | Question text |
|---|---|---|
| `wallet_count_N` | `Q_COUNT_<PROP>` | "How many {prop_noun} are visible at {t1}, {t2}, {t3} ms? Give one number per time." |
| `handoff_overlap_visible` | `Q_HANDOFF` | "Is there a moment when two different hands hold the same {prop_noun} at the same time? Give start and end ms." |
| `bread_untouched` | `Q_TOUCH_<PROP>` | "Does any hand or mouth touch the {prop_noun} at any time? If yes, when?" |
| `speaker_is_X` | `Q_SPEAKER` | "Who is speaking between {s} and {e} ms: the {descriptor_A} or the {descriptor_B}? Is anyone else's mouth moving?" |
| `screen_sides_kept` | `Q_SIDES` | "Which side of the frame is the {descriptor_A} on at the start and at the end? Same for {descriptor_B}." |
| `style_3d_anim` | `Q_STYLE` | "Describe the visual style in one phrase (e.g. stylized 3D animation, photorealistic, 2D)." |
| `which_hand` | `Q_HAND` | "Which hand of the {descriptor} holds the {prop_noun} at {t} ms: their own left or their own right?" |
| tail check | `Q_TAIL` | "In the last second, does anything new start moving? Is the final frame sharp?" |

Descriptors are visual ("the boy in the yellow T-shirt"), never names the analyzer could pattern-match from a script.

## 6. Template KQ — keyframe check (image)

Same JSON contract, questions: object counts, which hand holds which prop, who is on which side, style, extra limbs/fingers, any object not in the list `{allowed_objects}`. Keyframe must pass before any video generation (rule `KF.GATE_001`).

## 7. Template M — music brief (after picture lock only)

```text
Attached: {picture_lock_name} ({duration_s} s, picture locked).
Compose original instrumental music for this film. Mood arc: {mood_arc_en}.
Cues (start-end in seconds): {cue_list}.
Keep the music under the dialogue at: {dialogue_windows}. No vocals. No sound effects.
Deliver: one WAV (48 kHz) or MP3 file per cue plus a cue sheet (JSON file: cue_id, start_s, end_s, description).
```

Tool then checks bytes, duration ±100 ms, sample rate, cue sheet parse; GPT reviews spotting; Tool mixes with ducking and measures loudness/peak.

## 8. Continuation between shots

1. Pick an **anchor frame** from the accepted take: inside the usable window, sharp, not mid-transition (S28 tail check; S04 compares decoded frames by PSNR). Store `as_shot.anchor_frame`.
2. If continuity is a *cut* (default): next shot's start keyframe is generated from bible refs + AS_SHOT state, not from the anchor frame.
3. If continuity must be a *continuous take*: use anchor frame as start frame (or `resume_from_snapshot_id` if Muse2API supports it); accept only if seam PSNR/visual check passes.

## 9. Compiler algorithm (reference)

```text
compile(shot_materialized, capabilities, rule_bundle):
  assert validator(shot).verdict != BLOCKED
  refs   = order_refs(bible, shot)                  # §2
  beats  = quantize(events + track changes, grain)  # §1.1
  if len(beats) > 8 or critical_density(shot) > 2/3s: return SHOT_SPLIT
  blocks = STYLE, IDENTITY, SPACE, ACTION(beats), DIALOGUE, STILL, AUDIO, AVOID
  cover  = map(rule_id -> blocks, qc_focus)
  if any(rule unmapped): return COMPILE_FAIL(MUSE.COVERAGE_001)
  if capabilities.prompt_max_chars measured and len(text) > limit: tighten -> else SHOT_SPLIT
  return {prompt_text, refs, coverage_map, compile_grain_ms, prompt_sha256}
```

## 10. Never send to Muse

Raw database dumps, the full timeline JSON, rule-card text, other shots' prompts, cookies/keys, or more than one MP4 per analysis request.
