# AI MOVIE FACTORY — BẢN ĐỒ TIẾN ĐỘ COMPLETE PRO
**Cập nhật: 30/11/2026 (giờ Việt Nam).**  
**Bộ đếm bàn giao: 0/6. Đang phát triển đợt 1/6.**  
Nhánh Engine thử nghiệm: `gpt/cp07-smart-intelligence-fix04`. Mốc Windows mới nhất: `7c0aff6684e6f6e1e0d9a11b455225dd92f73db4` — 55 passed in 10.71s, UPDATE PASS (log người dùng). Mốc trước: 7aeb2cd, 133 tests PASS.  
Mốc mã nghiệp vụ mới nhất tại thời điểm lập map: [ddd39fb](https://github.com/viethung26391/AI_MOVIE_FACTORY/commit/ddd39fb6ae71cd50ff9f056e41cca64f32e7ed87). Commit cập nhật chính tài liệu này có thể mới hơn mốc mã nghiệp vụ. **Không merge MAIN/PRODUCTION, không tuyên bố CP07 COMPLETE.**

## 1. Sơ đồ tổng quan
```mermaid
flowchart TD
  A["Ý tưởng / tài liệu / voice / video"] --> I["Creative Input — CP08"]
  TG["Telegram Local Bot API — đang code"] --> I
  UI["Studio / Mini App UI — chat riêng"] --> I
  I --> E["CP07 Engine: Router, Skill, Memory, Research"]
  E --> S["Biên kịch & nhận kết quả — ĐIỂM NGHẼN"]
  S --> G["Kiểm định và duyệt kịch bản"]
  G --> M["Master: nhân vật, bối cảnh, đạo cụ, giọng"]
  M --> D["Đạo diễn Scene / Shot"]
  D --> P["Scene Pool: Muse 1–10"]
  P --> Q["Double QC / Retake / Best Take"]
  Q --> F["CP06 Smart Evidence Cut / Editor"]
  F --> H["Music / Voice / Subtitle / Upscale"]
  H --> Z["MP4 / Series / QC report"]
  Z --> T["Telegram Delivery / Export"]
  X["Series memory 80 tập / continuity"] -.-> E
  X -.-> D
  R["Recovery / checkpoint / backup / audit"] -.-> E
  R -.-> P
  R -.-> H
  L["Live Monitor & trạng thái"] -.-> E
  L -.-> P
  classDef blocked stroke:#c43a36,stroke-width:3px;
  classDef working stroke:#cc8b28,stroke-width:2px;
  classDef external stroke:#6085c4,stroke-dasharray:4 3;
  class S blocked;
  class E,TG,T working;
  class UI external;
```

## 2. Quy ước trạng thái
- **LIVE**: có chứng cứ vận hành thật đúng phạm vi nêu rõ.
- **OFFLINE**: có log kiểm thử kỹ thuật; không đồng nghĩa nghiệm thu sản xuất.
- **CODE**: mã đã commit; chưa chạy bộ test tương ứng trên Windows hoặc chưa có chứng cứ.
- **PARTIAL**: có thành phần, chưa đủ toàn bộ yêu cầu.
- **TODO**: chưa hoàn thành hoặc chưa xác minh có triển khai.
- **BLOCKED**: điểm nghẽn hiện tại; ghi rõ lý do và tiêu chí thoát.
- **UI-CHAT**: trách nhiệm chat giao diện riêng; trạng thái chưa được xác minh trên nhánh Engine.
- Không suy diễn tỷ lệ % hoàn thành từ số module/test. Một đợt chỉ tính bàn giao khi đạt tiêu chí nghiệm thu đã nêu.

## 3. Danh mục từng nhánh nghiệp vụ
| ID | Nhánh / chức năng | Hiện tại | Còn phải làm / tiêu chí nghiệm thu | Đợt |
|---|---|---|---|---|
| E01 | GPT2API, Muse2API, Workflow V8.6 | LIVE thành phần | Giữ tương thích, xác minh health và phiên bản thực | 1 |
| E02 | 9 Production Mode, GPT chính, Claude/Gemini tùy chọn | PARTIAL | Nghiệm thu policy, không fallback trái mode; Gemini text-only; không phụ thuộc Codex | 1/4 |
| E03 | Smart Reasoning, model registry, adaptive skill | PARTIAL/OFFLINE | AUTO SMART, HIGH cho sáng tạo; không fallback âm thầm; Skill tự tối ưu, capsule và context bền vững | 1/2 |
| E04 | API key pool, quota, health, failover | PARTIAL/OFFLINE | Multi-key, cooldown, giới hạn tổng, an toàn khóa; test thật theo API có sẵn | 1/4 |
| E05 | Muse account pool, proxy | LIVE phục hồi pre-send proxy | Kiểm tra profile/account mapping, lock, health, giới hạn concurrency 10; không resend UNKNOWN/REFUSED | 1 |
| E06 | Native JSON/MD download | LIVE probe JSON object & MD | Nghiệm thu tài liệu dài và tài liệu xuất hiện muộn; xác minh toàn bộ truyền nhận | 1 |
| E07 | Research / fact evidence | LIVE research JSON | Kiểm định research pack, fact audit và kết nối đúng scope | 1 |
| E08 | Screenplay author → mapping → package → review | BLOCKED | Bản thảo thật xuất hiện sau REFUSED; code supplemental review chưa nối Gateway. Xác minh thread/marker, provenance, giữ refusal; không tự gửi lại/đổi tài khoản. Nghiệm thu kịch bản hợp lệ và cổng duyệt | 1 |
| E09 | Recovery / checkpoint / audit | PARTIAL | Giữ trạng thái bất định, idempotency, phục hồi đúng điều kiện, restart/resume | 1/4 |
| E10 | Live Monitor backend | PARTIAL/OFFLINE | GPT/Muse/Claude/Gemini, metadata đúng nguồn, account labels và trạng thái thực; không double count | 1/4 |
| C01 | Creative Input: ý tưởng, tài liệu, media | PARTIAL | Phân loại, nghiên cứu, nhập nguồn an toàn, truy xuất nguồn | 2 |
| C02 | Video to Movie | TODO | Phân tích video tham chiếu, tái dựng sáng tạo có quyền sử dụng; kiểm định timeline | 2 |
| C03 | Screenplay Studio / Script Doctor | PARTIAL | Version, phản biện, duyệt, thay đổi có kiểm soát | 2 |
| C04 | Master nhân vật/bối cảnh/đạo cụ/voice | PARTIAL | Asset ID, tham chiếu, consistency, Master đạt duyệt | 2 |
| C05 | Shot Direction / multi-speaker | PARTIAL | AI quyết nghệ thuật; Tool validator kỹ thuật; phục hồi có giới hạn, giữ locks; tiếng Anh prompt, thoại đúng ngôn ngữ | 2 |
| P01 | Scene dispatch theo số Muse hoạt động | PARTIAL/OFFLINE | N Muse đủ điều kiện → N Scene độc lập khi đủ việc; xuyên ranh giới tập, bảo đảm dependency/continuity, không trùng | 2 |
| P02 | Sản xuất footage/Take song song | PARTIAL | Live Master → video, asset hash, retry hợp lệ, cache và checkpoint | 2 |
| Q01 | Double QC Local + Muse, conditional check | PARTIAL/OFFLINE | Check1 PASS bỏ Check2 đúng tiêu chí; FAIL/UNCERTAIN kiểm tiếp; NOTE shot/timecode; lỗi cứng xử lý đúng | 3 |
| Q02 | Auto Retake / Best Take / unattended | PARTIAL | Giới hạn phục hồi, AI chọn phương án sáng tạo tốt, không giả PASS; không hỏi giữa chừng nếu đủ quyền | 3 |
| Q03 | Smart Evidence Cut CP06 | OFFLINE | Script-first, Muse quyết EDL từ bằng chứng; bảo vệ thoại, nghiệm thu trên footage thật | 3 |
| Q04 | Voice/ASR/lipsync/âm thanh | PARTIAL | Giọng nhất quán, timing, QC theo shot, không block vô lý vì ASR mâu thuẫn | 3 |
| Q05 | Music / mixing / subtitle VI-EN / FFmpeg | PARTIAL | Music spotting, quyền sử dụng, mix, subtitle sync, xuất MP4 thật; preview không giả release | 3 |
| Q06 | Upscale PRO | TODO | Kiểm tra chất lượng, cấu hình phù hợp GTX 1060, không phá source, đo thực tế | 3 |
| S01 | Series 80 tập × 1 phút | PARTIAL/OFFLINE | Memory phân vùng, continuity xuyên tập, không mất context, resume và tiến độ | 3 |
| S02 | Lịch / queue nhiều dự án | PARTIAL | Tài nguyên, dependency, ưu tiên, safe stop/resume, không trùng | 3/4 |
| T01 | Telegram Local Bot API | CODE/OFFLINE | Local server, token/allowlist, Windows service/lifecycle, không cloud fallback; live getMe/poll | 1 |
| T02 | Inbox/outbox, phân quyền, chống trùng | CODE/OFFLINE | Kiểm thử thật restart, stale updates, revocation, UNKNOWN; ACL/secret storage | 1 |
| T03 | /projects, /progress, /script | CODE/OFFLINE | Đọc SQLite thật; không giả heartbeat/duyệt | 1 |
| T04 | Nhận file vào quarantine | CODE/OFFLINE | getFile local, nguyên byte, hash, kiểm tra cache path/size; ACL/quota tổng; chưa import | 1/2 |
| T05 | /scriptfile gửi kịch bản MD | CODE/OFFLINE | sendDocument local file URI, hash/ACK; live kiểm thử; giới hạn kịch bản 8 MB | 1 |
| T06 | Ra lệnh sản xuất, ngôn ngữ tự nhiên, voice/ASR | TODO | Command Router nghiệp vụ, authorization, revision/approval gates, durable command ids; không shell | 2 |
| T07 | Smart Import theo dự án | TODO | Nhận diện loại tài liệu, preview, kiểm định ZIP, ánh xạ project, import đúng cổng | 2 |
| T08 | Telegram Series/QC/Editor/scheduler | TODO | Lệnh nghiệp vụ thật, theo dõi/retake/timecode, quyền và chống trùng | 3 |
| T09 | Gửi MP4 gốc, preview, phụ đề, báo cáo, log | TODO | Chọn artifact được phép xuất, hash, giới hạn Bot API, queue lớn, ACK; không giả bản preview là release | 3 |
| T10 | Mini App backend / trợ lý điều hành | TODO | HTTPS/auth initData, chống replay, API chung, phân quyền; UI chat riêng | 4 |
| U01 | Studio 10 Tab, Screenplay/Master/Scene/Editor | UI-CHAT | Tích hợp backend và hợp đồng dữ liệu; không ghi đè nhánh UI | 4 |
| U02 | Live Monitor, Telegram Mini App UI | UI-CHAT | Dùng trạng thái đã xác minh; thao tác đơn giản, không gọi AI trực tiếp | 4 |
| R01 | GitHub/backup/rollback/installer | PARTIAL | Python 3.12 x64, SHA-256, giữ data, update có rollback, không force | 4/6 |
| R02 | Nghiệm thu end-to-end / iMuse, Muse V7 parity | TODO | Phim thật, series, QC, đối chiếu chức năng; không chỉ PASS test | 5 |
| R03 | FINAL RELEASE | TODO | Bộ cài, mã nguồn, tài liệu, backup/rollback, release có nghiệm thu | 6 |

## 4. Lộ trình 6 đợt bàn giao (giữ nguyên)
| Đợt | Mục tiêu | Điều kiện bàn giao | Trạng thái |
|---|---|---|---|
| 1/6 CP07 COMPLETE | Unified Engine, biên kịch, nhận tài liệu, router/recovery; nền tảng Telegram local | Kịch bản hợp lệ vào luồng duyệt; kiểm thử tích hợp; Telegram kết nối thật nếu môi trường đã sẵn sàng; ghi rõ mọi phần chưa nghiệm thu | ĐANG LÀM |
| 2/6 CP08 COMPLETE | Creative Input, Master, Direction, Scene dispatch; Telegram input/command | Master và footage thực tế, không trùng, đúng continuity; nhập nội dung đúng project | CHƯA BÀN GIAO |
| 3/6 CP09 COMPLETE | Series, QC, hậu kỳ, Upscale; Telegram media/điều hành | Phim MP4 thật, QC/voice/music/subtitle và series theo phạm vi nghiệm thu | CHƯA BÀN GIAO |
| 4/6 CP10 COMPLETE | Tích hợp A–Z, UI riêng, 9 mode, Mini App backend | Dây chuyền tự động, UI tích hợp đúng API; các mode khả dụng nghiệm thu thực tế | CHƯA BÀN GIAO |
| 5/6 FINAL RC | Nghiệm thu phim thật, đối chiếu yêu cầu | Sửa tập trung lỗi, kiểm tra an toàn và dữ liệu | CHƯA BÀN GIAO |
| 6/6 FINAL RELEASE | Phát hành chính thức | Bộ cài có kiểm thử, rollback, tài liệu, nghiệm thu đủ | CHƯA BÀN GIAO |

Các nhánh độc lập có thể triển khai trong cùng đợt; không cần đợi hoàn thành toàn bộ Engine mới code Telegram/UI. Sáu đợt là mục tiêu bàn giao, không phải bảo đảm số lượt chat hay cho phép bỏ qua lỗi. Những API không có key/quota hợp lệ được ghi chưa nghiệm thu, không giả PASS.

## 5. Nhật ký cập nhật kể từ mốc Windows 7aeb2cd
| Commit | Nhánh | Thay đổi thực tế | Kiểm thử / giới hạn |
|---|---|---|---|
| [f6ca399](https://github.com/viethung26391/AI_MOVIE_FACTORY/commit/f6ca39993eecf656d7c85e560fe08f3c9a8b50cf) | E08/T01/T02 | Supplemental draft review và Local Bot inbox/outbox | CODE; review thủ công, không tự lấy file đến muộn; chưa Windows/live |
| [b78f07e](https://github.com/viethung26391/AI_MOVIE_FACTORY/commit/b78f07e0a151396fb13e211be5d7a3a819485c91) | T03 | Đọc project/progress/script từ SQLite read-only, kiểm lại quyền gửi | CODE; chưa Windows/live |
| [ee8accb](https://github.com/viethung26391/AI_MOVIE_FACTORY/commit/ee8accb71404e75f89b9930bc6b9fba9213b5b12) | T04 | Local getFile, quarantine nguyên byte, SHA-256 | CODE; chưa import, Windows/live chưa chạy |
| [ddd39fb](https://github.com/viethung26391/AI_MOVIE_FACTORY/commit/ddd39fb6ae71cd50ff9f056e41cca64f32e7ed87) | T05 | /scriptfile, hàng đợi file MD, sendDocument | CODE; chưa gửi thử Local Bot thật, chưa gửi MP4 |
| Commit map này | R01 | Tạo bản đồ, quy ước trạng thái và nhật ký | Chỉ tài liệu, không sửa Engine/UI |

**Bằng chứng hiện tại:** Windows 55 passed in 10.71s tại 7c0aff6 (đã fetch, checkout, xác minh HEAD, UPDATE PASS); trước đó 133 passed tại 7aeb2cd; A2B HF02 JSON/MD probe thật; research JSON và safe pre-send proxy retry thật. Bản thảo Người thợ làm đồng hồ do người dùng cung cấp có Project ID/Marker đúng nhưng chưa có chứng cứ tải raw artifact tự động, không phải native receipt đã xác minh. Gateway audit xác nhận REFUSED, safe_retry=false. Không kết luận nguyên nhân từ chối hay tự sửa để vượt từ chối.

## 6. Việc ưu tiên tiếp theo
1. E08: hoàn thiện đối soát vòng đời phản hồi hợp lệ và cổng duyệt, không sửa lịch sử refusal. Đọc đúng nguồn Gateway thực tế, không phỏng đoán. Nếu không thể xác minh nguồn, giữ REVIEW_REQUIRED và ghi rõ.
2. E01–E10: gom regression và luồng biên kịch hợp lệ → duyệt/import. Không đánh dấu COMPLETE nếu chưa có chứng cứ.
3. T01–T05: kiểm thử tích hợp Telegram Local Bot API, thiết lập local server/token/allowlist theo môi trường người dùng. Sửa lỗi tập trung; không yêu cầu Windows test riêng từng commit.
4. Các hạng mục CP08/09 độc lập có thể phát triển cùng lúc nhưng không làm lệch mục tiêu hoàn thành biên kịch.
5. UI chat riêng: giữ API nghiệp vụ ổn định, tích hợp tại CP10 theo baseline và diff thực tế.

## 7. Quy định duy trì bản đồ sau mỗi lần cập nhật
- Cập nhật chính file này cùng commit nghiệp vụ hoặc commit tài liệu ngay sau khi xác minh nhánh.
- Ghi ngày, commit, ID hạng mục, file thay đổi, trạng thái trước/sau, test đã thực chạy, lỗi/chặn còn lại; không ghi key/token/cookie/proxy password.
- Nếu chưa có commit mới hoặc chưa test, nói đúng như vậy. Không tăng bộ đếm 0/6 cho commit làm việc.
- Không xóa lịch sử, không đổi tên trạng thái tùy tiện, không force push. Khi baseline hoặc UI thay đổi phải đối chiếu diff trước khi tích hợp.
- Mọi lần bàn giao phải nêu lệnh cập nhật thống nhất, test và rollback theo đúng baseline. MAIN/PRODUCTION chỉ thay đổi khi được phép.


## Phụ lục: cách xem tiến độ
Bản đồ dễ đọc: [ROADMAP_COMPLETE_PRO.md](ROADMAP_COMPLETE_PRO.md). Giữ nguyên chi tiết kỹ thuật và cập nhật đồng bộ hai tài liệu sau mỗi lần thay đổi nghiệp vụ.

## Nhật ký nghiệm thu Windows — 30/11/2026
- Commit 7c0aff6684e6f6e1e0d9a11b455225dd92f73db4. 55 passed in 10.71s. CP07 WORKING BUILD UPDATE PASS.
- Suite: test_cp07_telegram_local, telegram_projects, telegram_files, telegram_delivery, supplemental_draft, creative_workflow, native_output, native_recovery, studio_candidate, unified_monitor.
- Đã gọi app.main, chưa xác minh GUI hoạt động. Không có chứng cứ live Telegram, phim hoàn chỉnh hoặc tự nhận bản thảo đến muộn. E08 vẫn BLOCKED; T01–T05 có test offline nhưng chưa LIVE.
- Chỉ cập nhật hồ sơ bằng chứng. Bộ đếm bàn giao 0/6.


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
