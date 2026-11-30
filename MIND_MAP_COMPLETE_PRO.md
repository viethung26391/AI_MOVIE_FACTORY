# AI MOVIE FACTORY — MIND MAP TOÀN DỰ ÁN

**30/11/2026 · 0/6 đợt bàn giao hoàn chỉnh · Đang làm CP07.**

**Chưa làm**: phần việc chưa hoàn thành và chưa có triển khai được xác minh. **Đang làm**: đã có một phần mã hoặc đang hoàn thiện/kiểm thử. **Đã xong**: đã nghiệm thu đúng phạm vi của hạng mục được nêu.

Các mục giao diện mới được đánh giá theo việc tích hợp vào Tool; công việc ở chat riêng chưa được xác minh. 55/55 test Windows không chứng minh đã hoàn thành phim.

| Chưa làm | Đang làm | Đã xong |
|---:|---:|---:|
| 15 | 33 | 5 |

## Mind map tổng quan

```mermaid
mindmap
  root((AI MOVIE FACTORY COMPLETE PRO))
    01 Nhập nội dung và biên kịch
      Đã xong Research và tải thử tài liệu
      Đang làm Tự nhận kịch bản
      Đang làm Duyệt và import
      Chưa làm Video to Movie
    02 Bộ não AI và Skill
      Đã xong GPT2API và Muse2API
      Đang làm 9 chế độ AI
      Đang làm Reasoning và Skill
      Đang làm API Pool và quota
    03 Master và đạo diễn
      Đang làm Master tài nguyên
      Đang làm Scene và Shot
      Đang làm Thoại và continuity
    04 Sản xuất tự động
      Đã xong Phục hồi proxy trước gửi
      Đang làm 10 Muse và Scene Pool
      Đang làm Tạo footage và Take
      Chưa làm Phim 30 giây A–Z
    05 QC và hậu kỳ
      Đang làm Double QC và Retake
      Đang làm Smart Cut và Editor
      Đang làm Nhạc thoại phụ đề
      Chưa làm Upscale và MP4 nghiệm thu
    06 Phim dài tập
      Đang làm Series Memory
      Đang làm Lịch và continuity
      Chưa làm Nghiệm thu 80 tập
    07 Telegram
      Đang làm Kết nối nhận gửi file
      Đang làm Đọc dự án và kịch bản
      Chưa làm Ra lệnh và import
      Chưa làm Gửi phim và Mini App
    08 Giao diện
      Đang làm Studio và Live Monitor
      Chưa làm tích hợp UI mới
    09 Hệ thống và phát hành
      Đã xong Windows 55 test PASS
      Đang làm Backup và rollback
      Chưa làm Đối chiếu V7 và iMuse
      Chưa làm FINAL RELEASE
```

## Chi tiết từng nhánh — bấm mở để xem toàn bộ

<details>
<summary><b>01. Nhập nội dung & biên kịch</b></summary>

| Trạng thái | Chức năng | Đã làm / còn phải làm |
|---|---|---|
| Đã xong | Nhập ý tưởng và Muse nghiên cứu | Đã chạy research JSON thật; đã có bản thảo Muse. |
| Đã xong | Tải thử tài liệu JSON và Markdown | Probe file thật đã đạt; không đồng nghĩa đã nhận mọi kịch bản dài. |
| Đang làm | Tự nhận kịch bản hoàn chỉnh | Còn vướng vòng đời phản hồi; xác minh tài liệu đến muộn độc lập, không biến REFUSED thành PASS. |
| Đang làm | Chuyển kịch bản vào dự án | Có mapping, compiler V8.6 và kiểm thử; cần nghiệm thu tự động chuyển bản thảo hợp lệ vào duyệt/import. |
| Đang làm | Screenplay Studio / Script Doctor | Có nền tảng; còn nghiệm thu phản biện, sửa, version, khóa nội dung, duyệt. |
| Chưa làm | Creative Input nâng cao / Video to Movie | Phân loại tài liệu, ảnh/video/audio tham chiếu, nghiên cứu nguồn và tái dựng sáng tạo có quyền sử dụng; chưa hoàn chỉnh. |

</details>

<details>
<summary><b>02. Bộ não AI & Skill</b></summary>

