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

## 2. Thành phần và cấu hình chốt

| Thành phần | Provider / model | Tham số chính | Lý do chọn |
| --- | --- | --- | --- |
| STT | OpenAI `gpt-4o-mini-transcribe` | `AGENT_LANGUAGE=vi` | TTFB trung bình 1,63 s ở #2. Đổi sang bản lớn ở #3 vẫn gặp lỗi với câu ngập ngừng. |
| LLM | OpenAI `gpt-4.1-mini` | `LLM_TEMPERATURE=0.2`, `LLM_MAX_TOKENS=150` | Cả hai lần hỏi về tốt nghiệp ở #2 đều đủ điều kiện học vụ và chuẩn tiếng Anh. |
| TTS | OpenAI `gpt-realtime-2.1-mini` | `TTS_VOICE=marin`, `TTS_SPEED=1.0` | Dùng cùng giọng và tốc độ trong cả 5 cấu hình để so sánh. TTFB trung bình ở #2 là 0,33 s. |
| VAD / turn-taking | Silero VAD và smart-turn v3 | `VAD_STOP_SECS=0.8`, `VAD_CONFIDENCE=0.7`, `ALLOW_INTERRUPTIONS=true`, `USER_IDLE_TIMEOUT_SECS=15` | Ở #2, 3/14 lượt phải chờ hết 3 s. Khi im lặng, bot hỏi lại một lần rồi chào và đóng phiên nếu người dùng vẫn im lặng. |
| Knowledge base | 20 mục trong [FAQ](knowledge/faq.md) | `KB_RETRIEVAL_MODE=keyword`, `KB_TOP_K=2`, `KB_MIN_SCORE=0.2` | Đạt 20/20 câu đánh giá văn bản và không cần gọi thêm API tìm kiếm. |
| Lịch học vụ | 13 mốc và giờ tiếp sinh viên của hai phòng | `SCHEDULE_PATH=knowledge/schedule.json`, UTC+7 | Tính số ngày còn lại theo ngày hỏi. Ví dụ ngày 12/12/2026 còn 13 ngày đến hạn 25/12. |

Đây là cấu hình **#2** dùng cho CP5. Xem [cách chạy bằng PowerShell](README.md#cấu-hình-cp4).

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

## 5. Failure policy

| Tình huống | Hành vi mong muốn | Đã kiểm tra? |
| --- | --- | --- |
| Câu hỏi ngoài tài liệu | Từ chối lịch sự, gợi ý chủ đề khác | TODO |
| STT nghe sai / câu mơ hồ | Hỏi lại một câu ngắn | TODO |
| Người dùng ngắt lời | TODO | TODO |
| Provider lỗi 401/429/timeout | TODO | TODO |
| Người dùng im lặng lâu | TODO | TODO |

## 6. Reproducibility

TODO: phiên bản Python, `pipecat-ai`, model, lệnh chạy, phần cứng/mạng khi đo latency.
