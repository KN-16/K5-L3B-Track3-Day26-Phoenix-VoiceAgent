# Voice Agent Architecture Record

Team cập nhật tài liệu này cùng source. Ghi quyết định kiểm chứng được (số liệu, file, lệnh),
không ghi API key. `voice-agent submission-check` kiểm tra các mục còn bỏ trống.

> 👀 Xem bài mẫu đã điền đầy đủ, có sơ đồ và biểu đồ: [`ARCHITECTURE.example.md`](docs/examples/ARCHITECTURE.example.md)

## 1. System overview

Trong pipeline cascade, Pipecat chuyển âm thanh từ WebRTC thành văn bản, gọi công cụ
tra cứu rồi đọc câu trả lời. Mỗi kết nối có một transcript riêng.

```mermaid
flowchart LR
    U(["🧑 Sinh viên"]) -->|giọng nói| IN["WebRTC<br/>localhost:7860/client"]
    IN --> STT["OpenAI STT<br/>STT_MODEL · vi"]
    STT --> UA["User aggregator<br/>Silero VAD + smart-turn v3<br/>VAD_STOP_SECS"]
    UA -->|hết lượt| LLM["OpenAI LLM<br/>LLM_MODEL"]
    LLM <-->|search_knowledge| KB[("📚 knowledge/faq.md · 20 mục<br/>keyword / embedding / hybrid (A)")]
    LLM <-->|"get_academic_schedule<br/>get_current_time (B)"| SCH[("📅 knowledge/schedule.json<br/>13 mốc học vụ · giờ tiếp sinh viên")]
    LLM --> TTS["OpenAI TTS<br/>gpt-realtime-2.1-mini · marin"]
    TTS --> OUT["WebRTC"] -->|giọng nói| U
    UA -.->|"im lặng USER_IDLE_TIMEOUT_SECS (D)<br/>lần 1 hỏi lại · lần 2 chào + EndFrame"| TTS
    OBS["LatencyObserver (C)<br/>ngừng nói → bot phát tiếng"] -.-> LOG[("📝 logs/transcript-*.jsonl")]
    UA -.->|câu người dùng| LOG
    LLM -.->|tool call| LOG
    OUT --> AA["Assistant aggregator"]
    AA -.->|câu trả lời| LOG

    classDef io fill:#e3f2fd,stroke:#1e88e5,color:#0d47a1
    classDef ai fill:#ede7f6,stroke:#5e35b1,color:#311b92
    classDef data fill:#fff8e1,stroke:#f9a825,color:#5d4037
    classDef bonus fill:#e8f5e9,stroke:#43a047,color:#1b5e20
    class U,IN,OUT io
    class STT,UA,LLM,TTS ai
    class KB,SCH,LOG data
    class OBS bonus
```

Sau `VAD_STOP_SECS` giây im lặng, Silero báo dừng. OpenAI STT xử lý đoạn âm thanh
trong khi smart-turn v3 đánh giá người dùng đã nói hết ý chưa. Nếu câu chưa trọn ý,
bot có thể chờ thêm 3 giây. Lượt tra cứu thường cần hai lần gọi LLM, lần đầu chọn
tool và lần sau tạo câu trả lời từ kết quả. Xem [pipeline](src/voice_agent/bot.py).

**Domain:** *Trợ lý Học vụ Phoenix* — hỏi đáp quy chế đào tạo và thủ tục sinh viên của trường Đại học
Phoenix (tài liệu nhóm tự soạn).

**Người dùng mục tiêu:** sinh viên hỏi nhanh bằng giọng nói trên laptop hoặc điện thoại, nói văn nói,
có lúc ngập ngừng ("ờ… cho em hỏi…") hoặc dùng từ khác tài liệu ("tiền trường" thay cho "học phí").

**Phạm vi trả lời:**

- 20 mục trong `knowledge/faq.md`: đăng ký và rút học phần, số tín chỉ, GPA hệ 4, điều kiện qua môn,
  học lại và cải thiện, cấm thi, nghỉ ốm có phép, hoãn thi, phúc khảo, cảnh báo học vụ, học bổng
  khuyến khích, học phí và gia hạn học phí, bảo lưu, thực tập tốt nghiệp, xét tốt nghiệp và chuẩn
  tiếng Anh, bảng điểm và giấy xác nhận sinh viên, chuyển ngành và song bằng, liên hệ Phòng Đào tạo
  và Phòng Công tác Sinh viên.
- 13 mốc lịch học vụ từ 07/12/2026 đến 21/03/2027 trong `knowledge/schedule.json` (hạn đăng ký học
  phần, lịch thi cuối kỳ, công bố điểm, phúc khảo, học bổng, học phí…), cùng ngày giờ hiện tại và giờ
  tiếp sinh viên của Phòng Đào tạo, Phòng Công tác Sinh viên (bây giờ đang làm việc hay nghỉ, khi nào
  mở lại, ngày lễ có làm việc không).