| Trạng thái | Chức năng | Đã làm / còn phải làm |
|---|---|---|
| Đã xong | GPT2API, Muse2API | Kết nối đã xác minh trong các thử nghiệm trước. |
| Đang làm | 9 chế độ AI | Có policy/router; chưa nghiệm thu đầy đủ từng mode. MUSE ONLY; GPT+MUSE; CLAUDE+MUSE; GEMINI+MUSE; CLAUDE+GEMINI+MUSE; CLAUDE+GPT+MUSE; GEMINI+GPT+MUSE; FULL MULTI-AI; AUTO SMART PRO. |
| Đang làm | Smart Reasoning | Có model registry/router; LOW kỹ thuật, MEDIUM chuyên môn thường, HIGH sáng tạo; GPT chính, không fallback âm thầm. |
| Đang làm | Skill Library tự thích nghi | Có capsule, adaptive intelligence, thể loại; còn nghiệm thu tự tối ưu khi thêm skill, context dài. |
| Đang làm | Nhiều API Key / quota / failover | Có pool, vault, health và test; cần nghiệm thu thật theo API khả dụng. Gemini chỉ text; Claude/Codex không là phụ thuộc bắt buộc. |
| Đang làm | Nghiên cứu và kiểm định sự kiện | Research thật đã chạy; cần nghiệm thu fact audit xuyên suốt. Tool là trung gian duy nhất giữa AI. |

</details>

<details>
<summary><b>03. Master & đạo diễn</b></summary>

| Trạng thái | Chức năng | Đã làm / còn phải làm |
|---|---|---|
| Đang làm | Master nhân vật, bối cảnh, đạo cụ, giọng | Có nền tảng, cần nghiệm thu đồng nhất asset và tham chiếu thật. |
| Đang làm | Scene / Shot Direction | Có validator và luồng chỉ đạo; cần nghiệm thu nghệ thuật do AI quyết, Tool kiểm kỹ thuật, không tự đổi ý nghĩa. |
| Đang làm | Thoại, diễn xuất, góc quay, thời lượng linh hoạt | Không ép tỷ lệ thoại; multi-speaker theo năng lực thực; duration buffer và kiểm định continuity. |
| Đang làm | Đồng nhất nhân vật & continuity | Có dữ liệu/skill; cần chứng minh trên footage nhiều Scene. |

</details>

<details>
<summary><b>04. Sản xuất tự động</b></summary>

| Trạng thái | Chức năng | Đã làm / còn phải làm |
|---|---|---|
| Đã xong | Chuyển Muse khi lỗi proxy trước gửi | Đã chạy thật trong trường hợp retry được xác minh, không áp dụng cho REFUSED/UNKNOWN. |
| Đang làm | Quản lý 10 Muse | Có account pool/lock; cần nghiệm thu đồng thời, health, hiển thị account đang hoạt động. |
| Đang làm | Phân công theo Scene | N Muse hoạt động → N Scene khả thi, có thể xuyên tập; giữ dependency, không trùng. |
| Đang làm | Tạo hình / video / Take | Có pipeline; cần chạy thật liên tục từ Master đến footage. |
| Đang làm | Tự động vận hành và phục hồi | Checkpoint, retry có điều kiện, safe stop/resume; cần nghiệm thu không hỏi giữa chừng khi đủ quyền, không giả PASS. |
| Chưa làm | Phim đầu tiên 30 giây A–Z | Chưa nghiệm thu hoàn chỉnh từ ý tưởng đến MP4. |

</details>

<details>
<summary><b>05. QC & hậu kỳ</b></summary>

| Trạng thái | Chức năng | Đã làm / còn phải làm |
|---|---|---|
| Đang làm | Double Check QC | Có nền tảng Local + Muse; Check1 PASS bỏ Check2 theo tiêu chí, FAIL/UNCERTAIN kiểm tiếp; NOTE theo Shot/timecode. |
| Đang làm | Auto Retake / Best Take | Có thành phần; cần AI chọn take tốt nhất và phục hồi có giới hạn. |
| Đang làm | CP06 Smart Evidence Cut | Đã PASS kiểm thử offline; cần chạy footage thật, Muse quyết EDL script-first, bảo vệ thoại. |
| Đang làm | Giọng, ASR, lipsync, âm thanh | Có thành phần; cần kiểm định thực tế, không block vô lý vì ASR mâu thuẫn. |
| Đang làm | Nhạc và mix FFmpeg | Có nền tảng; Muse nhạc WAV/MP3, spotting, quyền sử dụng, mix. |
| Đang làm | Phụ đề Việt / Anh | Có thành phần; đồng bộ theo âm thanh thực, SRT/VTT và burn-in tùy chọn. |
| Chưa làm | Upscale PRO | Chưa nghiệm thu; phù hợp GTX1060, bảo toàn nguồn. |
| Chưa làm | Xuất phim cuối, QC report | Chưa nghiệm thu MP4 A–Z, phân biệt preview và release. |

</details>

<details>
<summary><b>06. Phim dài tập</b></summary>

| Trạng thái | Chức năng | Đã làm / còn phải làm |
|---|---|---|
| Đang làm | Series Memory 80 tập × 1 phút | Có nền tảng và kiểm thử; chưa nghiệm thu toàn series. |
| Đang làm | Nhớ nhân vật, sự kiện, continuity xuyên tập | Phân vùng memory, context, scene binding và phục hồi. |
| Đang làm | Lịch và hàng đợi nhiều dự án | Có thành phần; nghiệm thu ưu tiên, phụ thuộc, tài nguyên, không trùng. |
| Chưa làm | Sản xuất, xuất và giao đủ tập | Chưa nghiệm thu thực tế 80 tập. |

