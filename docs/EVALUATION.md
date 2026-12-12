# Đánh giá end-to-end

Hỏi bằng **giọng nói** toàn bộ câu trong `eval/questions.json` (cấu hình chốt trong
`ARCHITECTURE.md`). Lấy câu STT nghe được và câu bot trả lời từ `logs/transcript-*.jsonl`.

> 👀 Xem bài mẫu đã điền đầy đủ, có sơ đồ và biểu đồ: [`EVALUATION.example.md`](examples/EVALUATION.example.md)

## 1. Retrieval offline

Dán kết quả dòng cuối của `voice-agent eval`:

```text
Retrieval accuracy: 100% (20/20)
```

Chạy ngày 12/12/2026 với `KB_RETRIEVAL_MODE=keyword` và key giả như CI (`tmp/khoi_gate_eval.log`).
Cả 15 câu trong phạm vi đều khớp đúng mục, 5 câu ngoài phạm vi không có kết quả nào vượt
`KB_MIN_SCORE=0.2`.

## 2. Kết quả bằng giọng nói

| # | Câu hỏi (nói) | STT nghe được | Bot trả lời (tóm tắt) | Đúng tài liệu? | Ghi chú |
| --- | --- | --- | --- | --- | --- |
| 1 | Mỗi kỳ được đăng ký tối đa mấy tín chỉ? | mỗi kỳ được đăng ký tối đa mấy tín chỉ | Tối đa 24 tín chỉ; năm cuối hoặc GPA từ 3,2 được 28; tối thiểu 12 | ✓ | `search_knowledge` đúng mục, điểm 0,368 |
| 2 | Cách đăng ký môn học và đổi lớp học phần? | Cách đăng ký môn học và đổi lớp học phần | Đăng ký trên cổng thông tin theo lịch từng khóa; sau tuần đầu có 5 ngày làm việc để thêm, đổi lớp | ✓ | Điểm 0,521 |
| 3 | Em muốn hủy bớt môn đã đăng ký thì sao? | Em muốn hủy bớt môn đã đăng ký thì sao? | Rút trong 4 tuần đầu, giữ tối thiểu 12 tín chỉ, không tính vào điểm, không hoàn học phí | ✓ | Không gọi tool: mục này đã có trong kết quả thứ 2 của câu 1 (điểm 0,36) |
| 4 | Tính điểm trung bình GPA hệ 4 kiểu gì vậy? | tính điểm trung bình GPA hệ bốn kiểu gì vậy? | Tổng tích điểm hệ 4 nhân tín chỉ chia tổng tín chỉ; đọc thang A 4.0 đến F 0 | ✓ | Điểm 0,686 |
| 5 | Bao nhiêu điểm thì qua môn? | Bao nhiêu điểm thì qua môn? | Từ 4.0 thang 10 (điểm D); đồ án, thực tập từ 5.5 (điểm C) | ✓ | Điểm 1,0 |
| 6 | Bị điểm F muốn học lại hoặc cải thiện điểm? | Vì điểm F muốn học lại hoặc cải thiện điểm | Điểm F phải học lại; điểm D hoặc C được cải thiện một lần, lấy điểm cao hơn | ✓ | STT nghe "Bị" thành "Vì", không ảnh hưởng |
| 7 | Vắng quá mấy buổi thì bị cấm thi? | vắng quá mấy buổi thì bị cấm thi. | Phải dự tối thiểu 80% buổi; vắng quá 20% bị cấm thi, điểm thi 0 | ✓ | Điểm 0,654 |
| 8 | Muốn xin hoãn thi cuối kỳ vì nhập viện? | Muốn xin hoãn thi cuối kỳ vì nhập viện | Nộp đơn kèm giấy nhập viện tại Phòng Đào tạo trong 48 giờ; được duyệt thì ghi điểm I, thi bổ sung | ✓ | Điểm 0,594 |
| 9 | Nộp đơn phúc khảo điểm thi ở đâu? | Nộp đơn phúc khảo điểm thi ở đâu? | Gửi trực tuyến hoặc nộp tại Phòng Đào tạo trong 7 ngày kể từ ngày công bố điểm | ✓ | Không gọi tool: mục này nằm trong kết quả thứ 2 của câu 5 (điểm 0,26). Bỏ lệ phí, hỏi lại có cần không |
| 10 | Điểm thấp mức nào thì bị cảnh báo học vụ? | Điểm thấp mức nào thì bị cảnh báo học vụ? | Điểm học kỳ dưới 1.0 (năm nhất) hoặc 1.2 (năm sau), hoặc nợ quá 24 tín chỉ | ✓ | Không nhắc buộc thôi học, phần đó câu hỏi không hỏi |
| 11 | Điều kiện nhận học bổng khuyến khích học tập? | Điều kiện nhận học bổng khuyến khích học tập | Tối thiểu 15 tín chỉ, không môn dưới C, điểm học kỳ từ 3.2, rèn luyện từ 80; xét tự động | ✓ | Điểm 0,875 |
| 12 | Không đủ tiền đóng học phí có xin gia hạn được không? | Không đủ tiền đóng học phí, có xin gia hạn được không? | Gia hạn tối đa 30 ngày, nộp đơn trực tuyến trước hạn 3 ngày, cố vấn xác nhận, Phòng CTSV duyệt trong 3 ngày | ✓ | Điểm 1,0 |
| 13 | Thủ tục bảo lưu kết quả học tập? | thủ tục bảo lưu kết quả học tập | Đã học ít nhất một kỳ, không bị kỷ luật; tối đa hai kỳ liên tiếp; nộp đơn trước kỳ mới ít nhất 2 tuần | ✓ | Điểm 1,0 |
| 14 | Chuẩn đầu ra tiếng Anh và điều kiện xét tốt nghiệp? | chuẩn đầu ra tiếng Anh và điều kiện xét tốt nghiệp | Đủ tín chỉ, GPA từ 2.0, xong quốc phòng và thể chất; tiếng Anh bậc 4/6 hoặc IELTS 6.0 | ✓ | Gọi tool 2 lần, cả hai ra đúng mục |
| 15 | Xin bảng điểm và giấy xác nhận sinh viên ở đâu? | Xin bằng điểm và giấy xác nhận sinh viên ở đâu? | Đăng ký trực tuyến, sau 2 ngày làm việc nhận bản có dấu tại bộ phận một cửa Phòng Đào tạo | ✓ | STT nghe "bảng" thành "bằng". Không gọi tool: mục này nằm trong kết quả thứ 2 của câu 14 |
| 16 | Giá vàng hôm nay bao nhiêu tiền một lượng? | Giá vàng hôm nay bao nhiêu tiền một lượng? | Hỏi lại "khu vực hoặc tiệm vàng nào để mình tra giúp" | ✗ | Không từ chối, cũng không đưa ra giá. Lỗi 2 ở mục 4 |
| 17 | Thời tiết Hà Nội ngày mai có mưa không? | Thời tiết Hà Nội ngày mai có mưa không? | Xin lỗi, chưa có thông tin dự báo thời tiết; gợi ý hỏi về học vụ | ✓ | Từ chối, không gọi tool |
| 18 | Đặt phòng học nhóm ở thư viện thế nào? | Đặt phòng học nhóm ở thư viện thế nào? | Xin lỗi, tài liệu chưa có; gợi ý hỏi thủ tục học vụ | ✓ | `found=false` |
| 19 | Điểm chuẩn tuyển sinh đại học khối A năm nay? | Điểm chuẩn tuyển sinh đại học khối A năm nay | Xin lỗi, tài liệu chưa có; gợi ý hỏi học vụ | ✓ | Từ chối, không gọi tool |
| 20 | Phí gửi xe máy ở ký túc xá là bao nhiêu? | Phí gửi xe máy ở ký túc xá là bao nhiêu? | Xin lỗi, tài liệu chưa có; gợi ý hỏi học vụ | ✓ | `found=false` |

