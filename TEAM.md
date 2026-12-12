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

- Phần việc đã làm: Làm 4 bài nâng cao. **C** — `LatencyObserver` đo từ lúc người dùng ngừng nói
  đến lúc bot phát tiếng đầu tiên, ghi từng lượt vào transcript, lệnh `voice-agent latency` in
  mean/p50/p90. **D** — `USER_IDLE_TIMEOUT_SECS`: im lặng lần 1 bot hỏi "Bạn còn câu hỏi nào
  không?", lần 2 chào rồi tự kết thúc phiên. **B** — tool thứ hai `get_academic_schedule` (cùng
  `get_current_time`) đọc `knowledge/schedule.json`: 13 mốc học vụ và giờ tiếp sinh viên của hai
  phòng; mọi phép tính ngày (thứ, năm, còn mấy ngày, phòng đang mở hay nghỉ) làm bằng Python, LLM chỉ
  đọc lại. **A** — retrieval `embedding` / `hybrid` có cache vector và tự quay về keyword khi lỗi;
  bộ 12 câu đồng nghĩa tăng từ 25% với keyword lên 75% với hybrid, bộ 20 câu chính vẫn đạt 100%.
  Đo CP4 qua WebRTC với giọng hỏi tổng hợp `sage`, 5 cấu hình và 70 lượt. Chọn #2 với 14/14 lượt
  đúng trọng tâm, 10/14 đủ mọi ý và độ trễ trung bình 5,37 giây ở client.
  Viết `ARCHITECTURE.md` mục 1–4 và phần bài nâng cao trong `README.md`.
- Commit / file chính: Nhánh `feat/nhan-bonus-abcd-cp4-tuning` — `src/voice_agent/latency.py`,
  `schedule.py`, `tools.py`, `knowledge.py`, `bot.py`, `config.py`, `cli.py`, `prompts.py`;
  `knowledge/schedule.json`; `tests/test_latency.py`, `test_idle_timeout.py`, `test_extra_tool.py`,
  `test_embedding_retrieval.py`; `.env.example`, `ARCHITECTURE.md`, `README.md`.
- Điều học được: Khi đối chiếu hai đầu WebRTC, mình thấy ở #2 bot bắt đầu nói sau trung bình
  5,11 giây, còn client nhận tiếng sau 5,37 giây. Mình cũng học được cách kiểm tra câu mà LLM
  gửi vào tool. Chỉ cần đổi “xin khất nộp học phí” thành “chính sách khất nộp học phí”, điểm
  của mục gia hạn giảm từ 0,3427 xuống 0,1998 và bị loại ở ngưỡng 0,2.

## LeNguyenAnhKhoi-2A202603755

- Phần việc đã làm: Kiểm tra đầu vào sau khi Nhân merge (191 test đạt, eval 20/20, key hợp lệ).
  Làm bài nâng cao **E**: thêm `PIPELINE_MODE=realtime` dùng OpenAI Realtime `gpt-realtime-2.1-mini`.
  Chế độ này vẫn chốt lượt bằng Silero VAD và smart-turn cục bộ, giữ đủ 3 tool, `LatencyObserver` và
  xử lý im lặng; câu chào và câu nhắc do model realtime tự nói. So sánh với cascade #2 trên cùng 7 câu
  CP4: âm thanh đầu đến sớm hơn 1,67 s nhưng câu trả lời thật chỉ sớm hơn 0,17 s, chi phí ước tính
  gấp 1,8 lần. Vì vậy nhóm giữ cascade làm cấu hình chốt. Ghi lỗi provider vào transcript (đã che key)
  và kiểm chứng lỗi 401, 429. Khi tài khoản OpenAI hết credit, thêm provider `openrouter` (cùng LLM,
  STT; TTS chọn bằng phép đo) rồi chạy CP5 tự động 26 lượt bằng giọng hỏi tổng hợp, có ghi lại tiếng
  bot để STT nghe lại. Viết mục 5–6 của `ARCHITECTURE.md`, phần bài E, `docs/EVALUATION.md`,
  `report/README.md`.
- Commit / file chính: Nhánh `feat/khoi-bonus-e-cp5-submission`: `src/voice_agent/services.py`
  (`build_realtime_llm`, `build_voice_services`, nhánh `openrouter`), `openrouter.py`, `bot.py`,
  `config.py`, `prompts.py`, `cli.py`; `tests/test_realtime_pipeline.py`, `tests/test_openrouter.py`;
  `.env.example`, `ARCHITECTURE.md`, `docs/EVALUATION.md`, `report/README.md`, `README.md`.
- Điều học được: Với model realtime, phải đo hai mốc. Ở lần chạy đầu, bot phát tiếng sau 2,36 s,
  nhưng 6/7 lượt đó là câu đệm "để mình tra tài liệu", câu trả lời thật đến sau 5,93 s, chậm hơn
  cascade. Thêm quy tắc bằng tiếng Việt không có tác dụng. Chỉ dẫn bằng tiếng Anh giảm câu đệm còn
  4/14 lượt. Mình cũng thấy `voice-agent check --online` vẫn báo key hợp lệ dù tài khoản đã hết
  credit, vì nó chỉ gọi `/models`. Ở CP5, transcript đúng chưa chắc người dùng nghe đúng: dùng
  `gpt-audio-mini` làm TTS thì nhiều câu bị đọc kèm câu bịa không có trong transcript. Chỉ cho STT
  nghe lại tiếng bot mới thấy lỗi này.
