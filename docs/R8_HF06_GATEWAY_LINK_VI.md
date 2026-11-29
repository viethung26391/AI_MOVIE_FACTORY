# R8 HF06 GATEWAY LINK PREVIEW

Dựa trên HF05, không xóa chức năng cũ. Panel GPT2API tại Dự án > Kịch bản GPT. Cùng giao thức schema 3.0 / workflow 7.0; V7.4 được pin theo SHA-256. Tự gửi REQUEST text-only, nhận DRAFT_READY, xác minh nguyên bản REQUEST/ID/revision/hash và chuyển qua importer HF05. Source lưu GPT2API thay vì CHATGPT_WEB; cả hai dùng cùng kiểm tra request_id/base_revision. Không bỏ qua validator. Không tự duyệt. Chỉ tự nhập/tạo Master nếu người dùng đã xác nhận. Gateway key chỉ RAM; một Job GPT được theo dõi tự động tại một thời điểm. Giữ ZIP thủ công.

Cần GPT2API V1.0 HF01 Link Preview vì thêm gateway_id và tra idem. Muse2API giữ bản đang dùng, không thay thế hoặc tự cài. Các giới hạn HF05 về Scene affinity, Smart Trim, QC nghệ thuật, actual-frame chain vẫn còn. Chưa chạy GUI, importer hoặc giao dịch API thật trên Windows. Xem tài liệu cấp bộ.