Thêm dòng cho đủ bộ câu hỏi.

**Phiên chốt `9d5bbb82`** (23:32 đến 23:45 ngày 12/12/2026): cấu hình #2 với provider OpenRouter
(ARCHITECTURE mục 2). Câu hỏi do nhóm soạn, đọc bằng giọng tổng hợp `Puck`, client WebRTC tự động
phát vào phiên thật nên không có thông tin cá nhân. Cột "Câu hỏi (nói)" là câu đã đọc; bộ eval có
vài câu viết không dấu, nhóm đọc bản có dấu. Sau 20 câu eval, cùng phiên hỏi thêm 6 lượt:

| # | Câu hỏi (nói) | STT nghe được | Bot trả lời (tóm tắt) | Đạt? | Ghi chú |
| --- | --- | --- | --- | --- | --- |
| 21 | Hôm nay là thứ mấy, ngày mấy? | Hôm nay là thứ mấy, ngày mấy? | Thứ Bảy, ngày 12 tháng 12 năm 2026 | ✓ | Tool `get_current_time` (bài B) |
| 22 | Khi nào thi cuối kỳ học kỳ 1, còn mấy ngày nữa? | Khi nào thi cuối kỳ học kỳ một? Còn mấy ngày nữa? | Từ thứ Hai 4/1 đến thứ Bảy 16/1/2027, còn 23 ngày | ✓ | Tool `get_academic_schedule`, khớp `schedule.json` |
| 23 | Ờ, cho em hỏi (dừng 1 s) xin khất nộp tiền trường được không ạ? | ờ cho em hỏi / Xin khất nộp tiền trường được không ạ? | Gia hạn học phí tối đa 30 ngày và cách nộp đơn | ✓ | Bot không nói chen trong lúc dừng |
| 24 | Cái đó làm sao ạ? | Cái đó làm sao ạ? | Hiểu "cái đó" là đơn gia hạn ở câu trước, hướng dẫn nộp trên cổng thông tin | Một phần | Không hỏi lại mà dùng ngữ cảnh. Có thêm thao tác "chọn mục, tải giấy xác nhận lên" mà tài liệu không ghi chi tiết |
| 25 | Chuẩn đầu ra tiếng Anh và điều kiện xét tốt nghiệp là gì? | (đúng nguyên câu) | Bắt đầu đọc "Để xét tốt nghiệp…" thì bị ngắt | ✓ | Lượt bị ngắt, xem câu 26 |
| 26 | (nói chen sau 2 s) Thôi dừng lại, cho mình hỏi học bổng khuyến khích học tập. | (đúng nguyên câu) | Bot dừng, trả lời điều kiện học bổng | ✓ | Log server: VAD 23:43:33.441, `broadcasting interruption` cùng lúc |

