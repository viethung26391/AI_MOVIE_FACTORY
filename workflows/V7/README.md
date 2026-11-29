# V7.3 CONSOLIDATED — COMPATIBILITY GUIDE
Giải nén, thay PROJECT_INSTRUCTIONS.md trong Instructions của ChatGPT Project, xóa Sources Workflow V7 cũ và tải tài liệu .md/.json mới; SHA256SUMS.txt chỉ kiểm tra file. Đồng bộ Tool workflows/V7 bằng R8 HF01 source update; không nhập lại REQUEST đã STAGED/APPLIED. Giao thức giữ nguyên theo bảng PROJECT_INSTRUCTIONS.
Xuất REQUEST.ZIP mới từ Studio, upload vào Project. Cài đặt Studio có tải tài liệu GitHub theo commit/license; metadata và đường dẫn xem CONTRACT_V7. Registry chưa được xác minh đầy đủ từng entrypoint/commit/license; không tuyên bố mọi Skill đã đọc.
Canvas sinh từ DB. Runtime Preview: ASR word timestamps, SRT nháp, normalize/concat, sửa prompt Shot qua ZIP. Chưa hỗ trợ Product Lock, AFF_PACKAGE riêng, TTS, voice lock thực, auto lip-sync, timeline J/L nâng cao; AFF tương thích xem BASE_PRODUCTION. Không cần đổi schema, Python hay gateway.
Nếu bản cũ đã STAGED EP01 ở dự án mới, dùng quy trình sửa Episode khi áp dụng đề xuất cũ theo VALIDATION_CHECKLIST. Không nhập trùng request_id. Windows/Muse thật cần nghiệm thu.

HF04: Tab Dự án → CẤU HÌNH THOẠI — MIN/MAX %, áp dụng cho REQUEST mới; đổi cấu hình làm tăng revision. THỐNG KÊ THOẠI THEO TẬP / CẢNH phân biệt lượng lời dự kiến, timecode khai báo và ASR ước tính từ video đã QC. Quy tắc tại DIALOGUE_POLICY. Không sửa tự động thoại/video cũ.

R8 HF01: TẠO MASTER → DUYỆT ảnh gốc → TẠO MASTER để bổ sung các bảng còn thiếu → DUYỆT bảng → TẠO FULL FILM → DUYỆT PHIM. Bảng nhiều góc là tài nguyên tham chiếu; không đảm bảo Muse giữ đúng hình học/nhận dạng nếu chưa xem ảnh. Auto pool gửi song song theo giới hạn gateway; chưa xác nhận phân phối 1 job/tài khoản thật. Tải lại Skill từ Cài đặt để bổ sung cache, không cài hay chạy code repo.

HF02: V7.3.1 là phần bổ sung tài liệu Production Control. Giữ các file cũ, thêm PRODUCTION_CONTROL.md; đồng bộ Project với bản tài liệu này. Không đổi schema 3.0 hay workflow_version 7.0.


## Bổ sung V7.3.2
Đọc `PRODUCTION_RELIABILITY.md` trước khi xử lý REQUEST hoặc IMPORT_REPORT. Giữ nguyên contract runtime 7.0/schema 3.0 và các quy định cũ.


HF05 / V7.4 Preview: đồng bộ `AUTO_CINEMA_HF05.md` và PROJECT_INSTRUCTIONS mới với Studio HF05. Không GPT2API. Request mới GPT_SHEETS_V2 bắt buộc prompt phụ từ GPT; request cũ chạy thủ công. Chưa nghiệm thu Windows/Muse; không coi bản dựng nháp phối nhạc là final duyệt.


## V7.5 / HF07 Character Planning Preview
Đọc CHARACTER_DESIGN_HF07.md; chỉ áp dụng policy CHARACTER_DESIGN_PLAN_V1 khi REQUEST có khai báo. Giữ schema/runtime/repair và mọi quy định V7.4. Đây là planning metadata; chưa có Wardrobe Master/Voice Master độc lập hay khóa F0 thực tế. GPT2API local là transport tùy chọn (text-only); validator Studio bắt buộc, không tự phê duyệt.
