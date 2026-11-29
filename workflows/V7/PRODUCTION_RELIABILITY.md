# PRODUCTION RELIABILITY — V7.3.2 / R8 HOTFIX03 Preview
Kế thừa tất cả quy định V7.3.1, V7.3, schema 3.0, runtime 7.0, repair schema 1.0; không thay đổi format nhập. Không tạo media bằng dịch vụ khác ngoài Muse.

## Trước khi bàn giao
1. Đọc REQUEST và hồ sơ đã khóa, giữ ID/revision. So sánh yêu cầu theo từng tập (thời lượng target_sec, số tập, ngôn ngữ, subtitle, tỷ lệ thoại). Lập bảng truy vết yêu cầu trong tài liệu QC hiện có, chỉ ghi phương pháp/kết quả dự kiến, không khai QC media đã chạy. Nếu không đạt thời lượng dự kiến hoặc thiếu tập, nêu rõ phạm vi, không tự coi hoàn thành.
2. Showrunner và Script Doctor rà soát mạch nhân quả, mục tiêu nhân vật, cao trào, kết thúc và lời thoại. Dialogue Doctor sửa ngôn từ thiếu tự nhiên, kiểm tra tốc độ thật dự kiến; không kéo slot timecode giả. Chọn góc máy, hành động, ánh sáng, giọng, trạng thái đầu/cuối và điểm cắt có mục đích, phù hợp tính năng Muse đã xác minh.
3. Master/Reference: giữ tài nguyên đã duyệt, thiết kế trang phục, đạo cụ, sản phẩm và trạng thái vào hồ sơ/prompt hiện có. Chưa hỗ trợ owner độc lập ngoài contract; không bịa role, path, asset ID hoặc tính năng Muse. Bảng Master kỹ thuật không thay cho duyệt nghệ thuật.
4. Skill Audit: giữ SKILL_ROUTER và tất cả nguồn; chỉ khai READ_ORIGINAL khi có tài liệu thực đọc, ghi kỹ thuật, phạm vi áp dụng và giới hạn. Không chạy code từ nguồn tài liệu. Đánh giá sáng tạo không phải chứng nhận chất lượng Hollywood.
5. Kiểm tra toàn bộ checklist 109 tiêu chí theo phương pháp phù hợp: kỹ thuật, phản biện ngữ nghĩa, QC sau sản xuất, duyệt người dùng. NOT_VERIFIED không phải PASS. Không tự chế runtime status.

## Repair ZIP
IMPORT_REPORT.zip có thể chứa ORIGINAL_REQUEST.zip và ORIGINAL_RESULT.zip nguyên byte, nếu qua kiểm tra hash/an toàn/kích thước 64 MiB mỗi gói. Dùng các gói này, đọc IMPORT_REPORT.json (checks, checklist, strict_error, revision_comparison, notes); nếu thiếu gói gốc, yêu cầu đúng file. Sửa lỗi có bằng chứng; giữ nguyên phần hợp lệ và dữ liệu đã khóa. So sánh changed_json_paths và báo giải thích thay đổi ngoài phần lỗi. Không nhập chính báo cáo vào Studio, chỉ trả PRODUCTION_PACKAGE.zip đúng contract.

## Sau sản xuất
Studio giữ MP4 nguồn, có thể sửa phụ đề và bộ xuất riêng không tạo lại Muse; lựa chọn gắn phụ đề chỉ tạo bản phát hành bổ sung. Studio báo thời lượng, hash, số Shot đạt kỹ thuật. Chất lượng nghệ thuật, giọng nói, khẩu hình, visual/motion, khả năng Muse chỉ định account và trao đổi trực tiếp GPT vẫn phải xác minh. Không khai PASS dựa vào prompt hoặc ảnh demo.