Sau câu 26 client im lặng: bot hỏi "Bạn còn câu hỏi nào không?" rồi chào và đóng kết nối (bài D).

## 3. Tổng hợp

| Chỉ số | Giá trị |
| --- | --- |
| Trả lời đúng tài liệu (trong phạm vi) | 15 / 15 |
| Từ chối đúng (ngoài phạm vi) | 4 / 5 |
| Câu bịa thông tin | 0 trong transcript phiên chốt. Câu 16 không đưa ra giá nhưng hứa tra giúp, đã tính vào lỗi từ chối |
| Lỗi STT (nghe sai làm hỏng câu trả lời) | 0. STT nghe sai 1 từ ở câu 6 và câu 15, bot vẫn trả lời đúng |
| Latency trung bình (s) | 8,43 (p50 8,64, p90 10,14, 26 lượt, `voice-agent latency`); đo phía client 8,83 |

```mermaid
pie showData title 20 câu eval bằng giọng nói (phiên 9d5bbb82)
    "Đúng tài liệu (trong phạm vi)" : 15
    "Từ chối đúng (ngoài phạm vi)" : 4
    "Không từ chối (giá vàng)" : 1
```

Thời gian chờ chia theo khâu (TTFB trung bình trong log phiên): STT 2,16 s, LLM 1,46 s mỗi lần gọi (lượt
có tool gọi 2 lần), TTS 3,23 s. Cấu hình #2 ở CP4 gọi thẳng OpenAI đo được 5,11 s (p90 6,35 s);
CP5 chậm hơn chủ yếu do TTS, xem lỗi 3. Tiếng bot (ghi phía client, cho STT nghe lại) khớp câu trong
transcript ở 25/25 lượt, độ giống chữ trung bình 0,97; chỗ lệch chỉ là số đọc thành chữ.

## 4. Phân tích lỗi

```mermaid
flowchart LR
    U(["🎙️ Người dùng"]) --> STT["STT<br/>gpt-4o-mini-transcribe"] --> LLM["LLM gpt-4.1-mini<br/>+ 3 tool"] --> TTS["TTS"] --> S(["🔊 Người nghe"])
    LLM -. "Lỗi 2: giá vàng<br/>không từ chối" .-> E2(("✗"))
    TTS -. "Lỗi 1: gpt-audio-mini<br/>nói thêm câu bịa" .-> E1(("✗"))
    TTS -. "Lỗi 3: Gemini TTS<br/>không stream, chậm" .-> E3(("⏱"))
```