- Ngoài phạm vi (giá vàng, thời tiết, đặt phòng thư viện, điểm chuẩn tuyển sinh, ký túc xá, gửi xe…):
  bot từ chối lịch sự và gợi ý hỏi chủ đề học vụ.

### Pipeline realtime (Bài nâng cao E)

Khi đặt `PIPELINE_MODE=realtime`, một model OpenAI Realtime (`REALTIME_MODEL=gpt-realtime-2.1-mini`)
nghe thẳng âm thanh và nói ra âm thanh, thay cho cả ba khâu STT, LLM và TTS. Mặc định vẫn là `cascade`,
nên CI và cấu hình chốt không đổi.

```mermaid
flowchart LR
    U(["🧑 Sinh viên"]) -->|giọng nói| IN["WebRTC"]
    IN --> UA["User aggregator<br/>Silero VAD + smart-turn v3<br/>(giống cascade)"]
    UA -->|"âm thanh + hết lượt<br/>(turn_detection=False)"| RT["OpenAI Realtime<br/>gpt-realtime-2.1-mini<br/>giọng TTS_VOICE · TTS_SPEED"]
    RT <-->|search_knowledge| KB[("📚 faq.md")]
    RT <-->|"get_academic_schedule<br/>get_current_time"| SCH[("📅 schedule.json")]
    RT -->|âm thanh| OUT["WebRTC"] -->|giọng nói| U
    RT -.->|"bản chép lời phụ<br/>STT_MODEL"| LOG[("📝 transcript")]
    OBS["LatencyObserver"] -.-> LOG

    classDef io fill:#e3f2fd,stroke:#1e88e5,color:#0d47a1
    classDef ai fill:#ede7f6,stroke:#5e35b1,color:#311b92
    classDef data fill:#fff8e1,stroke:#f9a825,color:#5d4037
    classDef bonus fill:#e8f5e9,stroke:#43a047,color:#1b5e20
    class U,IN,OUT io
    class UA,RT ai
    class KB,SCH,LOG data
    class OBS bonus
```

- **Chốt lượt giống cascade.** Nhóm tắt VAD phía server (`turn_detection=False`). Silero VAD và
  smart-turn cục bộ vẫn quyết định khi nào người dùng nói xong. Vì vậy `LatencyObserver`, ngắt lời và
  `USER_IDLE_TIMEOUT_SECS` chạy y như cascade, và hai chế độ được đo cùng một mốc.
- **Giữ nguyên tool và prompt.** Ba tool được đăng ký giống hệt, system prompt chỉ thêm một quy tắc
  riêng cho realtime: gọi tool ngay, không nói câu đệm, khi từ chối chỉ gợi ý chủ đề học vụ (xem mục 4).
- **Câu nói cố định.** Realtime không có TTS riêng nên câu chào và hai câu nhắc khi im lặng được gửi
  thành chỉ dẫn "nói đúng nguyên văn". Chỉ sau khi bot nói xong câu chào tạm biệt mới gửi `EndFrame`.
- **Transcript.** OpenAI chép lời người dùng bằng `STT_MODEL` chỉ để ghi log. Model realtime nghe
  âm thanh gốc chứ không đọc bản chép này. Câu người dùng được ghi qua sự kiện
  `on_user_turn_message_added`. Code nằm trong `build_realtime_llm` của
  [services.py](src/voice_agent/services.py) và [bot.py](src/voice_agent/bot.py).

## 2. Thành phần và cấu hình chốt

