# AI MOVIE FACTORY — TIẾN ĐỘ PHÁT TRIỂN

> **Đang làm đợt 1/6 — Chưa bàn giao bản hoàn chỉnh.**
>
> Cập nhật ngày 30/11/2026. Mã nghiệp vụ mới nhất: [ddd39fb](https://github.com/viethung26391/AI_MOVIE_FACTORY/commit/ddd39fb6ae71cd50ff9f056e41cca64f32e7ed87).
> Mốc Windows mới nhất: **7c0aff6 — 55/55 test đạt (10,71 giây), UPDATE PASS.** Bản đồ mới hơn chỉ thay đổi tài liệu.

**[XEM MIND MAP TOÀN BỘ DỰ ÁN — 9 NHÁNH](MIND_MAP_COMPLETE_PRO.md)**

## 1. Mở lên xem ngay

**Tiến độ bàn giao: 0/6**

| Đã làm được | Đang vướng | Bạn cần làm |
|---|---|---|
| Kết nối AI; nghiên cứu ý tưởng bằng Muse; tải thử JSON và Markdown thành công. | Tool chưa tự nhận kịch bản Muse gửi bổ sung. Chưa có phim hoàn chỉnh được nghiệm thu A–Z. | Đã cập nhật và gửi log PASS. Chưa cần cập nhật lại chỉ để xem bản đồ. |

**Trạng thái:** Chưa làm — chưa có triển khai được xác minh; Đang làm — có nền tảng hoặc chưa nghiệm thu đủ; Đã xong — đã nghiệm thu đúng phạm vi.

## 2. Đường đi từ ý tưởng đến phim

```mermaid
flowchart TD
 A["Đã xong 1. Nhập ý tưởng, AI nghiên cứu"] --> B["Đang làm 2. Muse viết kịch bản"]
 B --> C["Đang làm 3. Tool nhận kịch bản"]
 C --> D["Đang làm 4. Tạo nhân vật, bối cảnh, đạo cụ"]
 D --> E["Đang làm 5. Chỉ đạo Scene và Shot"]
 E --> F["Đang làm 6. Phân công nhiều Muse tạo video"]
 F --> G["Đang làm 7. Kiểm tra, chọn cảnh đẹp, quay lại"]
 G --> H["Đang làm 8. Cắt dựng, thoại, nhạc, phụ đề"]
 H --> I["Chưa làm 9. Nghiệm thu phim MP4 hoàn chỉnh"]
 T["Đang làm Telegram điều khiển từ xa"] -.-> A
 I -.-> T
 classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d;
 classDef partial fill:#fef3c7,stroke:#b45309,color:#78350f;
 classDef blocked fill:#fef3c7,stroke:#b45309,color:#78350f;
 classDef todo fill:#f3f4f6,stroke:#9ca3af,color:#374151;
 class A ok;
 class B,D,E,F,G,H,T partial;
 class C blocked;
 class I todo;
```

**Vị trí hiện tại:** Đang ở bước 3 trong lần chạy phim thử nghiệm Người thợ làm đồng hồ. Muse đã có bản thảo; Tool chưa tự tiếp nhận và chuyển sang sản xuất. Các bước phía sau đã có một số thành phần từ bản cũ, không có nghĩa đã chạy nối tiếp thành công.

## 3. Xem từng nhánh phát triển

| Nhánh | Đã có | Việc còn lại |
|---|---|---|
| Đang làm **1. Điều phối AI** | GPT/Muse đã kết nối; chuyển Muse khi proxy lỗi trước gửi đã chạy thật; có router và quản lý tài nguyên. | Hoàn thiện 9 chế độ AI, Skill, quota, khôi phục, Live Monitor; kiểm thử Claude/Gemini khi có API. |
| Đang làm **2. Biên kịch** | Muse đã nghiên cứu và viết bản thảo; có bộ nhận file JSON/MD thử nghiệm. | Tự nhận tài liệu hợp lệ, kiểm tra và chuyển vào duyệt kịch bản. |
| Đang làm **3. Sản xuất** | Có nền tảng Master, Scene/Shot, điều phối Muse. | Tự tạo tài nguyên, quay phim với số Muse đang hoạt động, kiểm tra kết quả thực tế. |
| Đang làm **4. Chất lượng và hậu kỳ** | CP06 Smart Cut đã kiểm thử kỹ thuật; có thành phần QC, thoại, nhạc và phụ đề. | Kiểm định trên phim thật, retake, chọn take, cắt dựng và xuất MP4, upscale. |
| Đang làm **5. Phim dài tập** | Có nền tảng Series Memory và continuity. | Nghiệm thu 80 tập, nhớ nội dung xuyên tập, lịch sản xuất và khôi phục. |
| Đang làm **6. Telegram** | Đã code kết nối Local Bot API, nhận file, đọc dự án, gửi kịch bản. | Kiểm thử Bot thật, import nghiệp vụ, ra lệnh làm phim, giọng nói, gửi phim, Mini App backend. |
| Chưa làm **7. Tích hợp giao diện mới** | Studio cũ có giao diện; giao diện mới giao chat riêng. | Tích hợp giao diện 10 Tab và Mini App với Engine chung. |
| Chưa làm **8. Phát hành** | Có GitHub và nền tảng cập nhật. | Nghiệm thu phim A–Z, đối chiếu yêu cầu, bộ cài cuối cùng và rollback. |

<details>
<summary><b>Chi tiết nhánh Telegram — bấm để mở</b></summary>

| Chức năng | Tiến độ |
|---|---|
| Kết nối Bot API cục bộ | Đang làm Test kỹ thuật đạt, chưa kết nối Bot thật |
| Danh sách dự án / tiến độ / xem kịch bản | Đang làm Test kỹ thuật đạt |
| Nhận file, lưu nguyên byte, SHA-256 | Đang làm Test kỹ thuật đạt; kho chờ import |
| Gửi file kịch bản Markdown | Đang làm Test kỹ thuật đạt |
| Nhận ý tưởng bằng ngôn ngữ tự nhiên, voice | Chưa làm Chưa hoàn thành |
| Tự phân loại và import đúng dự án | Chưa làm Chưa hoàn thành |
| Ra lệnh tạo phim, tạm dừng, tiếp tục | Chưa làm Chưa hoàn thành |
| Điều khiển Series, QC, Editor từ xa | Chưa làm Chưa hoàn thành |
| Gửi phim gốc, phụ đề, báo cáo | Chưa làm Chưa hoàn thành |
| Mini App | Chưa làm Backend chưa hoàn thành; UI chat riêng |

</details>

## 4. Sáu đợt bàn giao

| Đợt | Kết quả cần nhận | Trạng thái |
|---|---|---|
| **1/6 — CP07** | Engine, kịch bản, nền Telegram | **Đang làm** |
| 2/6 — CP08 | Nhập nội dung, Master, đạo diễn, quay phim song song | Chưa làm |
| 3/6 — CP09 | QC, hậu kỳ, Series, upscale, gửi phim | Chưa làm |
| 4/6 — CP10 | Tích hợp A–Z, giao diện, Telegram điều khiển toàn diện | Chưa làm |
| 5/6 — RC | Nghiệm thu phim thật, sửa lỗi tập trung | Chưa làm |
| 6/6 — FINAL | Bộ cài chính thức | Chưa làm |

Sáu đợt là mục tiêu bàn giao, không phải cam kết đúng sáu lượt chat. Không đánh dấu xong khi chỉ mới viết mã.

## 5. Cập nhật gần nhất

| Lần cập nhật | Đã làm gì |
|---|---|
| Windows 7c0aff6 — 55/55 PASS | Kiểm thử tổng hợp Telegram, bản thảo bổ sung, creative workflow, native output/recovery, candidate và monitor. |
| Bản đồ mới | Đổi cách trình bày để dễ theo dõi; không sửa Tool. |
| [ddd39fb](https://github.com/viethung26391/AI_MOVIE_FACTORY/commit/ddd39fb6ae71cd50ff9f056e41cca64f32e7ed87) | Gửi file kịch bản Markdown qua Telegram. |
| [ee8accb](https://github.com/viethung26391/AI_MOVIE_FACTORY/commit/ee8accb71404e75f89b9930bc6b9fba9213b5b12) | Nhận file Telegram, lưu nguyên byte và kiểm tra SHA-256. |
| [b78f07e](https://github.com/viethung26391/AI_MOVIE_FACTORY/commit/b78f07e0a151396fb13e211be5d7a3a819485c91) | Telegram lấy danh sách dự án, tiến độ, nội dung kịch bản. |
| [f6ca399](https://github.com/viethung26391/AI_MOVIE_FACTORY/commit/f6ca39993eecf656d7c85e560fe08f3c9a8b50cf) | Nền tảng Telegram và hồ sơ bản thảo bổ sung chờ duyệt. |

**Kết quả:** Windows đã cập nhật đến 7c0aff6 và đạt 55/55 test trong 10,71 giây. Đã gọi lệnh mở Studio, chưa có xác nhận GUI. Telegram thật và phim A–Z vẫn chưa nghiệm thu.

**Việc tiếp theo:** Hoàn thiện khâu tiếp nhận kịch bản, kiểm thử tổng hợp đợt 1, triển khai các chức năng Telegram và sản xuất theo phạm vi đã chốt. Không thay đổi MAIN/PRODUCTION.

---

[Xem danh mục kỹ thuật đầy đủ, mã hạng mục, tiêu chí nghiệm thu và lịch sử](ROADMAP_COMPLETE_PRO_TECHNICAL.md)

Sau mỗi lần cập nhật, duy trì đồng bộ bản đồ đơn giản này và bản kỹ thuật. Chỉ đổi trạng thái khi có bằng chứng. Không xóa lịch sử.


## Cập nhật nhánh 01 — sửa nhận kịch bản (30/11/2026)
- Đang làm: kiểm tra toàn bộ composer trước một lần click native text; chờ tài liệu sau lời dẫn bình thường trong timeout cũ 1.200 giây, không kéo dài sau từ chối/approval. Không tự gửi lại REFUSED/UNKNOWN; không xác định đây là nguyên nhân Muse từ chối.
- Đã chạy lại 35/35 test mô phỏng trên Linux Python 3.13, gồm 6 trường hợp JS bằng Node; hash bản sửa engine và native HF02 được ghim. Chưa nghiệm thu Windows/Gateway thật. Trình update kiểm tra SHA-256, sao lưu, chạy test rồi mới dừng an toàn Gateway, không động dữ liệu phim.
- Tiếp theo: chạy một lần update Gateway + test, sau đó nghiệm thu một dự án mới theo chế độ đã chọn. Nhánh 01 vẫn Đang làm; bộ đếm 0/6.


## Nghiệm thu cập nhật Gateway — 30/11/2026
- Windows checkout 564292e98f41dc246c9bfad18743c468c211aeeb: PASS.
- 42 passed in 1.88s; GATEWAY READY PID 11116; CP07 RECEIVE GATEWAY SHA256 + READY PASS; CP07 SCREENPLAY RECEIVE UPDATE PASS - NO AI JOB SUBMITTED.
- app.main được gọi và đã trở về PowerShell; chưa có xác nhận GUI hoạt động hoặc lý do thoát.
- Nhánh 01: Đang làm. Cần nghiệm thu một luồng kịch bản hợp lệ thực tế, không gửi lại Job REFUSED/UNKNOWN. Bộ đếm 0/6.


## Nhánh 01 — mở rộng ZIP HF16 và cổng duyệt (30/11/2026)
- Log Bữa cơm của mẹ MOV_CB0B6FA7F2: manifest 14/14 khớp; REVIEW_REQUIRED / MUSE_REFUSED; thiếu native prompt/receipt. Chưa biết nguyên nhân từ chối.
- Đã code: bổ sung CP07 candidate, request, research, router, Native Prompt, trạng thái và artifact đã xác minh vào ZIP HF16; GET chỉ đọc phản hồi refusal còn lưu trên gateway, kiểm hash/identity, không submit; lưu refusal receipt tương lai. Sửa bộ đếm giới hạn ZIP. Kiểm định lại gói DRAFT_READY trước khi chuyển cổng duyệt/import hiện có.
- Chưa chạy test bản này trên Windows. Cần xuất lại ZIP dự án hiện tại sau khi cập nhật Studio; không restart gateway, không chạy lại Job. Nhánh 01 Đang làm, 0/6.


## Bằng chứng ZIP HF16 CP07 thực tế — 30/11/2026
- ZIP HF16_DETAIL_20261130_180100_808131.zip thuộc Người thợ làm đồng hồ (MOV_6AAF233DD8), không phải Bữa cơm của mẹ. 35/35 thành viên trong manifest đúng kích thước và SHA-256; omissions rỗng.
- Đã xong trong phạm vi nghiệm thu chức năng con: xuất bằng chứng Native CP07 (Prompt, Router, receipt, artifact research, phản hồi refusal GET chỉ đọc). Đối chiếu lại độc lập prompt hash, claim digest, Job ID, marker, refusal fingerprint, response hash và checkpoint đều khớp; research artifact/result khớp. 1 GET, 0 job mới theo evidence index. Chưa có log pytest Windows của efd33f3 trong cuộc trao đổi này.
- Biên kịch vẫn Đang làm: yêu cầu cũ CINEMA MAX/MUSE ONLY có 35.938 byte prompt, 10 rule, 15 tài liệu context; task_contract còn chỉ định GPT là final creative authority trái lựa chọn Muse; trộn hợp đồng Markdown với dữ liệu hợp đồng production package, có lặp rule bundle. Đây là lỗi nhất quán/phân tầng context, chưa chứng minh là lý do refusal. Không có lý do cụ thể trong phản hồi generic. Không tái gửi hay thay đổi Job REFUSED.
- Lưu ý chẩn đoán: status.json trong ZIP là snapshot trước khi bổ sung response_evidence; evidence_index.json là kết quả cuối của export. Không coi NOT_AVAILABLE trong snapshot là mất response khi file response.txt và hash đã xác minh.
- Cần so sánh bằng chứng của Bữa cơm của mẹ sau bản Gateway 564292e; không tạo Job mới. Không đổi trạng thái toàn nhánh 01 hay bộ đếm 0/6.


## 30/11/2026 — Đối chiếu hai phim và tách hợp đồng biên kịch
- Bữa cơm của mẹ: ZIP 35/35 hash đúng, omissions rỗng. Research JSON nhận hợp lệ; SCREENPLAY_MARKDOWN REFUSED, 1 attempt, safe_retry=false. Đối chiếu độc lập request, fingerprint, claim, Job ID, Router, response hash và checkpoint khớp. 1 GET, 0 job mới theo index. Tài khoản khác với Người thợ làm đồng hồ. Cả hai prompt có 15 context documents, rule bundle lặp chính xác và chỉ định GPT final authority trái MUSE ONLY. Phản hồi generic không cho biết lý do từ chối.
- Đã xong: nghiệm thu thực tế ZIP HF16 CP07 và đối chiếu bằng chứng hai dự án.
- Đang làm: code mới chỉ chiếu ngữ cảnh của tác vụ author Markdown; sửa quyền sáng tạo Muse, bỏ bản sao JSON tương đương, chuyển 6 trường schema/gate danh mục sản xuất sang giai đoạn compiler, giữ nguyên REQUEST, Skill Capsule, user locks, scope và nội dung sáng tạo. Không đổi claim cũ, không resend hoặc đổi tài khoản cho Job REFUSED.
- Test local Python: 3/3 unit tests projection PASS; replay thuần local trên hai prompt đã lưu (không gửi AI): 35.938→29.988 byte và 35.713→29.794 byte, Skill Capsule giữ nguyên. Chưa kiểm thử Windows hay live bản mới, chưa chứng minh nguyên nhân refusal đã giải quyết. Luồng tích hợp/duyệt còn cần nghiệm thu. Nhánh 01 Đang làm, 0/6.


## Windows acceptance — CP07 AUTHOR CONTEXT (30/11/2026 18:11 ICT)
- User PowerShell: checkout ba186511bb9b266af7740ade141962757ddf8b92 verified; 38 passed in 8.34s; CP07 AUTHOR CONTEXT UPDATE PASS.
- Suites: author_context, creative_workflow, studio_candidate, native_output, native_recovery, diagnostic_evidence. Offline regression accepted. Studio launch invoked, live Muse acceptance not yet established.
- Next: independent new original short-film project in MUSE ONLY / PRO / native JSON / creative Markdown; retain old REFUSED jobs without retry or provider/account changes. Inspect received screenplay, verified mapping/package and explicit review/import. On refusal preserve evidence and stop; no repeat submission. Branch 01 Đang làm; milestones 0/6.


## Live evidence — Chú chim nhỏ tìm nhà (30/11/2026 18:24 ICT)
- ZIP HF16_DETAIL_20261130_182432_685607.zip MOV_3EDBC53BEA, 43/43 manifest entries verified; all 7 prompt/response SHA-256 pairs and 6 completed Router result canonical hashes match. Policy MUSE ONLY / CINEMA MAX; native list empty, ordinary JSON transport, not Creative Markdown. Do not attribute this to author Markdown projection.
- RESEARCH_PLAN + SCREENPLAY + 4 SCENE_CONSULTATION completed. Saved draft has 4 scenes, 8 planned shots, 10 dialogue turns, 30s. SCREENPLAY_PACKAGE REFUSED, job 81a19e87514025d7f65ff3fcb53033501eadb35a03c75fc5eb51c763fec19ca9, attempt 1, safe_retry false; generic refusal, hash matches router and checkpoint. Prompt bytes research 3158 / screenplay 48433 / consultations 6611–6945 / package 155645. Workflow includes 21 docs (67958 bytes decoded); provider authority conflicts remain in raw docs. Cause of refusal unconfirmed.
- Added read-only Screenplay Studio button for verified saved JSON draft when final package is REFUSED. Revalidates request, checkpoint, matching router task and result digest; no proposal, no production approval, no API or resend. New unit tests authored; not yet executed on Windows. Package compiler still requires valid AI file map; do not invent structured media decisions or silently promote draft. Existing project can read saved draft after update; no new project needed. Branch 01 Đang làm; milestones 0/6.


## Nghiệm thu đọc bản thảo thật — 30/11/2026 18:32 ICT
- Ảnh Windows xác nhận nút Đọc bản thảo CP07 đã lưu và nội dung gốc 4 Scene hiển thị trong Screenplay Studio của Chú chim nhỏ tìm nhà. Chức năng đọc bản thảo: Đã xong trong phạm vi này; chưa có log pytest Windows của b515cf9.
- Đối chiếu lại ZIP 182432: 43/43 hash đúng. Bản thảo có overview, scenes (id/script/continuity/priority), chưa có result.json production file-map, Master prompts, asset slots, image jobs. 8 shot dự kiến giữ 3–5s; 7/8 thời lượng không thuộc tập source duration 5/6/8/10s của compiler. Không đồng nhất thời lượng giữ với thời lượng nguồn. Research NOT_REQUIRED.
- Không tạo lại kịch bản, không resend Job REFUSED, không duyệt giả. Cần tách dữ liệu sáng tạo còn thiếu và biên dịch kỹ thuật; mọi quyết định sáng tạo bổ sung cần đúng provider policy hoặc được người dùng cho phép rõ ràng. Nhánh 01 Đang làm; 0/6.


## SCREENPLAY_PACKAGE PRO — P1 (30/11/2026)
- Đã code bộ chuẩn bị nguồn và lắp ghép cục bộ: xác minh request, owner, bản thảo, receipt tham vấn Scene, research pack, enriched ZIP và package refusal; giữ nguyên source. Tách contract GLOBAL/Master, SCENE theo ID, DOCUMENTS/QC; khóa nguyên văn thoại DLG và speaker, ràng buộc fragment với SHA-256 plan, kiểm scope asset, source duration, đủ file. Compiler V8.6 và preflight clone hiện có vẫn là cổng kỹ thuật.
- CLI --prepare mặc định chỉ tạo PLAN.json trong diagnostics; --fragments chỉ biên dịch preview từ dữ liệu bổ sung được cung cấp rõ ràng, không tự gọi AI, không retry, không đổi provider, không import/approve. Phạm vi pilot: MUSE ONLY PRO/MAX, saved JSON draft, research NOT_REQUIRED, package refusal, thoại nguồn theo grammar DLG rõ ràng. Các trường sáng tạo chưa có không được giả lập.
- Đã viết 12 test cases thuần lắp ghép/kiểm khóa; chưa chạy trên Windows hoặc tích hợp thật. Cần nghiệm thu PLAN dự án Chú chim nhỏ tìm nhà, sau đó cung cấp các fragment sáng tạo theo đúng quyền AI. Chưa hoàn thiện tự động tạo fragment, chưa có gói sản xuất đạt preflight, chưa chuyển duyệt. Nhánh 01 Đang làm, milestones 0/6.


## SCREENPLAY_PACKAGE PRO P2 — 30/11/2026
- P1 Windows acceptance: a788b5f checked out; 38 passed in 16.38s. Actual project MOV_3EDBC53BEA PLAN d00523bd942e3a7498906071dfdfd03c90de0fc2e79dd7b638c70f557fddb615, GLOBAL + 4 SCENE + DOCUMENTS; 10 exact dialogue locks, 4 advice scenes, 0 submissions. P1 source validation Đã xong.
- P2 code: explicit CLI for new scoped creative tasks (PACKAGE_MASTER_PLAN, PACKAGE_SCENE_DIRECTION, PACKAGE_DOCUMENTS) using exact same MUSE ONLY connection/model, stage-specific workflow reference, original skill capsule, source/advice/continuity. Copy original scene script and derive source duration locally. Verify response stage/plan, scope, dialogue, then assemble and compile via existing V8.6 + isolated preflight. Preserve original refused SCREENPLAY_PACKAGE receipt; no repeat submission, no provider switch. Stop on refused/uncertain or malformed stage, reuse exact completed stages only. No import/approval/render. New tasks require explicit --execute-new-direction with exact plan hash.
- Seven P2 test cases authored; not yet executed here or on Windows. No live AI jobs sent by this commit. Need Windows test and actual direction/preview acceptance; P2 preview does not authorize production, handoff remains pending. Branch 01 Đang làm; 0/6.


## P2 live refusal — 30/11/2026
- Windows 04ef33d: 45 passed in 16.25s. GLOBAL PACKAGE_MASTER_PLAN 55798 bytes; REFUSED job 3f45948cbf0b7d7836610bc09ac0496c637bbb73fb72ea0e9625f25c67191670. Scene/document tasks not reached in pasted log. P2 live NOT PASS. Provider refusal reason not established; shorter prompt did not resolve it.
- Disable P2 recovery-path live execution before constructing any transport or reading keys. Preserve all previous receipts; no retry, account change or alternate provider fallback. New local status command binds exact plan/checkpoint/binding/Router/transport receipt and verifies prompt and response hashes; HF16 export adds stage status and exact verified prompt/response. Three new tests authored; not yet executed. No further live jobs in this change.
- Remaining blocker: provider review of generic refusal or independently authorized normal future workflow; existing MUSE ONLY candidate must not be silently migrated. P1 remains accepted, P2 offline pass, production package and film incomplete. No new test project or repeated prompt trial. Branch 01 Đang làm; 0/6.


## SMART DURATION + SMART CONVERSATION PRO P1 (30/11/2026)
- User approved flexible story pacing, no fixed Scene duration or forced footage padding, and bounded clarification handling. New intelligent CP07 requests use AUTO SMART by default; explicit FLEXIBLE/FIXED options supported in contract via hf12 settings smart_duration object. Native export bypasses legacy exact-part and fixed-shot expansion for these new requests only. Native import validates source lengths, planned cuts, dialogue protection, explicit final range; no exact target in AUTO. Compiler includes request-specific timing override. Existing REQUEST and owner unchanged. Actual postproduction duration gates/UI remain pending.
- Added local response observation to ordinary Muse text receipt, with hash binding, structured question/options/confirmation, natural-language possible-question review, factual proposal from allowlisted known project fields, duplicate and max 3 total turns, sticky refusal and separate supplemental review. No provider calls or click authorization in this module. Not yet a live same-thread adapter; old Gateway unmodified. No repeated pressure after explicit refusal; no artificial approval. P2 dispatch remains disabled. Existing film not silently migrated. Nine new offline tests authored, not executed yet.
- Actual evidence: user supplied exact P2 response generic refusal; screenshot bird package after user manually said 'tạo đi' shows Muse generated a Markdown draft, not production package. Preserve refusal history; no proof of spontaneous reply or provider automation detection. Need later thread binding, safe artifact collection, clarification transport, UI, postproduction tests. Branch 01 Đang làm; no finished movie yet.

## 01/12/2026 — 5-AI FULL AUTO / ZERO EXTRA CREDIT requirement extension
User-approved new scope, not implemented or accepted. See [canonical spec](PROJECT_MEMORY/5_AI_FULL_AUTO_ZERO_EXTRA_CREDIT_PRO.md) and [master progress tracker extension](PROJECT_MEMORY/MASTER_PROGRESS_TRACKER.md). FIX01D2 Windows offline baseline 1430/1430, gateway 57/57; deployment/live and remaining REV scope open. Keep existing 16-group queue and six delivery milestones. Provider automation entitlement unverified; no paid fallback or extra credits. No increase in completed milestones.

## 01/12/2026 — User clarification: preserve existing input contract
The Gemini four-input suggestion is advisory only, not an approved default, replacement, or restriction. Retain all existing input fields, modes, options and CP08 multi-source requirements (idea, story/novel, documents, existing script, video/film, images/comic, audio, mixed sources), advanced/manual controls and flexible duration policies. AI may propose only unspecified parameters within existing user-authorized scope. One-click automation remains a goal using the full existing input contract. A separate simplified four-input preset is an optional design proposal, not approved implementation; do not implement or make it default unless explicitly approved later. ZA06 acceptance is full existing-input parity and authorized A–Z execution, not four compulsory fields. All other approved zero-extra-credit requirements and existing acceptance priorities remain unchanged.
