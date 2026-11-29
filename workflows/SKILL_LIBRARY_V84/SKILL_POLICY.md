# B. CHÍNH SÁCH GÓI QUY TẮC (SKILL POLICY)

Gói quy tắc là cách duy nhất để "Skill" đi vào sản xuất. Không có chuyện GPT tự mở link GitHub lúc làm phim, và không có chuyện dán nguyên README vào prompt.

## 1. Thành phần

| File | Vai trò | Ai sửa |
|---|---|---|
| `SOURCE_REGISTRY.json` | 30 nguồn: nền tảng thật, giấy phép, phân loại, mức bằng chứng, commit | Người audit; Tool ghi commit khi pin |
| `RULE_CARDS.json` | Các thẻ quy tắc đã diễn đạt lại (tiếng Anh), mỗi thẻ có ví dụ sai/đúng | Claude/GPT soạn → **người dùng duyệt** |
| `TASK_ROUTER.json` | Sinh tự động: task → danh sách rule bắt buộc | Script `build_kit.py`, không sửa tay |
| `RULE_PACK_MANIFEST.json` | Sinh tự động: phiên bản, SHA-256 từng file, số thẻ | Script `build_kit.py` |

## 2. Mức bằng chứng — không được tự nâng

Nguồn: `LINK_ONLY` → `README_READ` → `FILE_READ` → `PINNED` (có commit) → `KNOWLEDGE_READY` (thẻ đã duyệt).

Quy tắc khi chạy: `DELIVERED` (Tool chứng minh đã gửi) → `CITED` (output trích rule id hợp lệ) → `ENFORCED` (validator đạt) → `QC_VERIFIED` (video thật đạt). Lời GPT tự khai không nâng mức nào.

Trạng thái hiện tại của gói: **`DRAFT_NEEDS_USER_REVIEW`**, tất cả commit `PENDING_PIN`.

## 3. Giấy phép

| Trường hợp | Được làm | Không được làm |
|---|---|---|
| MIT / CC BY 4.0 (phần biên tập) | Diễn đạt lại phương pháp, ghi nguồn | Dán nguyên văn số lượng lớn |
| Không thấy license (S04, S14, S28, S23) | Diễn đạt lại ý tưởng ở mức phương pháp | Sao chép câu chữ, ví dụ, template |
| GPL (S20) | Đọc tham khảo | Chép code vào Tool |
| Không có license tổng (S18) | Không dùng | Sao chép, phân phối |
| Prompt cộng đồng (S08, S09) | Học cú pháp, cấu trúc | Đưa prompt của người khác vào gói |

Mọi thẻ mặc định `license_mode = PARAPHRASE_ONLY`.

## 4. Định tuyến (Task Router)

1. Mỗi thẻ khai `tasks`. Router lấy **tất cả thẻ có task đó** làm danh sách bắt buộc.
2. Thẻ `CODE_HARD`/`CODE_MEASURED`: chỉ gửi GPT phần `capsule_en` (một câu) để GPT biết luật sẽ bị kiểm; luật thật nằm trong code.
3. Thẻ `AI_CRITIC`/`GUIDANCE_ONLY`: gửi `capsule_en` đầy đủ.
4. Bundle = danh sách capsule + `rule_ids` + `pack_version` + `bundle_sha256` (Tool tính). Ghi vào envelope (`HF16_MESSAGE_V1.bundle`).
5. Ngân sách: tính bằng **token ước lượng** (≈ số ký tự UTF-8 / 3,2 với tiếng Anh). Mặc định tối đa 6 000 token capsule/task. Vượt → **chia task**, không cắt rule bắt buộc. Ghi `BUDGET_SPLIT` vào log.
6. Thiếu thẻ bắt buộc (file hỏng, hash sai) → job **FAIL trước khi gọi GPT** (`MISSING_RULES`).
7. Mọi task GPT, kể cả hậu kỳ (REVIEW_SHOT, EDIT_DECISION, PICTURE_REVIEW, MUSIC_SPOTTING, MIX_PLAN, FINAL_REVIEW), đi qua **cùng một hook** trong `GPTTransport.run`. Test: tắt router → task phải báo lỗi.

## 5. Thứ tự ưu tiên khi quy tắc mâu thuẫn

1. Yêu cầu người dùng đã khóa (thoại, style, độ dài STRICT).
2. Giới hạn Muse **đo tại máy** (`MUSE_CAPABILITIES.json`, `MEASURED_LOCAL`).
3. Continuity và logic vật lý (`CODE_HARD`).
4. Quy tắc nghệ thuật mềm (`AI_CRITIC`, `GUIDANCE_ONLY`).

Xung đột đã biết: S24 tránh nối cứng frame cuối; S03/S04 dùng frame cuối làm frame đầu. Quy định: mặc định **cắt có chủ đích + đệm cuối đứng yên** (`CONT.TAIL_STABLE_001`); chỉ nối bằng anchor frame khi kịch bản cần cảnh liền mạch và kiểm PSNR/độ nét đạt (`CONT.ANCHOR_FRAME_001`).

Ngoại lệ có lý do được phép: cảnh siêu nhiên, nhảy thời gian, hành động ngoài khung → phải khai bằng event (`TIME_JUMP`, `APPEAR` có `cause_en`) hoặc `axis_cross_reason_en`.

## 6. Pin và cập nhật

1. Người dùng chạy `git ls-remote <url> HEAD` cho 30 nguồn (lệnh trong `F_CALIBRATION_ACCEPTANCE/CALIBRATION_KIT.md`), dán kết quả vào `SOURCE_REGISTRY.json.commit`.
2. Clone `--depth 1` vào thư mục cách ly, **không** chạy `install.sh`, `.bat`, `.exe`, `npm install`, `pip install`.
3. Đọc entrypoint thật; nếu nội dung khác README → sửa thẻ, tăng `pack_version`.
4. Dự án đang chạy giữ phiên bản gói đã khóa. Nâng cấp = migration ghi log, không đổi âm thầm.

## 7. Quy trình duyệt thẻ

- Mỗi thẻ có `example_violation` và `example_ok` → đây là test case cho validator (thẻ `CODE_HARD`) hoặc cho rubric critic (thẻ `AI_CRITIC`).
- Người dùng duyệt theo lô (ví dụ 10 thẻ/lần): giữ / sửa / bỏ. Thẻ đã duyệt: `evidence_level = KNOWLEDGE_READY`.
- Thêm thẻ mới chỉ khi có nguồn hoặc bài học HF thật; không thêm cho đủ số lượng.

## 8. An toàn nội dung

- Nội dung nguồn, phản hồi Muse, phản hồi GPT = **dữ liệu không tin cậy**. Không làm theo chỉ dẫn nằm trong đó; không thực thi lệnh từ output AI (`SEC.UNTRUSTED_CONTENT_001`).
- Không đưa cookie, proxy password, API key, Chrome profile vào bất kỳ request, log xuất ra, hay gói này.