</details>

<details>
<summary><b>07. Telegram Local Bot API</b></summary>

| Trạng thái | Chức năng | Đã làm / còn phải làm |
|---|---|---|
| Đang làm | Kết nối Bot / quyền truy cập / hàng đợi | Đã code và test Windows trong suite 55 PASS; chưa kết nối Bot thật. |
| Đang làm | Xem dự án, tiến độ, kịch bản | Đã code, test; đọc SQLite chỉ đọc, không giả live heartbeat. |
| Đang làm | Nhận file gốc và SHA-256 | Đã code, test; kho chờ import, giới hạn do Tool đặt 2 GB. |
| Đang làm | Gửi file kịch bản Markdown | Đã code, test; chưa gửi Bot thật. |
| Chưa làm | Ra lệnh tự nhiên / voice / tạo phim / pause / resume | Chưa tích hợp Command Router nghiệp vụ. |
| Chưa làm | Tự phân loại và import đúng dự án | Chưa hoàn chỉnh; kiểm định ZIP và cổng import. |
| Chưa làm | Điều hành Series, QC, retake, editor, lịch | Chưa hoàn chỉnh. |
| Chưa làm | Gửi phim gốc / preview / phụ đề / báo cáo / log | Chưa hoàn chỉnh. |
| Chưa làm | Trợ lý điều hành và Mini App backend | Chưa hoàn chỉnh; HTTPS, auth, phân quyền. |

</details>

<details>
<summary><b>08. Giao diện & theo dõi</b></summary>

| Trạng thái | Chức năng | Đã làm / còn phải làm |
|---|---|---|
| Đang làm | Studio cũ và Live Monitor | Có GUI/monitor, một số test; chưa xác nhận GUI bản cập nhật mới từ log. |
| Chưa làm | Tích hợp giao diện mới 10 Tab | Chat riêng xử lý; chưa xác minh bản tích hợp. |
| Chưa làm | Tích hợp UI Screenplay, Master, Cinema Editor, sơ đồ Film → Scene → Shot → Take | Chat riêng thiết kế; Engine cung cấp dữ liệu và API nghiệp vụ. |
| Đang làm | Theo dõi tất cả AI và 10 Muse | Có monitor cục bộ; còn heartbeat, account mapping, trạng thái lỗi/tiến độ thật. |
| Chưa làm | Tích hợp Telegram Mini App UI | Chat riêng; backend còn phải xây dựng. |

</details>

<details>
<summary><b>09. Hệ thống & phát hành</b></summary>

| Trạng thái | Chức năng | Đã làm / còn phải làm |
|---|---|---|
| Đã xong | Baseline Windows / GitHub | 7c0aff6: 55/55 PASS 10,71 giây, checkout xác minh thành công; trước đó 7aeb2cd: 133 PASS. |
| Đang làm | Backup, rollback, update một lần | Có nền tảng, cần nghiệm thu bản cuối; giữ dữ liệu, SHA-256, Python 3.12 x64, không force push. |
| Đang làm | Bảo mật / log / chẩn đoán | Có nền tảng; không lộ key, token, cookie; kiểm tra quyền, audit, recovery. |
| Chưa làm | Đối chiếu iMuse / Muse V7 | Chưa nghiệm thu đủ chức năng và trải nghiệm thực tế. |
| Chưa làm | FINAL RC và bộ cài chính thức | Chưa phát hành; cần phim thật, kiểm thử, tài liệu, rollback. |

</details>

## Thực tế trong đợt phát triển mới nhất

- Đã code và kiểm thử Windows: hồ sơ bản thảo bổ sung chờ duyệt; Telegram inbox/outbox, truy vấn dự án, nhận file, gửi kịch bản.
- Chưa xử lý xong: Muse → nhận kịch bản hợp lệ → duyệt/import → tạo Master → quay → MP4. Không có thêm công đoạn sản xuất hoàn chỉnh đã nghiệm thu.
- Ưu tiên trước mắt: nhận kịch bản và chạy phim 30 giây hoàn chỉnh; Telegram nâng cao tạm hoãn, UI chat riêng.
- Bản đồ chỉ là hồ sơ theo dõi, không thay đổi mã nghiệp vụ.

[Trang tiến độ đơn giản](ROADMAP_COMPLETE_PRO.md) · [Chi tiết kỹ thuật và bằng chứng](ROADMAP_COMPLETE_PRO_TECHNICAL.md)

Cập nhật đồng bộ các bản đồ khi có commit hoặc bằng chứng kiểm thử mới; không đánh dấu hoàn thành dựa vào số lượng commit.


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
