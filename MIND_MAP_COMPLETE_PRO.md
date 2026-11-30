# 🎬 AI MOVIE FACTORY — MIND MAP TOÀN DỰ ÁN

**30/11/2026 · 0/6 đợt bàn giao hoàn chỉnh · Đang làm CP07.**

🟢 Đã chạy thật hoặc xác minh kỹ thuật đúng phạm vi ghi rõ · 🟡 Có nền tảng/mã/test, chưa nghiệm thu toàn chức năng · 🔴 Điểm nghẽn · ⚪ Còn thiếu/chưa xác minh · 🔵 Giao diện do chat riêng xử lý.

**Không dùng màu xanh để suy diễn cả nhánh đã hoàn thành.** 55/55 test Windows không chứng minh đã làm xong phim. Không có số % hoàn thành đáng tin cậy. Nhánh UI chưa được kiểm tra trực tiếp.

## Mind map tổng quan

```mermaid
mindmap
  root((AI MOVIE FACTORY COMPLETE PRO))
    01 Nhập nội dung và biên kịch
      🟢 Research và tải thử tài liệu
      🔴 Tự nhận kịch bản
      🟡 Duyệt và import
      ⚪ Video to Movie
    02 Bộ não AI và Skill
      🟢 GPT2API và Muse2API
      🟡 9 chế độ AI
      🟡 Reasoning và Skill
      🟡 API Pool và quota
    03 Master và đạo diễn
      🟡 Master tài nguyên
      🟡 Scene và Shot
      🟡 Thoại và continuity
    04 Sản xuất tự động
      🟢 Phục hồi proxy trước gửi
      🟡 10 Muse và Scene Pool
      🟡 Tạo footage và Take
      ⚪ Phim 30 giây A–Z
    05 QC và hậu kỳ
      🟡 Double QC và Retake
      🟡 Smart Cut và Editor
      🟡 Nhạc thoại phụ đề
      ⚪ Upscale và MP4 nghiệm thu
    06 Phim dài tập
      🟡 Series Memory
      🟡 Lịch và continuity
      ⚪ Nghiệm thu 80 tập
    07 Telegram
      🟡 Kết nối nhận gửi file
      🟡 Đọc dự án và kịch bản
      ⚪ Ra lệnh và import
      ⚪ Gửi phim và Mini App
    08 Giao diện
      🟡 Studio và Live Monitor
      🔵 UI mới chat riêng
    09 Hệ thống và phát hành
      🟢 Windows 55 test PASS
      🟡 Backup và rollback
      ⚪ Đối chiếu V7 và iMuse
      ⚪ FINAL RELEASE
```

## Chi tiết từng nhánh — bấm mở để xem toàn bộ

<details>
<summary><b>01. Nhập nội dung & biên kịch</b></summary>

| Trạng thái | Chức năng | Đã làm / còn phải làm |
|---|---|---|
| 🟢 | Nhập ý tưởng và Muse nghiên cứu | Đã chạy research JSON thật; đã có bản thảo Muse. |
| 🟢 | Tải thử tài liệu JSON và Markdown | Probe file thật đã đạt; không đồng nghĩa đã nhận mọi kịch bản dài. |
| 🔴 | Tự nhận kịch bản hoàn chỉnh | Còn vướng vòng đời phản hồi; xác minh tài liệu đến muộn độc lập, không biến REFUSED thành PASS. |
| 🟡 | Chuyển kịch bản vào dự án | Có mapping, compiler V8.6 và kiểm thử; cần nghiệm thu tự động chuyển bản thảo hợp lệ vào duyệt/import. |
| 🟡 | Screenplay Studio / Script Doctor | Có nền tảng; còn nghiệm thu phản biện, sửa, version, khóa nội dung, duyệt. |
| ⚪ | Creative Input nâng cao / Video to Movie | Phân loại tài liệu, ảnh/video/audio tham chiếu, nghiên cứu nguồn và tái dựng sáng tạo có quyền sử dụng; chưa hoàn chỉnh. |

</details>

<details>
<summary><b>02. Bộ não AI & Skill</b></summary>

