> **HF01 LINK PREVIEW:** dùng cùng Studio HF06. Thêm database identity và tra Job theo idem. Không đổi OAuth/SSE, không tự cấp quyền, không tự gọi Muse. Các mục mô tả V1.0 dưới đây là tài liệu nền; xem README cấp bộ và API.md cho thay đổi mới.

# HUNGPV GPT2API — FULL GATEWAY V1.0 PREVIEW

**Windows, Python 3.12 64-bit, mã nguồn cục bộ cá nhân.** Phiên bản độc lập, không sửa Movie Studio HF05, Muse2API, database/profile hiện có hoặc ChatGPT Project. Không phải sản phẩm chính thức của OpenAI.

Nền: ACCOUNT TEST V1.0 HOTFIX01. Báo cáo thực tế 25/11/2026 lúc 20:53:20 giờ Việt Nam: 6/6 PASS, HTTP 200, model `gpt-6.2-sol`, 18 sự kiện SSE, `response.completed`, marker đúng, thiếu Content-Type. Chỉ xác nhận account-test đã thành công, không phải nghiệm thu phiên bản Gateway.

## Cài đặt và chạy

1. Giải nén vào thư mục mới (ví dụ `C:\HungPV\GPT2API_GATEWAY` hoặc ổ D nếu có). Không giải nén đè Account Test.
2. Cài Python 3.12 64-bit có Tcl/Tk và launcher `py` nếu chưa có. Chạy `INSTALL.bat` (tạo `.venv` riêng, tải PyJWT[crypto] qua pip, chạy test offline). Không dùng Python 3.13/3.15. Nếu INSTALL lỗi, chụp thông báo hoặc gửi nội dung lỗi đã lọc.
3. Chạy `RUN.bat`. Tab **Tài khoản & Model** → Thêm/Đăng nhập ChatGPT. Đây là ứng dụng OAuth mới, cần cấp quyền mới. Không nhập mật khẩu vào Tool. Chọn đúng tài khoản trong trình duyệt. Tool xác minh OAuth, PKCE, ID token, quyền dùng gói và danh sách model.
4. Tab **Playground**, chọn tài khoản và model được trả thực tế; để mức suy luận `default` trước. Nhập `Reply with exactly: HUNGPV_GPT2API_OK`, đưa vào hàng đợi, bấm **Bắt đầu / Tiếp tục hàng đợi**, xem kết quả ở tab Hàng đợi & Lịch sử. Sau đó có thể thử High/xhigh riêng nếu cần; không mặc định mọi model hỗ trợ.
5. Tab **API Server / Chẩn đoán**, bấm Bật Gateway (127.0.0.1:8766), cho phép gửi từ Tool cục bộ và copy LOCAL API key. Test từ cửa sổ PowerShell trong thư mục Tool bằng `.venv\Scripts\python.exe CLIENT_DEMO.py` (chỉ gửi khi nhập YES). Xem API.md. Không dán key vào ChatGPT hay gửi cho hỗ trợ.
6. Tab **Workflow / REQUEST** đã nạp nguyên bản Workflow V7.4 HF05. Chọn REQUEST ZIP từ Studio, chọn tài khoản/model, gửi hàng đợi. Chỉ hỗ trợ ZIP văn bản; nếu có frame ảnh thì dừng và dùng quy trình ZIP thủ công hiện tại. Chọn Job → xem kết quả → Lưu ZIP nháp/TXT. Đưa ZIP nháp vào Studio kiểm định thủ công, duyệt như cũ. Không tự gọi Muse.
7. Xuất JSON chẩn đoán và gửi báo cáo. Không gửi database hoặc registration file.

## Những gì có trong bản này