| Thành phần | Provider / model | Tham số chính | Lý do chọn |
| --- | --- | --- | --- |
| STT | OpenAI `gpt-4o-mini-transcribe` | `AGENT_LANGUAGE=vi` | TTFB trung bình 1,63 s ở #2. Đổi sang bản lớn ở #3 vẫn gặp lỗi với câu ngập ngừng. |
| LLM | OpenAI `gpt-4.1-mini` | `LLM_TEMPERATURE=0.2`, `LLM_MAX_TOKENS=150` | Cả hai lần hỏi về tốt nghiệp ở #2 đều đủ điều kiện học vụ và chuẩn tiếng Anh. |
| TTS | OpenAI `gpt-realtime-2.1-mini` | `TTS_VOICE=marin`, `TTS_SPEED=1.0` | Dùng cùng giọng và tốc độ trong cả 5 cấu hình để so sánh. TTFB trung bình ở #2 là 0,33 s. |
| VAD / turn-taking | Silero VAD và smart-turn v3 | `VAD_STOP_SECS=0.8`, `VAD_CONFIDENCE=0.7`, `ALLOW_INTERRUPTIONS=true`, `USER_IDLE_TIMEOUT_SECS=15` | Ở #2, 3/14 lượt phải chờ hết 3 s. Khi im lặng, bot hỏi lại một lần rồi chào và đóng phiên nếu người dùng vẫn im lặng. |
| Knowledge base | 20 mục trong [FAQ](knowledge/faq.md) | `KB_RETRIEVAL_MODE=keyword`, `KB_TOP_K=2`, `KB_MIN_SCORE=0.2` | Đạt 20/20 câu đánh giá văn bản và không cần gọi thêm API tìm kiếm. |
| Lịch học vụ | 13 mốc và giờ tiếp sinh viên của hai phòng | `SCHEDULE_PATH=knowledge/schedule.json`, UTC+7 | Tính số ngày còn lại theo ngày hỏi. Ví dụ ngày 12/12/2026 còn 13 ngày đến hạn 25/12. |
| Pipeline | Cascade ở trên. Tuỳ chọn OpenAI Realtime `gpt-realtime-2.1-mini` (Bài nâng cao E) | `PIPELINE_MODE=cascade`, `REALTIME_MODEL=gpt-realtime-2.1-mini` | Realtime phát tiếng sớm hơn 1,67 s nhưng câu trả lời thật chỉ sớm hơn 0,17 s. Chi phí ước tính gấp 1,8 lần. Xem mục 4. |

Đây là cấu hình **#2** chốt ở CP4. Xem [cách chạy bằng PowerShell](README.md#cấu-hình-cp4). CP5
giữ nguyên mọi tham số #2 nhưng đổi provider, xem phần dưới.

### Provider ở CP5: OpenRouter

Lúc bắt đầu CP5 (22:05 ngày 12/12/2026), tài khoản OpenAI của nhóm hết credit: request 1 token trả
HTTP 429 `credit_balance_exhausted`. Nhóm thêm provider `openrouter`
([openrouter.py](src/voice_agent/openrouter.py), nhánh `openrouter` trong
[services.py](src/voice_agent/services.py)). LLM `gpt-4.1-mini` và STT `gpt-4o-mini-transcribe` giữ
đúng model, chỉ đổi `base_url` và thêm tiền tố `openai/`. OpenRouter không có
`gpt-realtime-2.1-mini`, nên TTS phải đổi. Nhóm đo các TTS rẻ có tiếng Việt trước khi chọn:

| TTS qua OpenRouter | Cách gọi | TTFB | Đọc đúng chữ? | Kết quả |
| --- | --- | --- | --- | --- |
| `openai/gpt-audio-mini`, giọng `marin` | Chat completions stream, kèm chỉ dẫn đọc nguyên văn | 1,1–1,4 s | Không. Phiên `eb8eb938`: 9/25 lượt đọc kèm từ 5 từ trở lên không có trong câu trả lời, tổng 318 từ. Ví dụ câu từ chối thời tiết bị đọc thành lời mời tra cứu thời tiết | Loại, dù rẻ nhất (khoảng 0,00035 USD một câu) |
| `google/gemini-3.8-flash-lite-tts`, giọng `Kore` | `/audio/speech`, PCM 24 kHz, không stream | 2,4–3,7 s, trung bình 3,23 s | Có, xem EVALUATION mục 4 | **Chốt cho CP5** |
| `google/gemini-2.5-flash-tts` | `/audio/speech` | 6,2 s cho 2 câu | Có | Chậm hơn bản lite |
| `qwen/qwen-audio-3.1-tts-flash`, `mistralai/voxtral-mini-tts-3-0` | `/audio/speech` | — | Lỗi 400 và 404 với tiếng Việt | Không dùng được |

| Cùng tham số #2 | Latency TB / p90 (observer) | Đúng trong phạm vi | Từ chối đúng | Chi phí đo được |
| --- | --- | --- | --- | --- |
| CP4, OpenAI trực tiếp (14 lượt) | 5,11 / 6,35 s | 14/14 đúng trọng tâm | Có | Ước tính 0,0079 USD một câu |
| CP5, OpenRouter + `gpt-audio-mini` (`eb8eb938`, 26 lượt) | 6,83 / 7,92 s | 15/15 (transcript) | 4/5 | 0,069 USD cả phiên, gồm 2 phiên thử video chạy cùng lúc |
| CP5, OpenRouter + Gemini TTS (`9d5bbb82`, 26 lượt) | 8,43 / 10,14 s | 15/15 | 4/5 | 0,119 USD cả phiên, gồm phiên quay video chạy cùng lúc; tối đa khoảng 0,004 USD một lượt |