| Trạng thái | Chức năng | Đã làm / còn phải làm |
|---|---|---|
| 🟢 | GPT2API, Muse2API | Kết nối đã xác minh trong các thử nghiệm trước. |
| 🟡 | 9 chế độ AI | Có policy/router; chưa nghiệm thu đầy đủ từng mode. MUSE ONLY; GPT+MUSE; CLAUDE+MUSE; GEMINI+MUSE; CLAUDE+GEMINI+MUSE; CLAUDE+GPT+MUSE; GEMINI+GPT+MUSE; FULL MULTI-AI; AUTO SMART PRO. |
| 🟡 | Smart Reasoning | Có model registry/router; LOW kỹ thuật, MEDIUM chuyên môn thường, HIGH sáng tạo; GPT chính, không fallback âm thầm. |
| 🟡 | Skill Library tự thích nghi | Có capsule, adaptive intelligence, thể loại; còn nghiệm thu tự tối ưu khi thêm skill, context dài. |
| 🟡 | Nhiều API Key / quota / failover | Có pool, vault, health và test; cần nghiệm thu thật theo API khả dụng. Gemini chỉ text; Claude/Codex không là phụ thuộc bắt buộc. |
| 🟡 | Nghiên cứu và kiểm định sự kiện | Research thật đã chạy; cần nghiệm thu fact audit xuyên suốt. Tool là trung gian duy nhất giữa AI. |

</details>

<details>
<summary><b>03. Master & đạo diễn</b></summary>

| Trạng thái | Chức năng | Đã làm / còn phải làm |
|---|---|---|
| 🟡 | Master nhân vật, bối cảnh, đạo cụ, giọng | Có nền tảng, cần nghiệm thu đồng nhất asset và tham chiếu thật. |
| 🟡 | Scene / Shot Direction | Có validator và luồng chỉ đạo; cần nghiệm thu nghệ thuật do AI quyết, Tool kiểm kỹ thuật, không tự đổi ý nghĩa. |
| 🟡 | Thoại, diễn xuất, góc quay, thời lượng linh hoạt | Không ép tỷ lệ thoại; multi-speaker theo năng lực thực; duration buffer và kiểm định continuity. |
| 🟡 | Đồng nhất nhân vật & continuity | Có dữ liệu/skill; cần chứng minh trên footage nhiều Scene. |

</details>

<details>
<summary><b>04. Sản xuất tự động</b></summary>

| Trạng thái | Chức năng | Đã làm / còn phải làm |
|---|---|---|
| 🟢 | Chuyển Muse khi lỗi proxy trước gửi | Đã chạy thật trong trường hợp retry được xác minh, không áp dụng cho REFUSED/UNKNOWN. |
| 🟡 | Quản lý 10 Muse | Có account pool/lock; cần nghiệm thu đồng thời, health, hiển thị account đang hoạt động. |
| 🟡 | Phân công theo Scene | N Muse hoạt động → N Scene khả thi, có thể xuyên tập; giữ dependency, không trùng. |
| 🟡 | Tạo hình / video / Take | Có pipeline; cần chạy thật liên tục từ Master đến footage. |
| 🟡 | Tự động vận hành và phục hồi | Checkpoint, retry có điều kiện, safe stop/resume; cần nghiệm thu không hỏi giữa chừng khi đủ quyền, không giả PASS. |
| ⚪ | Phim đầu tiên 30 giây A–Z | Chưa nghiệm thu hoàn chỉnh từ ý tưởng đến MP4. |

</details>

<details>
<summary><b>05. QC & hậu kỳ</b></summary>

| Trạng thái | Chức năng | Đã làm / còn phải làm |
|---|---|---|
| 🟡 | Double Check QC | Có nền tảng Local + Muse; Check1 PASS bỏ Check2 theo tiêu chí, FAIL/UNCERTAIN kiểm tiếp; NOTE theo Shot/timecode. |
| 🟡 | Auto Retake / Best Take | Có thành phần; cần AI chọn take tốt nhất và phục hồi có giới hạn. |
| 🟡 | CP06 Smart Evidence Cut | Đã PASS kiểm thử offline; cần chạy footage thật, Muse quyết EDL script-first, bảo vệ thoại. |
| 🟡 | Giọng, ASR, lipsync, âm thanh | Có thành phần; cần kiểm định thực tế, không block vô lý vì ASR mâu thuẫn. |
| 🟡 | Nhạc và mix FFmpeg | Có nền tảng; Muse nhạc WAV/MP3, spotting, quyền sử dụng, mix. |
| 🟡 | Phụ đề Việt / Anh | Có thành phần; đồng bộ theo âm thanh thực, SRT/VTT và burn-in tùy chọn. |
| ⚪ | Upscale PRO | Chưa nghiệm thu; phù hợp GTX1060, bảo toàn nguồn. |
| ⚪ | Xuất phim cuối, QC report | Chưa nghiệm thu MP4 A–Z, phân biệt preview và release. |

</details>

<details>
<summary><b>06. Phim dài tập</b></summary>

| Trạng thái | Chức năng | Đã làm / còn phải làm |
|---|---|---|
| 🟡 | Series Memory 80 tập × 1 phút | Có nền tảng và kiểm thử; chưa nghiệm thu toàn series. |
| 🟡 | Nhớ nhân vật, sự kiện, continuity xuyên tập | Phân vùng memory, context, scene binding và phục hồi. |
| 🟡 | Lịch và hàng đợi nhiều dự án | Có thành phần; nghiệm thu ưu tiên, phụ thuộc, tài nguyên, không trùng. |
| ⚪ | Sản xuất, xuất và giao đủ tập | Chưa nghiệm thu thực tế 80 tập. |

