# Báo cáo nộp bài

## Người nộp

- Họ tên và MSSV (hoặc tên nhóm): Nhóm Phoenix, gồm Lê Nguyễn Anh Khôi (2A202603755, trưởng nhóm),
  Lê Nguyễn Anh Nhân (2A202603838), Đinh Phúc Diên (2A202603876). Phân công trong [`TEAM.md`](../TEAM.md).
- Lớp (L3A / L3B): L3B
- Domain đã chọn: Trợ lý Học vụ Phoenix, hỏi đáp bằng giọng nói về quy chế đào tạo và thủ tục sinh
  viên (20 mục trong `knowledge/faq.md` và lịch học vụ trong `knowledge/schedule.json`).

## Video demo

Dài 1–2 phút, có đủ: một câu trả lời đúng, một câu ngoài phạm vi bị từ chối, một lần ngắt lời bot.
Đặt quyền *Bất kỳ ai có đường liên kết đều xem được*.

Link video: https://drive.google.com/file/d/1Dafd-jrtsHGhLd8fO0kg9-62wPx0w0gz/view

Video dài 1 phút 42 giây, quay ngày 12/12/2026 với cấu hình CP5 (provider OpenRouter, TTS Gemini, xem
`ARCHITECTURE.md` mục 2). Ba tình huống: hỏi số tín chỉ tối đa (trả lời 12 / 24 / 28 theo tài liệu), hỏi
thời tiết Hà Nội (bị từ chối), nói chen khi bot đang đọc điều kiện tốt nghiệp (bot dừng, trả lời câu
mới về học bổng).

## Khai báo sử dụng AI

| Công cụ | Dùng cho phần nào |
| --- | --- |
| Claude Code (Anthropic) | Cả ba thành viên dùng làm trợ lý lập trình. Gợi ý code và unit test cho bài nâng cao A–E, viết script đo tự động (để trong máy, không nộp), soạn nháp tài liệu (`ARCHITECTURE.md`, `docs/EVALUATION.md`, `TEAM.md`, `README.md`). Nhóm tự chạy và kiểm tra mọi lệnh, tự chấm từng câu trả lời của bot và tự chọn cấu hình. |
| OpenAI TTS (giọng `sage`) | Tạo giọng hỏi tổng hợp để client WebRTC tự động hỏi 7 câu ở CP4 và bài nâng cao E. Đây là đầu vào thử nghiệm, không phải nội dung bài làm. |
| OpenAI `gpt-4.1-mini`, `gpt-4o-mini-transcribe`, `gpt-realtime-2.1-mini`, `text-embedding-3-small` | Các model chạy bên trong voice agent (STT, LLM, TTS, realtime, embedding). Đây là thành phần của sản phẩm, không dùng để viết bài. |
| OpenRouter: `openai/gpt-4.1-mini`, `openai/gpt-4o-mini-transcribe`, `google/gemini-3.8-flash-lite-tts` | Ở CP5 và video demo, tài khoản OpenAI hết credit nên agent gọi cùng LLM, STT qua OpenRouter (provider `openrouter`). OpenRouter không có `gpt-realtime-2.1-mini`, nên TTS đổi sang Gemini giọng `Kore`. Phiên CP5 đầu dùng `gpt-audio-mini` bị đọc kèm câu bịa nên bỏ (EVALUATION mục 4). Đây là thành phần của sản phẩm. |
| Google `gemini-3.8-flash-lite-tts` qua OpenRouter (giọng `Puck`) | Tạo giọng hỏi tổng hợp cho 26 lượt hỏi tự động ở CP5. Lần đầu nhóm thử `gpt-audio-mini` giọng `sage`, nhưng model này hay tự trả lời câu hỏi thay vì đọc, nên bỏ. Đây là đầu vào thử nghiệm. |

Không dùng AI thì ghi "Không sử dụng".
