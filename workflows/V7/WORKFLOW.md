# V7.3 — trình tự sản xuất Muse-only
1. Kiểm tra nhiệm vụ và nguồn theo START_HERE, PROJECT_INSTRUCTIONS và CONTRACT_V7.
2. Showrunner: logline, audience, genre, theme, premise, arcs, causal beats, conflict, stakes, payoff. Chọn ngôn ngữ điện ảnh thay người dùng. Dùng BASE_PRODUCTION cho công đoạn sản xuất, tuân thủ bảng thẩm quyền trong PROJECT_INSTRUCTIONS. Phim dài: quản lý state đầu/cuối, tri thức nhân vật, thời gian, địa điểm, đạo cụ, wardrobe, unresolved threads và series bible; đọc context/scenes và shots trước đó. Chỉ tạo tập/cụm cảnh tiếp theo chưa tồn tại; không ghi đè. Gói dưới giới hạn contract, nếu quá lớn chia theo tập/cụm cảnh. Không bịa lịch sử.
3. Biên kịch và biên tập thoại theo DIALOGUE_POLICY: mỗi lời nói phải phục vụ cảnh, mỗi giọng khác nhau. Lập ngân sách thoại theo DIALOGUE_POLICY trước khi viết, biên tập đối đáp có giá trị; kiểm min/max từng episode_id trong gói. Chốt nội dung câu thoại, sau đó mới chia Shot theo khả năng Muse; không cắt câu quan trọng chỉ để vừa thời lượng. Ưu tiên 1 người nói/Shot. Người nghe phản ứng tự nhiên; Shot đảo góc, room tone, cutaway có chủ đích; không ép mọi Shot nói.
4. Art và tài nguyên: dùng BASE_PRODUCTION và SHARED_ASSET_REUSE. Tạo logical slot/job theo BASE_CONTRACT_3; không tạo ảnh bằng GPT.
5. Director: mỗi Shot có mục đích, blocking, camera, focus, ánh sáng, action beat, speech beat, continuity in/out. Cắt theo nhịp câu; phân biệt nối chuyển động, shot/reverse shot, chuyển thời gian/địa điểm. J/L cuts, audio bridge, first/last frame là kế hoạch khi phù hợp; adapter chưa tự nối frame thực. Prompt English rõ ràng + lời thoại nguyên văn ngôn ngữ đã chọn; không nhồi mô tả. Khóa thoại được Tool kiểm tra và thêm chỉ thị khi gửi.
6. Audio và hậu kỳ: theo DIALOGUE_POLICY và BASE_PRODUCTION; không lập job TTS. Nếu AFF không thoại theo REQUEST, ghi voiceover CapCut riêng.
7. Social/AFF: hook phù hợp khán giả, demo, lợi ích có căn cứ, CTA, disclosure; ưu tiên tự nhiên, đừng tạo fake testimonial hoặc claim. Video ngắn có payoff và vùng an toàn. Không cam kết viral. Thiếu fact/ảnh sản phẩm cần báo. Có thể đề xuất biến thể hook, không tự tạo hàng loạt.
8. Review chất lượng và runtime NOT_RUN theo BASE_PRODUCTION, kiểm tra theo VALIDATION_CHECKLIST; sửa Shot qua REPAIR.
9. Trả gói dữ liệu đúng CONTRACT_V7. Chỉ Muse sau import và duyệt. Không tạo hình ảnh, video, âm thanh bằng GPT.


HF05 bổ sung Scene-first, anti-closure, pacing và kế hoạch điểm cắt tại AUTO_CINEMA_HF05.md. Chỉ lập kế hoạch liên tục theo khả năng adapter đã xác minh. GPT viết cả Prompt bảng Master khi REQUEST có GPT_SHEETS_V2.


## V7.5 / HF07 Character Planning Preview
Đọc CHARACTER_DESIGN_HF07.md; chỉ áp dụng policy CHARACTER_DESIGN_PLAN_V1 khi REQUEST có khai báo. Giữ schema/runtime/repair và mọi quy định V7.4. Đây là planning metadata; chưa có Wardrobe Master/Voice Master độc lập hay khóa F0 thực tế. GPT2API local là transport tùy chọn (text-only); validator Studio bắt buộc, không tự phê duyệt.
