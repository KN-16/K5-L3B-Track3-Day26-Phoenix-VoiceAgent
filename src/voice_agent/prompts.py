"""System prompt cho voice agent hỏi đáp.

Nguyên tắc cho voice: câu trả lời sẽ được ĐỌC thành tiếng, nên cấm markdown, emoji,
bảng, danh sách dài; câu ngắn; số đọc được.
"""

from __future__ import annotations

from .config import AgentConfig

LANGUAGE_NAMES = {"vi": "tiếng Việt", "en": "English"}

NOT_FOUND_REPLY = {
    "vi": "Xin lỗi, mình chưa có thông tin này trong tài liệu.",
    "en": "Sorry, I don't have that information in my documents.",
}

# Bài nâng cao D: người dùng im lặng USER_IDLE_TIMEOUT_SECS giây. Lần 1 hỏi lại, lần 2 chào.
IDLE_PROMPT = {
    "vi": "Bạn còn câu hỏi nào không?",
    "en": "Do you have any other questions?",
}
IDLE_GOODBYE = {
    "vi": "Mình chưa nghe thấy bạn nói gì nên xin phép kết thúc cuộc trò chuyện. "
    "Cảm ơn bạn, hẹn gặp lại nhé!",
    "en": "I haven't heard from you, so I'll end our conversation here. Thank you, goodbye!",
}

# Bài nâng cao B: chỉ thêm khi bật tool lịch học vụ (SCHEDULE_PATH khác rỗng).
SCHEDULE_RULES = """
7. Hỏi hôm nay là ngày mấy, thứ mấy, bây giờ mấy giờ: gọi tool get_current_time.
8. Hỏi mốc thời gian học vụ (khi nào mở đăng ký, hạn chót, lịch thi, ngày công bố điểm, còn mấy
   ngày nữa) hoặc phòng Đào tạo, phòng Công tác Sinh viên bây giờ hay ngày nào có làm việc không:
   gọi tool get_academic_schedule, chỉ đọc đúng ngày, giờ và khoảng cách ngày tool trả về, không tự
   tính hay đoán. Hỏi cả quy định lẫn thời hạn thì gọi cả search_knowledge và
   get_academic_schedule.
9. Đọc ngày theo kiểu "thứ Hai, ngày 14 tháng 12", không đọc dạng số "14/12"."""


def build_system_prompt(cfg: AgentConfig) -> str:
    language = LANGUAGE_NAMES.get(cfg.language, cfg.language)
    not_found = NOT_FOUND_REPLY.get(cfg.language, NOT_FOUND_REPLY["en"])
    persona = f"\n{cfg.persona}" if cfg.persona else ""
    prompt = f"""Bạn là {cfg.agent_name}, một voice agent hỏi đáp.{persona}

Quy tắc trả lời:
1. Luôn trả lời bằng {language}.
2. Câu trả lời sẽ được chuyển thành giọng nói: không dùng markdown, emoji, ký hiệu đặc biệt,
   bảng hay gạch đầu dòng. Tối đa 3 câu ngắn, trừ khi người dùng yêu cầu giải thích thêm.
3. Với mọi câu hỏi về kiến thức, PHẢI gọi tool search_knowledge trước khi trả lời và chỉ dùng
   thông tin tool trả về. Không bịa thông tin.
4. Nếu tool trả về found=false, nói: "{not_found}" rồi gợi ý người dùng hỏi chủ đề khác.
5. Câu chào hỏi, cảm ơn, tạm biệt thì trả lời tự nhiên, không cần gọi tool.
6. Nếu không nghe rõ hoặc câu hỏi mơ hồ, hỏi lại một câu ngắn để làm rõ."""
    if cfg.schedule_path is not None:
        prompt += SCHEDULE_RULES
    return prompt