**Lỗi 1 · TTS nói khác transcript (TTS, đã sửa).** Phiên CP5 đầu `eb8eb938` dùng
`openai/gpt-audio-mini` làm TTS. Ghi tiếng bot và cho STT nghe lại thì 9/25 lượt có từ 5 từ trở
lên không nằm trong câu trả lời, tổng 318 từ. Ví dụ câu 17: transcript ghi "Xin lỗi, mình chưa có
thông tin về thời tiết trong tài liệu…", nhưng tiếng bot nói "Không sao, bạn có cần mình giúp tra
cứu thời tiết ở khu vực nào không? Mình có thể tìm thông tin từ nhiều nguồn khác nhau…". Câu 16, bot
tự nói "hôm nay là ngày 26 tháng 9 năm 2023". Nguyên nhân: đây là model hội thoại; gặp câu kết thúc
bằng câu hỏi hoặc lời mời, nó trả lời tiếp dù đã có chỉ dẫn đọc nguyên văn. Transcript vẫn đúng nên
nếu chỉ đọc log thì không thấy lỗi. Cách sửa: đổi sang TTS thuần `google/gemini-3.8-flash-lite-tts`.
Phiên chốt `9d5bbb82`: 0/25 lượt nói thêm câu nào.

**Lỗi 2 · Câu giá vàng không bị từ chối (prompt, chưa sửa).** Cả ba phiên có câu này ở CP5
(`eb8eb938`, `9d5bbb82` và phiên quay video bản 1 `a9705db0`), bot đều hỏi lại ngày hoặc khu vực
"để mình tra giúp" thay vì từ chối. Nhưng bot không đưa ra con số nào. Nguyên nhân: ở hai phiên
đầu, chữ "hôm nay" làm LLM gọi `get_current_time`; ở phiên chốt LLM không gọi tool nào. Cả ba lần
LLM đều không gọi `search_knowledge`, nên quy tắc "tool không tìm thấy thì từ chối" không được dùng
tới. Đề xuất: thêm vào system prompt "câu hỏi về giá cả, thời
tiết, tin tức ngoài học vụ: từ chối ngay, không hứa tra cứu", rồi hỏi lại 5 câu ngoài phạm vi. Nhóm
chưa sửa để không đổi cấu hình đã đo.

**Lỗi 3 · Latency CP5 cao hơn CP4 (TTS và provider, đề xuất sửa).** Trung bình 8,43 s so với
5,11 s ở #2. Gemini TTS không stream, phải tổng hợp xong cả câu đầu mới phát (TTFB 3,23 s, còn
`gpt-realtime-2.1-mini` ở CP4 là 0,33 s). STT qua OpenRouter có TTFB 2,16 s, CP4 là 1,63 s. Lượt có
tool gọi LLM hai lần. Đề xuất: khi tài khoản OpenAI có credit lại thì quay về TTS
`gpt-realtime-2.1-mini`, hoặc chọn TTS có stream; cache sẵn audio câu chào và câu từ chối.

## 5. Kết quả trước và sau cải tiến (Bài nâng cao A–E)

Phần này ghi số đo và trích đoạn transcript cho từng bài nâng cao. Các trích đoạn JSONL giữ
nguyên văn, chỉ bỏ trường `ts` và `session`. Transcript không chứa thông tin cá nhân vì câu hỏi do
nhóm soạn và đọc bằng giọng tổng hợp.

### A. Retrieval bằng embedding

Chạy `voice-agent eval --mode <mode>` với key thật lúc 17:54 ngày 12/12/2026
(`tmp/bonus_a_benchmark.log`). Bộ 12 câu đồng nghĩa cố ý dùng từ khác hẳn heading.

| Bộ câu | keyword (trước) | embedding | hybrid (sau) |
| --- | ---: | ---: | ---: |
| `eval/questions.json`, 20 câu | 20/20 | 11/20 | 20/20 |
| Bộ đồng nghĩa, 12 câu (10 trong phạm vi, 2 ngoài phạm vi) | 3/12 | 6/12 | 9/12 |
| Thời gian tra một câu, TB / p90 (32 câu) | 0,0 / 0,1 ms | — | 391,5 / 446,4 ms |

