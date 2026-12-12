# Thông tin nhóm

Chỉ điền file này nếu **làm nhóm (2–3 người)**. Làm cá nhân thì không cần điền.

Tên nhóm: Phoenix
Lớp (L3A / L3B): L3B

## Thành viên

| STT | Họ tên | MSSV | Vai trò | Phần việc chính |
| --- | --- | --- | --- | --- |
| 1 | Lê Nguyễn Anh Khôi | 2A202603755 | Trưởng nhóm | Bài nâng cao E (Speech-to-speech Realtime), đánh giá giọng nói E2E (CP5), hoàn thiện `docs/EVALUATION.md`, `ARCHITECTURE.md` (mục 5–6), `report/README.md`, video demo và kiểm tra nộp bài |
| 2 | Lê Nguyễn Anh Nhân | 2A202603838 | Thành viên | Bài nâng cao C, D, B, A (đo latency, idle timeout, tool lịch học vụ, embedding retrieval), thí nghiệm tuning (CP4), `ARCHITECTURE.md` (mục 1–4) |
| 3 | Đinh Phúc Diên | 2A202603876 | Thành viên | Chạy baseline (CP1), xây dựng domain Trợ lý Học vụ Phoenix với `knowledge/faq.md` (CP2), bộ đánh giá `eval/questions.json` và tối ưu retrieval đạt 100% (CP3), cập nhật `TEAM.md` và `README.md` |

## Phần cá nhân

Mỗi thành viên tạo một mục riêng, đổi tiêu đề `HoVaTen-MSSV` thành họ tên không dấu và MSSV của
mình, rồi tự viết.

## DinhPhucDien-2A202603876

- Phần việc đã làm: Thực hiện CP1 (kiểm tra môi trường online bằng `voice-agent check --online`, chạy 3 phiên baseline qua WebRTC trên trình duyệt và ghi nhận các vấn đề thực tế về STT đa ngôn ngữ, độ trễ và encoding Windows PowerShell), thực hiện CP2 (xây dựng bộ tri thức `knowledge/faq.md` gồm 20 mục quy chế học vụ và hỗ trợ sinh viên Đại học Phoenix viết ngắn gọn theo văn nói cho TTS), thực hiện CP3 (soạn `eval/questions.json` gồm 20 câu hỏi với 15 câu diễn đạt khác heading và 5 câu ngoài phạm vi, kiểm thử và tối ưu retrieval đạt 100% với biên an toàn rõ rệt so với ngưỡng `KB_MIN_SCORE=0.2`), khởi tạo khung `TEAM.md` và bổ sung mô tả domain vào `README.md`.
- Commit / file chính: Nhánh `feat/dien-cp1-cp2-cp3-kb-eval` — `knowledge/faq.md`, `eval/questions.json`, `TEAM.md`, `README.md`.
- Điều học được: Hiểu rõ luồng hoạt động thực tế của pipeline VAD → STT → LLM (+tool `search_knowledge`) → TTS qua log TTFB của Pipecat; thấy trực tiếp việc `gpt-4o-mini-transcribe` dễ nghe nhầm thuật ngữ tiếng Anh trộn tiếng Việt và sinh ký tự ngoại lai khi có tạp âm; nắm cơ chế chuẩn hoá bỏ dấu, lọc stopword và tính điểm IDF unigram/bigram trong `knowledge.py` — đặc biệt tình huống cụm "đặt tại phòng" bị lọc stopword "tại" thành bigram "dat phong" gây khớp nhầm câu ngoài phạm vi về đặt phòng thư viện, từ đó biết cách viết heading và nội dung chuẩn văn nói để tránh false positive.

## LeNguyenAnhNhan-2A202603838

- Phần việc đã làm: *(Đang thực hiện ở Giai đoạn 2 — nhánh `feat/nhan-bonus-abcd-cp4-tuning`)*
- Commit / file chính: *(Cập nhật khi hoàn tất Giai đoạn 2)*
- Điều học được: *(Cập nhật khi hoàn tất Giai đoạn 2)*

## LeNguyenAnhKhoi-2A202603755

- Phần việc đã làm: *(Đang thực hiện ở Giai đoạn 3 — nhánh `feat/khoi-bonus-e-cp5-submission`)*
- Commit / file chính: *(Cập nhật khi hoàn tất Giai đoạn 3)*
- Điều học được: *(Cập nhật khi hoàn tất Giai đoạn 3)*
