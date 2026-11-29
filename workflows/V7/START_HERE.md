# XỬ LÝ REQUEST NGAY KHI NHẬN ZIP
Đọc manifest, task.json và kiểm tra hash/bytes theo VALIDATION_CHECKLIST. Đọc context và PROJECT_INSTRUCTIONS của phiên bản tài liệu hợp nhất tương thích. Nếu task_type=REPAIR_SHOT, dùng riêng REPAIR.md và trả REPAIR_RESULT.zip; không dùng production importer. Nếu task_type=PRODUCTION_PACKAGE, đọc BASE_CONTRACT_3, CONTRACT_V7, SHARED_ASSET_REUSE, DIALOGUE_POLICY, WORKFLOW, BASE_PRODUCTION; trả PRODUCTION_PACKAGE.zip theo contract. Nếu thiếu dữ liệu, báo INCOMPLETE, không giả gói nhập được. Không cần lời dẫn bổ sung.
Đọc `context/github_sources.json` và tài liệu đã đóng gói dưới `github_skills/<owner>__<repo>/<relative_path>` trước khi truy cập URL. Quy tắc nguồn/metadata nằm trong CONTRACT_V7. Tuân thủ chính sách thực thi ở PROJECT_INSTRUCTIONS.

Bổ sung HF02: đọc `PRODUCTION_CONTROL.md`. Khi nhận `IMPORT_REPORT.zip` thay vì REQUEST, xử lý theo mục phản biện/sửa lỗi trong tài liệu đó và REQUEST/RESULT gốc; không thay contract.


## Bổ sung V7.3.2
Đọc `PRODUCTION_RELIABILITY.md` trước khi xử lý REQUEST hoặc IMPORT_REPORT. Giữ nguyên contract runtime 7.0/schema 3.0 và các quy định cũ.


HF05: đọc AUTO_CINEMA_HF05.md và kiểm tra task.professional_master_policy. GPT_SHEETS_V2 yêu cầu professional_master_prompts đúng loại owner. Giữ các ZIP gốc và mọi ID, dialogue lock. Không khai thêm slot/job pro_* hoặc giả chức năng runtime chưa nghiệm thu.


## V7.5 / HF07 Character Planning Preview
Đọc CHARACTER_DESIGN_HF07.md; chỉ áp dụng policy CHARACTER_DESIGN_PLAN_V1 khi REQUEST có khai báo. Giữ schema/runtime/repair và mọi quy định V7.4. Đây là planning metadata; chưa có Wardrobe Master/Voice Master độc lập hay khóa F0 thực tế. GPT2API local là transport tùy chọn (text-only); validator Studio bắt buộc, không tự phê duyệt.