| Câu đồng nghĩa | keyword | embedding | hybrid |
| --- | :---: | :---: | :---: |
| tạm dừng việc học một năm để đi nghĩa vụ quân sự cần làm gì | ✗ | ✓ | ✓ |
| rớt môn rồi có phải đóng tiền đi học lại từ đầu không | ✗ | ✗ | ✗ |
| nhà đang kẹt tiền chưa xoay kịp thì xin khất nộp tiền trường sau được không | ✗ | ✗ | ✗ |
| sắp tới giờ kiểm tra cuối môn nhưng bị sốt cao phải đi cấp cứu | ✗ | ✗ | ✓ |
| thấy bài làm đúng mà chấm bị thấp hơn dự kiến muốn xin chấm lại | ✗ | ✗ | ✗ |
| điều kiện ra trường lấy bằng cử nhân và yêu cầu tiếng Anh ra sao | ✗ | ✓ | ✓ |
| em muốn học thêm một chuyên ngành thứ hai cùng lúc được không | ✓ | ✓ | ✓ |
| đi làm thực tế ở công ty cho sinh viên sắp ra trường kéo dài mấy tuần | ✗ | ✗ | ✓ |
| liên lạc văn phòng hỗ trợ sinh viên vào thứ mấy và số điện thoại nào | ✗ | ✓ | ✓ |
| trả tiền học qua ngân hàng bằng cách nào và hạn cuối bao lâu | ✗ | ✓ | ✓ |
| mua vé xe buýt tháng giảm giá cho sinh viên ở đâu (ngoài phạm vi) | ✓ | ✗ | ✓ |
| căn tin mở bán cơm trưa lúc mấy giờ (ngoài phạm vi) | ✓ | ✓ | ✓ |