Đổi TTS làm bot nói chậm hơn: TTS Gemini không stream, nên phải chờ tổng hợp xong cả câu đầu mới
phát. STT qua OpenRouter có TTFB khoảng 2,2 s, CP4 là 1,63 s. Nhóm chấp nhận chậm hơn để tiếng bot
nói khớp đúng câu trả lời đã grounding. Khi tài khoản OpenAI có credit lại, chỉ cần bỏ ba biến
`*_PROVIDER=openrouter` là quay về đúng cấu hình #2.

## 3. Grounding và an toàn

```mermaid
flowchart TD
    Q["Câu đã nhận dạng (STT)"] --> C{"Chào, cảm ơn,<br/>tạm biệt?"}
    C -->|có| R1["Trả lời tự nhiên<br/>không gọi tool"]
    C -->|không| K{"Hỏi gì?"}
    K -->|"quy định, thủ tục"| S["search_knowledge(query)"]
    K -->|"hạn chót, lịch thi,<br/>còn mấy ngày"| T2["get_academic_schedule(topic, date)"]
    K -->|"hôm nay, bây giờ"| T1["get_current_time()"]
    K -->|"nghe không rõ, mơ hồ"| R6["Hỏi lại một câu ngắn"]
    S --> F{"found?<br/>điểm ≥ KB_MIN_SCORE"}
    T2 --> F2{"found?"}
    F -->|true| G{"Kết quả có trả lời<br/>đúng câu hỏi?"}
    G -->|có| R2["Trả lời ≤ 3 câu<br/>chỉ từ results"]
    G -->|không| R3
    F -->|false| R3["'Xin lỗi, mình chưa có thông tin<br/>này trong tài liệu.' + gợi ý"]
    F2 -->|true| R4["Đọc đúng ngày và số ngày<br/>tool đã tính sẵn"]
    F2 -->|"false: no_match, no_upcoming,<br/>out_of_range, invalid_date"| R3
    T1 --> R5["Đọc thứ, ngày, giờ"]

    classDef ok fill:#e8f5e9,stroke:#43a047,color:#1b5e20
    classDef no fill:#ffebee,stroke:#e53935,color:#b71c1c
    classDef gate fill:#fff3e0,stroke:#fb8c00,color:#e65100
    class R1,R2,R4,R5,R6 ok
    class R3 no
    class C,K,F,F2,G gate
```

- **System prompt** (`src/voice_agent/prompts.py`) bắt buộc: mọi câu hỏi kiến thức phải gọi
  `search_knowledge` trước và chỉ dùng thông tin tool trả về; `found=false` thì nói đúng câu "Xin lỗi,
  mình chưa có thông tin này trong tài liệu." rồi gợi ý chủ đề khác; câu chào, cảm ơn không gọi tool;
  nghe không rõ thì hỏi lại; tối đa 3 câu ngắn, không markdown, emoji hay gạch đầu dòng vì câu trả lời
  được đọc thành tiếng.
- **Tool lịch học vụ (Bài nâng cao B):** khi bật `SCHEDULE_PATH`, prompt thêm 3 quy tắc: hỏi hôm nay,
  bây giờ thì gọi `get_current_time`; hỏi hạn chót, lịch thi, còn mấy ngày thì gọi
  `get_academic_schedule` và chỉ đọc đúng ngày, số ngày tool trả về, không tự tính; đọc ngày thành chữ
  ("thứ Hai, ngày 14 tháng 12"). LLM không biết hôm nay là ngày nào nên mọi phép tính ngày (thứ, năm
  khi người dùng không nói năm, còn bao nhiêu ngày) đều làm bằng Python trong
  `src/voice_agent/schedule.py`, có test trong `tests/test_extra_tool.py`.