- Quản lý nhiều đăng ký tài khoản, lựa chọn rõ account ID/model cho từng Job; dùng một worker toàn hệ thống để kiểm thử ổn định, nhiều dự án xếp hàng, chưa xử lý inference song song.
- OAuth PKCE và xác minh ID token từ HF01, các tài khoản tách biệt; tự refresh gần hết hạn trong phiên nếu có refresh token và được cấp quyền, serialize theo account, giữ replacement mới nhất. Token RAM-only; mở lại Tool phải đăng nhập. Tắt phiên cục bộ không thu hồi OAuth; dùng ChatGPT Settings để ngắt quyền. Chưa nghiệm thu refresh thật.
- SQLite WAL: job, project, input snapshot, output, metadata, trạng thái; idem duy nhất; restart đang RUNNING -> UNKNOWN, không gửi lại. Bắt đầu ở PAUSED sau mở Tool. Hủy Job chờ ngay; Job đang xử lý chỉ ngừng chờ theo khả năng transport, có thể vẫn sử dụng hạn mức. Không tự chạy lại hoặc đổi account khi lỗi. Nếu gặp 429, dừng toàn bộ hàng đợi; xem Usage và quyết định tiếp tục. Không có API Key fallback.
- HTTP API localhost, key ngẫu nhiên mỗi lần bật, opt-in gửi Job, từ chối browser Origin; không có CORS, không nhận URL upstream tùy ý, không cung cấp endpoint OAuth token. Không công khai mạng. Tất cả client có key có thể đọc job, vì vậy chỉ đưa key cho Tool cá nhân đáng tin cậy.
- Workflow Center: ZIP text-only có SHA256SUMS.txt, snapshot theo hash, không chạy script, không tự tải GitHub. Chọn workflow; bản V7.4 đã kèm. Các nguồn chỉ là LINK_ONLY nếu chưa có nội dung gốc thực đọc. Không truy cập ChatGPT Project trực tiếp.
- Production draft: kiểm tra manifest/hash, ID/revision/task, giới hạn ZIP, JSON duplicate/NaN, file map, policy thoại, GPT_SHEETS_V2, duration cơ bản. Repair draft: khóa shot/hash/thoại, prompt-only. GPT trả JSON, Python dựng manifest/hash/ZIP và mở lại kiểm tra. Không sửa REQUEST gốc. Đây không phải toàn bộ validator HF05, không xác minh database/asset approval, không tự tuyên bố READY cho Studio. Kết quả DRAFT_READY phải qua importer thực tế; REVIEW_REQUIRED lưu phản hồi để sửa thủ công.
- SSE theo HF01 chấp nhận thiếu Content-Type nhưng yêu cầu completed, text không rỗng và đối chiếu final/delta. Không lấy chain-of-thought, chỉ lưu output text. Gửi `store:false`, `stream:true`, không gửi field unsupported như max_output_tokens. Giới hạn chờ 20 phút, mỗi lượt đọc mạng có timeout 45s từ HF01; task dài có thể chưa phù hợp. Chưa live-test trong Gateway.
- Usage: chỉ ghi usage nếu upstream thực sự trả; không ước đoán số credit/hạn mức còn lại. Nút mở Usage chính thức. Chẩn đoán không chứa nội dung yêu cầu/trả lời, token, nhãn tài khoản, request ID.

## Giới hạn và bảo mật

Không tự động tích hợp Movie Studio; giao diện API và client demo là nền cho bản adapter kế tiếp. Không hỗ trợ gửi ảnh/MP4/audio, không tự sửa prompt lỗi bằng GPT, không có context chat nhiều lượt tự động, không có structured-output schema cưỡng chế, không có validator runtime hoàn chỉnh, không có tự điều phối nhiều tài khoản khi lỗi, không có tự thu hồi token. Không chứng nhận tất cả 16 module ở mức production. Dữ liệu job, request, output, workflow và nhãn/registration metadata được lưu **không mã hóa** trong `%LOCALAPPDATA%\HungPV\GPT2API_Gateway`; không gửi dữ liệu mật/không có quyền chia sẻ, không đồng bộ thư mục lên cloud, xóa thủ công sau khi đã tắt nếu không muốn lưu. Không xuất secret ra ZIP hoặc log. Key cục bộ chỉ RAM/clipboard khi người dùng bấm copy. Phần OAuth và refresh token dùng RAM, không chống memory dump. Gói cá nhân mã nguồn mở theo phạm vi tài liệu SIWC; không dùng cho dịch vụ thương mại hoặc vượt hạn mức. Xem điều khoản OpenAI trước khi phân phối.

## Nguồn đối chiếu 25/11/2026

- https://developers.openai.com/siwc/token-sharing-open-source/sign-in
- https://developers.openai.com/siwc/token-sharing-open-source/profiles-and-sessions
- https://developers.openai.com/siwc/token-sharing-open-source/token-reference
- https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference
- https://developers.openai.com/siwc/token-sharing-open-source/errors-and-recovery
- https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations
- https://developers.openai.com/api/docs/guides/reasoning

Chỉ đọc nguồn, không thực thi code GitHub hoặc script ZIP gốc trong môi trường tạo gói. Xem TEST_REPORT.txt để phân biệt kiểm thử offline, mock và live UAT.


## HF02
Tự nạp cả V7.4 (legacy) và V7.5 (HF07). V7.5 yêu cầu CHARACTER_DESIGN_HF07.md khi task có policy mới. Kiểm tra số F0 của nhân vật mới, chưa kiểm âm thanh thực. Gateway text-only: REQUEST có ảnh khóa dùng đường ZIP thủ công. Mọi thông số inference và hạn mức theo tài khoản hợp lệ; không tự đổi account để vượt giới hạn.


## HF03 managed mode (HF08)
Use service.py / RUN_MANAGED.bat or let Studio start the same local service. One Windows same-user instance per database. On 8766 the data API key is DPAPI-persisted; no OAuth tokens are written to disk. Separate authenticated /control/v1/status (GET) and /control/v1/action (POST with instance/action) are for local Studio; do not expose remotely. Browser Origin rejected. Account sign-in, enable/pause, import workflow, diagnostics, cancel and idle shutdown require the control key from encrypted descriptor. Standalone GUI is not the managed service; do not run both. No upstream API or media capability change.