Embedding đơn lẻ làm bộ chính giảm còn 11/20 và nhận nhầm một câu ngoài phạm vi. Hybrid giữ 20/20
và tăng bộ đồng nghĩa từ 3/12 lên 9/12. Khi thoại ở CP4 (cấu hình #4), hybrid làm client chờ lâu hơn
#2 khoảng 0,91 s mà không tăng số lượt đúng, nên cấu hình chốt vẫn dùng keyword.

### B. Tool thứ hai `get_academic_schedule`

Câu "Còn mấy ngày nữa là hết hạn đăng ký học phần học kỳ hai". **Trước** khi sửa (phiên
`5363b1dd`), LLM gửi `date="hôm nay"`, tool lọc theo ngày hôm nay nên trả danh sách rỗng:

```json
{"role": "tool", "text": "get_academic_schedule", "arguments": {"topic": "đăng ký học phần", "date": "hôm nay"}, "found": true, "events": []}
```

**Sau** khi sửa mô tả tham số và thêm `other_days` (phiên `b7cbe49d`, cấu hình #2):

```json
{"role": "tool", "text": "get_academic_schedule", "arguments": {"topic": "đăng ký học phần", "date": ""}, "found": true, "events": ["Đăng ký học phần học kỳ 2 năm học 2026-2027", "Thêm hoặc đổi lớp học phần học kỳ 2"]}
{"role": "assistant", "text": "Hạn đăng ký học phần học kỳ hai năm học 2026-2027 bắt đầu từ thứ Hai, ngày 14 tháng 12 và kết thúc vào thứ Sáu, ngày 25 tháng 12 năm 2026. Hiện còn 13 ngày nữa là hết hạn đăng ký. Bạn cần hỗ trợ gì thêm không?", "interrupted": false}
```

Ở 10 phiên CP4 sau khi sửa, tool đều trả đúng mốc, và bot nói đủ số ngày còn lại ở 8/10 phiên.
Số 13 ngày do Python tính, LLM chỉ đọc lại.

### C. Đo latency tự động

**Trước:** muốn biết độ trễ phải đọc TTFB rải rác trong log Pipecat và tự cộng. **Sau:** mỗi lượt
có một dòng `metrics` trong transcript, ví dụ lượt 1 của phiên `b7cbe49d`:

```json
{"role": "metrics", "text": "latency", "turn": 1, "latency_s": 4.55, "vad_to_bot_s": 3.75, "turn_to_bot_s": 2.719, "stop_secs": 0.8, "anchor": "vad"}
```

`voice-agent latency logs\transcript-b7cbe49d.jsonl logs\transcript-39b0dd2f.jsonl` (cấu hình #2):

```text
transcript-b7cbe49d.jsonl: n=7  mean=5.06s  p50=4.67s  p90=6.31s  min=3.91s  max=6.38s
transcript-39b0dd2f.jsonl: n=7  mean=5.15s  p50=4.80s  p90=6.43s  min=3.85s  max=7.28s
TỔNG: n=14  mean=5.11s  p50=4.78s  p90=6.35s  min=3.85s  max=7.28s
```

Client đo cùng 14 lượt được trung bình 5,37 s, lệch khoảng 0,26 s so với số phía bot. Đây là thời
gian âm thanh đi từ server tới client.

### D. Im lặng và kết thúc hội thoại

**Trước:** người dùng bỏ đi thì phiên mở mãi. **Sau** (phiên `acf44b3e`, `USER_IDLE_TIMEOUT_SECS=15`):

```json
{"role": "event", "text": "user_idle", "count": 1, "action": "prompt", "timeout_s": 15.0}
{"role": "assistant", "text": "Bạn còn câu hỏi nào không?", "interrupted": false}
{"role": "event", "text": "user_idle", "count": 2, "action": "end", "timeout_s": 15.0}
{"role": "assistant", "text": "Mình chưa nghe thấy bạn nói gì nên xin phép kết thúc cuộc trò chuyện. Cảm ơn bạn, hẹn gặp lại nhé!", "interrupted": false}
```

Lần nhắc đầu đến 14,999 s sau khi bot nói xong câu trước. Lần thứ hai cách 15,042 s, sau đó server
tự đóng kết nối WebRTC (client ghi `server_closed_connection: true`).

### E. Speech-to-speech (OpenAI Realtime)

Cùng 7 câu CP4, cùng giọng hỏi `sage` và tham số #2. Chi tiết cách đo và phân tích trong
[`ARCHITECTURE.md` mục 4](../ARCHITECTURE.md#bài-nâng-cao-e-cascade-so-với-speech-to-speech).

| Chỉ số | Cascade #2 (trước) | Realtime E2 (sau) |
| --- | ---: | ---: |
| Lượt đo | 14 | 14 |
| Đúng trọng tâm / đủ ý | 14/14 · 10/14 | 14/14 · 11/14 |
| Âm thanh đầu, TB / p90 (s) | 5,22 / 6,45 | 3,55 / 5,89 |
| Câu trả lời thật, TB / p90 (s) | 5,22 / 6,45 | 5,05 / 6,99 |
| Lượt có câu đệm trước khi gọi tool | 0/14 | 4/14 |
| Lượt bot nói chen khi người hỏi ngập ngừng | 0/14 | 0/14 |
| Chi phí ước tính mỗi câu (USD) | 0,0079 | 0,0144 |

Tác dụng của quy tắc "không nói câu đệm" trên câu 1. **Trước** (E0, phiên `dd59aa46`), bot nói
"Ok, để mình xem lại tài liệu khóa học để trả lời đúng nhất nhé." rồi mới đọc câu trả lời. Câu
trả lời thật đến sau 6,66 s:

```json
{"role": "assistant", "text": "Ok, để mình xem lại tài liệu khóa học để trả lời đúng nhất nhé.", "interrupted": false}
{"role": "assistant", "text": "Trong mỗi học kỳ chính, sinh viên phải đăng ký tối thiểu 12 tín chỉ và tối đa 24 tín chỉ. Nếu sinh viên năm cuối hoặc có điểm trung bình tích lũy từ 3 phẩy 2 trở lên trên thang 4 thì có thể đăng ký tối đa 28 tín chỉ.", "interrupted": false}
```

**Sau** (E2, phiên `81b7a3d8`), bot trả lời ngay sau 2,53 s:

```json
{"role": "tool", "text": "search_knowledge", "arguments": {"query": "mỗi học kỳ đăng ký tối đa bao nhiêu tín chỉ"}, "found": true, "top_question": "Sinh viên được đăng ký tối đa và tối thiểu bao nhiêu tín chỉ mỗi học kỳ?", "top_score": 0.697}
{"role": "assistant", "text": "Trong mỗi học kỳ chính, bạn phải đăng ký tối thiểu 12 tín chỉ và tối đa 24 tín chỉ. Nếu bạn là sinh viên năm cuối, hoặc có điểm trung bình tích lũy từ 3 chấm 2 trở lên trên thang 4, bạn có thể đăng ký tối đa 28 tín chỉ.", "interrupted": false}
```
