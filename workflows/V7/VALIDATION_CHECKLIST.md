# PRE-FLIGHT V7.3 — schema 3.0 / workflow 7.0 (không đổi protocol)
1. Kiểm tra manifest REQUEST và toàn bộ SHA-256/bytes. Sao chép project_id, request_id, task_type, base_revision, dialogue_policy chính xác. Không tự tạo request ID.
2. Tất cả episode_id phải khớp `^S[0-9]{2}E[0-9]{2}$`, ví dụ S01E01. Chỉ dùng đúng tập mới/được yêu cầu. Không dùng EP01.
3. Duy nhất key entity toàn gói, dialogue_id, asset_key, job_key. Mọi owner/scene/speaker/reference có thật; sử dụng đúng existing_id và đối chiếu hai inventory theo SHARED_ASSET_REUSE. Mỗi slot mới đúng một job, DAG không chu trình, first keyframe đứng đầu refs video. Mỗi shot chỉ một người nói, lời thoại nằm nguyên văn trong prompt. Không bịa giọng hoặc phê duyệt Muse.
4. Tổng số giây shot = số giây scene, shot 5/6/8/10. Đủ voice profile, dialogue review, timing dự kiến. Không gán start_ms/end_ms như đã nghiệm thu. Phụ đề VI/EN đúng nghĩa. Chạy Python tự viết để tính TEXT_BUDGET_V1 theo đúng công thức và tokenizer tại DIALOGUE_POLICY, kiểm từng episode_id và biên tập lại nếu không đạt. Ghi số giây/thời lượng và hai tỷ lệ dự kiến/khai báo trong audio_plan.md; không giả số đo ASR. Kiểm tra lại sau mọi chỉnh sửa.
5. Các file bắt buộc theo BASE_CONTRACT_3 và CONTRACT_V7. assets=[] (không AI media ngoài Muse). Không đường dẫn tuyệt đối, bí mật, script thực thi trong RESULT.
6. Bắt buộc chạy Python kiểm tra do chính ChatGPT viết theo PROJECT_INSTRUCTIONS trước khi ZIP: `assert all(re.fullmatch(r'S[0-9]{2}E[0-9]{2}',s['episode_id']) for s in result['scenes'])`; `assert all(sum(x['estimated_seconds'] for x in result['shots'] if x['scene_key']==s['key'])==s['estimated_seconds'] for s in result['scenes'])`. Sau khi đóng gói mở lại ZIP, kiểm tra mỗi file bằng `hashlib.sha256(z.read(entry['path'])).hexdigest() == entry['sha256']`, len bytes khớp, tập tên file đúng. Kiểm tra thêm các quy tắc referential, dialogue, readiness từ contract; hai assert không thay thế validator đầy đủ của Studio.
7. Giao gói thực có thể tải. Nếu thiếu dữ liệu, báo INCOMPLETE không nhập sản xuất; nếu không thể kiểm tra/tạo file, báo rõ, không đánh dấu READY giả. Canvas do Tool sinh từ DB, GPT không phải gán tọa độ hay tự nối dây.
8. Nếu Studio báo trùng request_id sau khi bản cũ đã STAGED: dùng chức năng sửa Episode khi áp dụng bản nháp cũ đối với EP01 dự án mới; không tự tạo ID mới hoặc thay đổi base_revision. Các lỗi khác cần gói request mới hoặc quy trình sửa chính thức.
9. Skills: đối chiếu trạng thái và file thực đọc theo CONTRACT_V7.

Kiểm art: prompt Master gốc là ảnh neo rõ mặt/hình thể hoặc địa điểm ổn định; prompt keyframe là ảnh điện ảnh một khung. Không khai báo slot pro_* hoặc ID bảng phụ vào result; Tool quản lý chúng local. Đối chiếu nguồn Skill theo CONTRACT_V7.


HF05: nếu GPT_SHEETS_V2, đối chiếu đúng 2 keys/owner, prompt 1–5000, negative <=1000, tỷ lệ hợp lệ, không có role/slot/job pro_* trong ZIP; kiểm tra cả owner tái sử dụng. Đối chiếu Scene first và anti-closure vào prompt, trạng thái đầu/cuối, âm thanh. Không khai QC media đã chạy hoặc trim thực.


## V7.5 / HF07 Character Planning Preview
Đọc CHARACTER_DESIGN_HF07.md; chỉ áp dụng policy CHARACTER_DESIGN_PLAN_V1 khi REQUEST có khai báo. Giữ schema/runtime/repair và mọi quy định V7.4. Đây là planning metadata; chưa có Wardrobe Master/Voice Master độc lập hay khóa F0 thực tế. GPT2API local là transport tùy chọn (text-only); validator Studio bắt buộc, không tự phê duyệt.