</details>

<details>
<summary><b>07. Telegram Local Bot API</b></summary>

| Trạng thái | Chức năng | Đã làm / còn phải làm |
|---|---|---|
| 🟡 | Kết nối Bot / quyền truy cập / hàng đợi | Đã code và test Windows trong suite 55 PASS; chưa kết nối Bot thật. |
| 🟡 | Xem dự án, tiến độ, kịch bản | Đã code, test; đọc SQLite chỉ đọc, không giả live heartbeat. |
| 🟡 | Nhận file gốc và SHA-256 | Đã code, test; kho chờ import, giới hạn do Tool đặt 2 GB. |
| 🟡 | Gửi file kịch bản Markdown | Đã code, test; chưa gửi Bot thật. |
| ⚪ | Ra lệnh tự nhiên / voice / tạo phim / pause / resume | Chưa tích hợp Command Router nghiệp vụ. |
| ⚪ | Tự phân loại và import đúng dự án | Chưa hoàn chỉnh; kiểm định ZIP và cổng import. |
| ⚪ | Điều hành Series, QC, retake, editor, lịch | Chưa hoàn chỉnh. |
| ⚪ | Gửi phim gốc / preview / phụ đề / báo cáo / log | Chưa hoàn chỉnh. |
| ⚪ | Trợ lý điều hành và Mini App backend | Chưa hoàn chỉnh; HTTPS, auth, phân quyền. |

</details>

<details>
<summary><b>08. Giao diện & theo dõi</b></summary>

| Trạng thái | Chức năng | Đã làm / còn phải làm |
|---|---|---|
| 🟡 | Studio cũ và Live Monitor | Có GUI/monitor, một số test; chưa xác nhận GUI bản cập nhật mới từ log. |
| 🔵 | Giao diện mới 10 Tab | Chat riêng xử lý; chưa xác minh bản tích hợp. |
| 🔵 | Screenplay, Master, Cinema Editor, sơ đồ Film → Scene → Shot → Take | Chat riêng thiết kế; Engine cung cấp dữ liệu và API nghiệp vụ. |
| 🟡 | Theo dõi tất cả AI và 10 Muse | Có monitor cục bộ; còn heartbeat, account mapping, trạng thái lỗi/tiến độ thật. |
| 🔵 | Telegram Mini App UI | Chat riêng; backend còn phải xây dựng. |

</details>

<details>
<summary><b>09. Hệ thống & phát hành</b></summary>

| Trạng thái | Chức năng | Đã làm / còn phải làm |
|---|---|---|
| 🟢 | Baseline Windows / GitHub | 7c0aff6: 55/55 PASS 10,71 giây, checkout xác minh thành công; trước đó 7aeb2cd: 133 PASS. |
| 🟡 | Backup, rollback, update một lần | Có nền tảng, cần nghiệm thu bản cuối; giữ dữ liệu, SHA-256, Python 3.12 x64, không force push. |
| 🟡 | Bảo mật / log / chẩn đoán | Có nền tảng; không lộ key, token, cookie; kiểm tra quyền, audit, recovery. |
| ⚪ | Đối chiếu iMuse / Muse V7 | Chưa nghiệm thu đủ chức năng và trải nghiệm thực tế. |
| ⚪ | FINAL RC và bộ cài chính thức | Chưa phát hành; cần phim thật, kiểm thử, tài liệu, rollback. |

</details>

## Thực tế trong đợt phát triển mới nhất

- Đã code và kiểm thử Windows: hồ sơ bản thảo bổ sung chờ duyệt; Telegram inbox/outbox, truy vấn dự án, nhận file, gửi kịch bản.
- Chưa xử lý xong: Muse → nhận kịch bản hợp lệ → duyệt/import → tạo Master → quay → MP4. Không có thêm công đoạn sản xuất hoàn chỉnh đã nghiệm thu.
- Ưu tiên trước mắt: nhận kịch bản và chạy phim 30 giây hoàn chỉnh; Telegram nâng cao tạm hoãn, UI chat riêng.
- Bản đồ chỉ là hồ sơ theo dõi, không thay đổi mã nghiệp vụ.

[Trang tiến độ đơn giản](ROADMAP_COMPLETE_PRO.md) · [Chi tiết kỹ thuật và bằng chứng](ROADMAP_COMPLETE_PRO_TECHNICAL.md)

Cập nhật đồng bộ các bản đồ khi có commit hoặc bằng chứng kiểm thử mới; không đánh dấu hoàn thành dựa vào số lượng commit.