- Khi tra mốc học vụ, `get_academic_schedule` trả `found=false` nếu không khớp chủ đề
  (`no_match`), không còn mốc sắp tới (`no_upcoming`), ngày ngoài lịch (`out_of_range`)
  hoặc sai định dạng (`invalid_date`). Ngày có trong lịch nhưng không có mốc nào vẫn là
  `found=true` với câu "Không có mốc học vụ nào", để bot không nhầm thành "không biết". Hỏi một chủ đề
  kèm ngày không có mốc đó (khi đo CP4, LLM gửi `date="hôm nay"` cho câu "còn mấy ngày nữa là hết hạn
  đăng ký học phần") thì tool trả kèm `other_days` là ngày thật của mốc, bot không trả lời "không có".
- **Ngưỡng tìm thấy:** `KB_MIN_SCORE=0.2` dùng chung cho mọi chế độ retrieval. Với embedding (Bài
  nâng cao A), cosine được quy về thang [0, 1] với mốc 0 tại `EMBEDDING_SCORE_FLOOR=0.25`. Lý do: đo
  thật với `text-embedding-3-small`, câu ngoài phạm vi vẫn có cosine 0.26–0.49 với mục gần nhất, dùng
  cosine thô thì câu nào cũng "tìm thấy". Chế độ embedding/hybrid gặp lỗi mạng hoặc thiếu key thật thì
  tự quay về keyword, phiên không bị gián đoạn.
- **Giới hạn của grounding.** Ở cả 10 phiên CP4, câu hỏi về giải bóng đá khớp từ
  “sinh viên” trong FAQ và nhận `found=true`. Bot vẫn từ chối đúng cả 10 lần.
  Việc đánh giá nội dung do LLM thực hiện. Phiên `929c0316` có một câu trả lời về
  điểm F thiếu lượt tra cứu nên nhóm chấm trượt dù bot nói đúng việc phải học lại.
- **Không ghi vào log:** âm thanh (transcript chỉ có text) và API key (`voice-agent check` và log phiên
  chỉ in key đã che). Transcript JSONL trong `logs/` (đã gitignore) ghi text từng lượt, tool call (tên,
  tham số, `found`, mục khớp nhất hoặc tên mốc lịch), latency và sự kiện im lặng. Cache embedding chỉ
  lưu vector của các mục trong `faq.md`; vector câu hỏi của người dùng chỉ nằm trong bộ nhớ. Trước khi
  trích transcript vào `docs/EVALUATION.md`, nhóm xoá thông tin cá nhân.

## 4. Thí nghiệm tuning

Ngày 12/12/2026, nhóm chạy `voice-agent run` trên Windows và dùng client WebRTC
aiortc phát lại **giọng hỏi tổng hợp OpenAI TTS `sage`**. Mỗi cấu hình chạy hai phiên
với cùng 7 câu theo cùng thứ tự, tổng cộng 70 lượt. Câu hỏi lần lượt về tín chỉ,
điểm F (ngừng 1 s hai lần), cấm thi, tốt nghiệp, giải bóng đá ngoài phạm vi, hạn
đăng ký và xin khất “tiền trường”. Giữ cả lượt đầu, loại lời chào và nhắc im lặng.
Phép thử chưa phản ánh tiếng ồn và độ đa dạng giọng nói qua mic.

Cột latency dùng thời gian **phía client**, từ lúc phát hết câu hỏi đến lúc nhận
âm thanh trả lời đầu tiên. Client cũng ghi nhận nếu bot bắt đầu nói khi câu hỏi
chưa hết. Cột đúng yêu cầu trả lời trúng câu hỏi, có căn cứ tra cứu hoặc từ chối
đúng ngoài phạm vi. Hỏi lại và chỉ đọc ngày mà thiếu số ngày còn lại đều chưa đạt.

| # | Thay đổi so với baseline | Latency TB (s) | Số lần bị cắt lời | Đúng / tổng | Nhận xét |
| --- | --- | ---: | ---: | ---: | --- |
| 0 | Baseline CP1, STT mini, VAD 0,2 s, temperature 0,3, 300 token, top_k 3, keyword | 5,12 | 0 | 10/14 | Nhanh nhất. Câu điểm F thiếu tra cứu hoặc phải hỏi lại. |
| 1 | #0 tăng VAD lên 0,8 s | 5,39 | 0 | 12/14 | Một lần STT nhận F thành FT, một lần trả lời lệch ý gia hạn. |
| **2** | **#1 giảm temperature còn 0,2, giới hạn 150 token và top_k 2** | **5,37** | **0** | **14/14** | Cả hai lần trả lời đúng câu ngập ngừng và câu khất học phí. |
| 3 | #2 đổi STT sang `gpt-4o-transcribe` | 5,73 | 0 | 13/14 | Một lần chỉ trả lời hạn đóng học phí thông thường. |
| 4 | #2 đổi keyword sang hybrid | 6,28 | 0 | 12/14 | Một lần phải hỏi lại về điểm F, một lần thiếu số ngày đến hạn. |

**Đối chiếu với observer phía bot.** `LatencyObserver` lấy thời điểm bot bắt đầu
nói trừ đi thời điểm VAD báo dừng đã hiệu chỉnh bằng `stop_secs`. Lệnh
`voice-agent latency` tổng hợp hai transcript theo từng cặp dưới đây. Client
nhận tiếng trễ hơn khoảng 0,25 s trung bình. TTFB từng dịch vụ có thể chồng lấn.

| # | ID hai phiên | Bot TB (s) | p50 (s) | p90 (s) | Chờ smart-turn 3 s | Đủ mọi ý |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 0 | `929c0316`, `e5c482a9` | 4,87 | 4,55 | 6,48 | 8/14 | 9/14 |
| 1 | `feb75c19`, `9dc152c8` | 5,14 | 4,78 | 6,79 | 4/14 | 10/14 |
| 2 | `b7cbe49d`, `39b0dd2f` | 5,11 | 4,78 | 6,35 | 3/14 | 10/14 |
| 3 | `acf44b3e`, `248d3578` | 5,47 | 5,32 | 6,64 | 4/14 | 11/14 |
| 4 | `2b0553f8`, `eafc8f74` | 6,03 | 5,85 | 7,26 | 6/14 | 9/14 |

```mermaid
xychart-beta
    title "Độ trễ phía bot theo cấu hình CP4"
    x-axis ["#0", "#1", "#2", "#3", "#4"]
    y-axis "Giây" 0 --> 8
    bar [4.87, 5.14, 5.11, 5.47, 6.03]
    line [6.48, 6.79, 6.35, 6.64, 7.26]
```

Cột biểu diễn trung bình, đường biểu diễn p90. Tiêu chí “Đủ mọi ý” chấm cả chi
tiết bổ sung trong kịch bản. Ở #2, hai câu về mức tối đa bỏ mức tối thiểu 12 tín
chỉ, một câu về F bỏ quy định cải thiện D/C và một câu cấm thi bỏ hệ quả điểm 0.

**Nhóm chọn #2 cho CP5.** So với #0, client chờ thêm khoảng 0,25 s trung bình
để có thêm 4 lượt đúng trọng tâm. #2 cũng có p90 phía bot thấp nhất. #3 đủ mọi
ý hơn một lượt nhưng bỏ sót một yêu cầu gia hạn. Ở #4, hybrid giúp bộ văn bản
đồng nghĩa tăng từ 3/12 lên 9/12, còn khi thoại, client chờ lâu hơn #2 khoảng
0,91 s. Với 14 lượt mỗi cấu hình và không lần nói chen nào, chưa thể kết luận
VAD 0,8 s giảm cắt lời. Cần thử lại câu ngập ngừng bằng mic ở CP5.

### Bài nâng cao E: cascade so với speech-to-speech

Tối 12/12/2026 (21:30–21:48), nhóm chạy chế độ realtime bằng đúng client aiortc, giọng hỏi
`sage` và 7 câu đã dùng ở CP4. Các tham số khác giữ như #2: `VAD_STOP_SECS=0.8`, `KB_TOP_K=2`,
keyword, giọng `marin`. Số liệu cascade lấy lại từ hai phiên #2 ở trên. Script
`tmp/khoi_bonus_e_analyze.py` ghép log server, log client và transcript theo từng câu hỏi.

Có hai độ trễ phía server, cùng tính từ lúc phát hết câu hỏi. **Âm thanh đầu** là lúc bot bắt
đầu phát tiếng. **Câu trả lời** là lúc bot bắt đầu đọc nội dung lấy từ tool. Hai mốc này lệch
nhau khi model realtime nói một câu đệm như "để mình tra tài liệu nhé" trước khi gọi tool.

| Cấu hình | ID phiên | Đúng trọng tâm | Đủ ý | Âm thanh đầu TB / p90 (s) | Câu trả lời TB / p90 (s) | Có câu đệm | USD / câu (ước tính) |
| --- | --- | ---: | ---: | --- | --- | ---: | ---: |
| Cascade #2 | `b7cbe49d`, `39b0dd2f` | 14/14 | 10/14 | 5,22 / 6,45 | 5,22 / 6,45 | 0/14 | 0,0079 |
| E0: realtime, prompt như cascade | `dd59aa46` | 7/7 | 6/7 | 2,36 / 3,40 | 5,93 / 7,49 | 6/7 | 0,0144 |
| E1: E0 + quy tắc tiếng Việt "không nói câu đệm" | `7989c7a2` | 7/7 | 5/7 | 2,69 / 4,88 | 6,57 / 8,09 | 6/7 | 0,0152 |
| **E2: E1 + chỉ dẫn tiếng Anh, chốt** | `81b7a3d8`, `a1df69e9` | **14/14** | **11/14** | **3,55 / 5,89** | **5,05 / 6,99** | **4/14** | **0,0144** |

```mermaid
xychart-beta
    title "Cascade #2 so với realtime: âm thanh đầu (cột) và câu trả lời (đường)"
    x-axis ["Cascade #2", "E0", "E1", "E2"]
    y-axis "Giây" 0 --> 8
    bar [5.22, 2.36, 2.69, 3.55]
    line [5.22, 5.93, 6.57, 5.05]
```

- **Latency.** Ở E0, model nói câu đệm ở 6/7 lượt rồi mới gọi tool. Câu đệm dài khoảng 4 s, và
  Pipecat chỉ cho model đọc kết quả tool sau khi bot nói xong câu đệm. Vì vậy âm thanh đầu đến
  sau 2,36 s nhưng câu trả lời thật đến sau 5,93 s, chậm hơn cascade. Quy tắc tiếng Việt ở E1 không
  có tác dụng. Thêm chỉ dẫn tiếng Anh ở E2 thì câu đệm giảm còn 4/14. Trong 10 lượt không có câu đệm,
  câu trả lời đến sau trung bình 4,20 s. Câu ngoài phạm vi và câu dài về học phí vẫn mất 5,7–5,9 s.
  Theo `LatencyObserver`, khoảng 3 s trong số đó là lúc smart-turn chờ chốt lượt (VAD dừng đến bot
  nói 4,8–5,0 s, hết lượt đến bot nói 1,8–2,0 s). Khâu này giống hệt cascade.
- **Chất lượng tiếng Việt.** Cascade đọc đúng câu chữ do `gpt-4.1-mini` viết. Theo bản chép lời
  câu bot nói, realtime có lúc đọc "3 chấm 2" thay vì "3 phẩy 2" và dùng từ lạ "chậm chẽ". Bản chép
  lời phụ phía người dùng nghe "tiền trường" thành "tiền trốn", "tiền trôn", "tiền trồn", nhưng model
  vẫn trả lời đúng mục gia hạn vì nó nghe âm thanh gốc. Độ tự nhiên của giọng cần người nghe chấm
  thêm ở CP5.
- **Grounding.** Cả 28 lượt realtime đều gọi đúng tool trước khi trả lời. Câu giải bóng đá luôn
  nhận `found=false` và bị từ chối. Mọi chi tiết trong câu trả lời đều có trong `faq.md` hoặc
  `schedule.json`. Với câu hỏi về hạn đăng ký, cả 4 phiên đều nói đúng còn 13 ngày nhưng không nêu ngày
  mở 14/12. Hai phiên còn diễn đạt sai: `dd59aa46` nói "từ ngày 25/12", `a1df69e9` gọi đợt đăng ký là
  "học kỳ 2 bắt đầu từ 14/12". Phiên `7989c7a2` có một lần bot nói chen vào lúc người hỏi ngập ngừng,
  vì model trả lời nhanh hơn khoảng ngừng 1 s. Cascade #2 không gặp lần nào.
- **Chi phí.** Đây là ước tính theo token ghi trong log và giá tham khảo ngày 12/12/2026: realtime
  mini $10 cho 1 triệu token âm thanh vào, $20 cho âm thanh ra, $0,60 và $2,40 cho văn bản; `gpt-4.1-mini`
  $0,40 và $1,60; STT $0,003 mỗi phút. TTS của cascade cũng dùng model realtime, nên âm thanh ra được
  tính theo số giây bot nói nhân 19,8 token/giây đo được ở realtime. Realtime đắt gấp khoảng 1,8 lần,
  chủ yếu vì mỗi phiên tốn khoảng $0,035 cho token âm thanh đầu vào, còn STT của cascade chỉ khoảng
  $0,0024.

**Nhóm giữ `PIPELINE_MODE=cascade` làm cấu hình chốt** và để realtime là tuỳ chọn. Realtime phát
tiếng sớm hơn 1,67 s nhưng câu trả lời thật chỉ sớm hơn 0,17 s, câu đệm vẫn còn ở 4/14 lượt,
chi phí cao gấp 1,8 lần và lỗi diễn đạt lịch học vụ khó kiểm soát hơn. Giới hạn của phép đo:
giọng hỏi là giọng tổng hợp, mỗi chế độ chỉ có 14 lượt, giá lấy từ trang tổng hợp bên ngoài chứ
không phải hoá đơn. Ở 21:47 phiên `a1df69e9` đang thử Bài D thì tài khoản hết credit (lỗi 429), nên
phần im lặng ở chế độ realtime mới có unit test, chưa đo trực tiếp.

## 5. Failure policy

| Tình huống | Hành vi mong muốn | Đã kiểm tra? |
| --- | --- | --- |
| Câu hỏi ngoài tài liệu | Từ chối lịch sự, gợi ý chủ đề khác | Có. Eval offline có 5/5 câu ngoài phạm vi nhận `found=false`. Câu giải bóng đá bị từ chối ở 10/10 phiên cascade CP4 và 4/4 phiên realtime. |
| STT nghe sai / câu mơ hồ | Hỏi lại một câu ngắn | Có. Phiên `e5c482a9`: STT nghe sai, bot hỏi lại ở câu 2 và 3. Phiên `2b0553f8` hỏi lại câu điểm F. Riêng phiên `9dc152c8`, STT nghe F thành "FT" lẫn chữ Hán, tool không tìm thấy, bot nói chưa có thông tin và xin người dùng nói rõ hơn chứ không đoán. |
| Người dùng ngắt lời | Bot dừng ngay, bỏ phần chưa nói, nghe và trả lời câu mới (`ALLOW_INTERRUPTIONS=true`) | Có. Realtime `dd59aa46`: 0,5 s sau khi người dùng nói chen, bot dừng (`interrupted: true`). Cascade CP5 `9d5bbb82`: nói chen 1,98 s sau khi bot bắt đầu trả lời; VAD bắt lúc 23:43:33.441, server phát `broadcasting interruption` cùng lúc, phần còn lại bị bỏ, bot trả lời câu học bổng. Video demo cũng có `botStoppedSpeaking` ngay khi nói chen. Điểm yếu: transcript cascade không ghi lượt trả lời bị ngắt. |
| Provider lỗi 401/429/timeout | Báo lỗi trước khi chạy nếu có thể. Khi đang chạy: không bịa, phiên không sập, ghi lỗi đã che key | Có cho 401 và 429, chưa thử timeout. `voice-agent check --online` báo `HTTP 401` với key sai. Phiên `58a96451` dùng key sai: bot im lặng ở cả hai câu, transcript có 20 dòng `provider_error` (key che thành `sk-***`). Phiên `a1df69e9` hết credit giữa chừng (429): log có ERROR, bot không nói. Điểm yếu: người dùng chỉ nghe im lặng, không có thông báo bằng giọng. |
| Người dùng im lặng lâu | Sau 15 s hỏi "Bạn còn câu hỏi nào không?", thêm 15 s nữa thì chào và tự kết thúc phiên | Có ở cascade. Phiên `acf44b3e` hỏi lại sau 14,999 s, chào và đóng kết nối sau 15,042 s. CP5 lặp lại đúng ở `eb8eb938` và `9d5bbb82` (client nghe câu nhắc sau 16,1 s vì cộng thời gian TTS, rồi server đóng kết nối). Realtime mới có unit test, vì lần thử trực tiếp (`a1df69e9`) trúng lúc hết credit. |

## 6. Reproducibility

- **Máy đo:** Windows 11 Home, Intel Core i5-1235U, RAM 15,7 GB, Wi-Fi Intel Wireless-AC 9560, kết
  nối tới OpenAI từ Việt Nam. Server WebRTC chạy trên `localhost:7860`. Thời gian đo ngày 12/12/2026
  (giờ Việt Nam): CP4 từ 19:42 đến 20:20, Bài nâng cao E từ 21:30 đến 21:48, CP5 qua OpenRouter từ
  23:10 đến 23:45.
- **Phần mềm:** Python 3.11.18 trong `.venv`, `pipecat-ai` 1.18.0, `openai` 3.68.0. CI GitHub Actions
  chạy Ubuntu với Python 3.12 (`ruff`, `pytest`, `voice-agent eval` với key giả).
- **Model:** STT `gpt-4o-mini-transcribe`, LLM `gpt-4.1-mini`, TTS `gpt-realtime-2.1-mini` giọng
  `marin`, embedding `text-embedding-3-small` (chỉ dùng khi `KB_RETRIEVAL_MODE` là embedding hoặc
  hybrid), realtime `gpt-realtime-2.1-mini`. CP5 gọi qua OpenRouter: `openai/gpt-4o-mini-transcribe`,
  `openai/gpt-4.1-mini` và TTS `google/gemini-3.8-flash-lite-tts` giọng `Kore` (mục 2).
- **Cấu hình:** `.env.example` liệt kê mọi biến. Cấu hình chốt #2 nằm ở
  [README](README.md#cấu-hình-cp4). Không commit `.env` và `logs/`.
- **Lệnh:**

  ```powershell
  pip install -e ".[dev]"            # trong .venv
  voice-agent check --online         # cấu hình và key
  voice-agent eval                   # retrieval offline: 100% (20/20)
  voice-agent run                    # cascade, mở http://localhost:7860/client
  $env:PIPELINE_MODE = "realtime"; voice-agent run   # Bài nâng cao E
  # CP5: thêm biến provider openrouter như README "Cấu hình CP5"
  voice-agent latency logs\transcript-<id>.jsonl     # mean, p50, p90
  ```

- **Cách đo latency:** `LatencyObserver` đo phía bot. Ở CP4 và Bài E, nhóm còn đo phía client
  bằng client aiortc chạy cùng máy, phát giọng hỏi tổng hợp `sage`. Script và audio của client chỉ
  nằm trên máy (thư mục `tmp/`, không nộp). Muốn đo lại thì hỏi bằng mic ở `/client` rồi chạy
  `voice-agent latency` trên transcript.
- **CP5:** cùng client aiortc hỏi 26 lượt bằng giọng tổng hợp `Puck` (Gemini TTS), có ghi lại tiếng
  bot từng câu và cho `gpt-4o-mini-transcribe` nghe lại, để so tiếng bot nói với câu trong
  transcript. Chi phí lấy từ mức đã dùng của key OpenRouter (`GET /api/v1/key`) trước và sau phiên.
