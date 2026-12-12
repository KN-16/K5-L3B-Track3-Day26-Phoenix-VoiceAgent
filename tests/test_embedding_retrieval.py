"""Bài nâng cao A: retrieval bằng embedding / hybrid, cache vector và tự quay về keyword.

Không gọi mạng: embedder giả gán mỗi "chủ đề" một chiều của vector, nên hai câu khác chữ nhưng
cùng chủ đề (vd: "tiền trường" và "học phí") có cosine cao, đúng điều keyword không làm được.
"""

from __future__ import annotations

import inspect
import json
from types import SimpleNamespace

import pytest

from voice_agent.cli import main
from voice_agent.config import PROJECT_ROOT, ConfigError, load_config
from voice_agent.knowledge import (
    EmbeddingCache,
    EmbeddingError,
    EmbeddingKnowledgeBase,
    KnowledgeBase,
    cosine_similarity,
    embedding_score,
    entry_text,
    load_knowledge_base,
    normalize,
    openai_embedder,
    parse_markdown,
)
from voice_agent.tools import search_knowledge

KB_TEXT = """# KB thử
## Học phí mỗi học kỳ là bao nhiêu?
Học phí tính theo số tín chỉ đăng ký.

## Phúc khảo bài thi như thế nào?
Nộp đơn trong 7 ngày kể từ khi công bố điểm.

## Thư viện mở cửa lúc mấy giờ?
Thư viện mở từ 7 giờ đến 21 giờ các ngày trong tuần.
"""
TUITION, APPEAL, LIBRARY = (
    "Học phí mỗi học kỳ là bao nhiêu?",
    "Phúc khảo bài thi như thế nào?",
    "Thư viện mở cửa lúc mấy giờ?",
)
TOPICS = {
    0: ("hoc phi", "tien truong"),
    1: ("phuc khao", "cham lai"),
    2: ("thu vien", "muon sach"),
}


def concept_vector(text: str) -> list[float]:
    words = normalize(text)
    # Chiều cuối là phần chung: câu nào cũng hơi giống nhau, như embedding thật.
    vector = [0.0, 0.0, 0.0, 0.3]
    for dim, phrases in TOPICS.items():
        if any(p in words for p in phrases):
            vector[dim] = 1.0
    return vector


class FakeEmbedder:
    def __init__(self, fail: bool = False):
        self.calls: list[list[str]] = []
        self.fail = fail

    def __call__(self, texts):
        self.calls.append(list(texts))
        if self.fail:
            raise EmbeddingError("APIConnectionError")
        return [concept_vector(t) for t in texts]

    @property
    def texts(self) -> list[str]:
        return [t for call in self.calls for t in call]


@pytest.fixture
def entries():
    return parse_markdown(KB_TEXT)


@pytest.fixture
def kb_env(base_env, tmp_path):
    path = tmp_path / "faq.md"
    path.write_text(KB_TEXT, encoding="utf-8")
    return {
        **base_env,
        "KNOWLEDGE_PATH": str(path),
        "EMBEDDING_CACHE_PATH": str(tmp_path / "embedding-cache.json"),
    }


def top(kb, query, **kwargs):
    hits = kb.search(query, **kwargs)
    return hits[0].entry.question if hits else None


# ------------------------------------------------------------------ cấu hình
def test_retrieval_mode_defaults_to_keyword(base_env):
    cfg = load_config(base_env)
    cfg.validate()
    assert cfg.kb_retrieval_mode == "keyword"
    assert cfg.embedding_model == "text-embedding-3-small"
    assert cfg.embedding_cache_path == PROJECT_ROOT / "logs" / "embedding-cache.json"


def test_retrieval_mode_is_case_insensitive_and_validated(base_env):
    cfg = load_config({**base_env, "KB_RETRIEVAL_MODE": "Hybrid"})
    cfg.validate()
    assert cfg.kb_retrieval_mode == "hybrid"
    assert cfg.summary()["retrieval"] == "hybrid (text-embedding-3-small)"
    with pytest.raises(ConfigError, match="KB_RETRIEVAL_MODE"):
        load_config({**base_env, "KB_RETRIEVAL_MODE": "semantic"}).validate()


# ------------------------------------------------------------------ điểm
def test_cosine_similarity():
    assert cosine_similarity([1.0, 0.0], [0.0, 1.0]) == 0.0
    assert cosine_similarity([1.0, 1.0], [2.0, 2.0]) == pytest.approx(1.0)
    assert cosine_similarity([0.0, 0.0], [1.0, 0.0]) == 0.0


def test_embedding_score_maps_cosine_to_same_scale_as_keyword():
    assert embedding_score(1.0, floor=0.3) == 1.0
    assert embedding_score(0.65, floor=0.3) == pytest.approx(0.5)
    assert embedding_score(0.3, floor=0.3) == 0.0
    assert embedding_score(0.1, floor=0.3) == 0.0  # không âm


# ------------------------------------------------------------------ tìm kiếm
def test_embedding_finds_synonym_that_keyword_misses(entries):
    keyword = KnowledgeBase(entries)
    semantic = EmbeddingKnowledgeBase(entries, FakeEmbedder())
    assert top(keyword, "tiền trường đóng khi nào", min_score=0.2) is None
    assert top(semantic, "tiền trường đóng khi nào", min_score=0.2) == TUITION
    assert semantic.mode == "embedding"


def test_out_of_scope_question_stays_not_found(entries):
    semantic = EmbeddingKnowledgeBase(entries, FakeEmbedder())
    assert semantic.search("hôm nay trời mưa không", min_score=0.2) == []


def test_search_respects_top_k_and_min_score(entries):
    semantic = EmbeddingKnowledgeBase(entries, FakeEmbedder(), floor=0.0)
    hits = semantic.search("học phí và phúc khảo", top_k=3)
    assert [h.entry.question for h in hits][:2] in ([TUITION, APPEAL], [APPEAL, TUITION])
    assert all(a.score >= b.score for a, b in zip(hits, hits[1:], strict=False))
    assert len(semantic.search("học phí và phúc khảo", top_k=1)) == 1
    assert all(h.score >= 0.6 for h in semantic.search("học phí", top_k=3, min_score=0.6))


def test_hybrid_is_average_of_keyword_and_embedding(entries):
    keyword = KnowledgeBase(entries)
    semantic = EmbeddingKnowledgeBase(entries, FakeEmbedder())
    hybrid = EmbeddingKnowledgeBase(entries, FakeEmbedder(), mode="hybrid")
    query = "học phí đóng bao nhiêu tiền trường"

    def scores(kb):
        return {h.entry.question: h.score for h in kb.search(query, top_k=len(entries))}

    kw, emb, mixed = scores(keyword), scores(semantic), scores(hybrid)
    assert mixed, "hybrid phải tìm thấy ít nhất một mục"
    for question, score in mixed.items():
        expected = 0.5 * kw.get(question, 0.0) + 0.5 * emb.get(question, 0.0)
        assert score == pytest.approx(expected)
    assert hybrid.mode == "hybrid" and top(hybrid, query) == TUITION


def test_interface_unchanged_for_tools_and_eval(entries, kb_env):
    """tools.py và evaluation.py gọi ``kb.search(query, top_k, min_score)`` như cũ."""
    semantic = EmbeddingKnowledgeBase(entries, FakeEmbedder())
    assert isinstance(semantic, KnowledgeBase)
    assert inspect.signature(EmbeddingKnowledgeBase.search) == inspect.signature(
        KnowledgeBase.search
    )
    result = search_knowledge(semantic, load_config(kb_env), "tiền trường")
    assert result["found"] is True and result["results"][0]["question"] == TUITION


def test_query_with_only_stopwords_returns_nothing(entries):
    embed = FakeEmbedder()
    semantic = EmbeddingKnowledgeBase(entries, embed)
    assert semantic.search("là gì vậy") == []
    assert len(embed.calls) == 1  # chỉ lần embed các mục lúc khởi tạo


def test_unknown_mode_rejected(entries):
    with pytest.raises(ValueError):
        EmbeddingKnowledgeBase(entries, FakeEmbedder(), mode="keyword")


# ------------------------------------------------------------------ cache
def test_entry_vectors_cached_on_disk(entries, tmp_path):
    path = tmp_path / "cache.json"
    first = FakeEmbedder()
    EmbeddingKnowledgeBase(entries, first, cache=EmbeddingCache(path, "m1"))
    assert first.texts == [entry_text(e) for e in entries]  # miss: embed cả 3 mục
    assert path.is_file()

    second = FakeEmbedder()
    kb = EmbeddingKnowledgeBase(entries, second, cache=EmbeddingCache(path, "m1"))
    assert second.calls == []  # hit: lần chạy sau không gọi API cho các mục
    assert top(kb, "tiền trường") == TUITION


def test_changing_model_or_entry_recomputes_only_what_changed(entries, tmp_path):
    path = tmp_path / "cache.json"
    EmbeddingKnowledgeBase(entries, FakeEmbedder(), cache=EmbeddingCache(path, "m1"))

    other_model = FakeEmbedder()
    EmbeddingKnowledgeBase(entries, other_model, cache=EmbeddingCache(path, "m2"))
    assert len(other_model.texts) == 3

    edited = parse_markdown(KB_TEXT.replace("21 giờ", "22 giờ"))
    after_edit = FakeEmbedder()
    EmbeddingKnowledgeBase(edited, after_edit, cache=EmbeddingCache(path, "m1"))
    assert after_edit.texts == [entry_text(edited[2])]


def test_user_questions_are_not_written_to_disk(entries, tmp_path):
    path = tmp_path / "cache.json"
    embed = FakeEmbedder()
    kb = EmbeddingKnowledgeBase(entries, embed, cache=EmbeddingCache(path, "m1"))
    kb.search("em muốn hỏi tiền trường")
    kb.search("em muốn hỏi tiền trường")
    assert embed.calls[1:] == [["em muốn hỏi tiền trường"]]  # lần hai lấy từ bộ nhớ
    assert len(json.loads(path.read_text(encoding="utf-8"))["vectors"]) == len(entries)


def test_corrupt_cache_file_is_ignored(entries, tmp_path):
    path = tmp_path / "cache.json"
    path.write_text("{hỏng", encoding="utf-8")
    embed = FakeEmbedder()
    kb = EmbeddingKnowledgeBase(entries, embed, cache=EmbeddingCache(path, "m1"))
    assert len(embed.texts) == 3 and top(kb, "phúc khảo") == APPEAL
    assert json.loads(path.read_text(encoding="utf-8"))["version"] == 1


def test_unwritable_cache_keeps_vectors_in_memory(entries, tmp_path):
    blocked = tmp_path / "file"
    blocked.write_text("file", encoding="utf-8")
    cache = EmbeddingCache(blocked / "cache.json", "m1")
    kb = EmbeddingKnowledgeBase(entries, FakeEmbedder(), cache=cache)
    assert top(kb, "tiền trường") == TUITION


def test_mismatched_cached_dimensions_fall_back_to_keyword(entries, tmp_path):
    cache = EmbeddingCache(tmp_path / "cache.json", "m1")
    cache.put({entry_text(entries[0]): [1.0]}, persist=True)
    kb = EmbeddingKnowledgeBase(entries, FakeEmbedder(), cache=cache)
    assert kb.search("học phí") == KnowledgeBase(entries).search("học phí")


# ------------------------------------------------------------------ tự quay về keyword
def test_keyword_mode_never_calls_embedding(kb_env):
    embed = FakeEmbedder()
    kb = load_knowledge_base(load_config(kb_env), embedder=embed)
    assert type(kb) is KnowledgeBase and kb.mode == "keyword" and embed.calls == []


@pytest.mark.parametrize("mode", ["embedding", "hybrid"])
def test_load_knowledge_base_builds_requested_mode(kb_env, mode):
    cfg = load_config({**kb_env, "KB_RETRIEVAL_MODE": mode})
    kb = load_knowledge_base(cfg, embedder=FakeEmbedder())
    assert kb.mode == mode
    assert cfg.embedding_cache_path.is_file()


def test_falls_back_to_keyword_when_embedding_api_fails(kb_env):
    cfg = load_config({**kb_env, "KB_RETRIEVAL_MODE": "embedding"})
    kb = load_knowledge_base(cfg, embedder=FakeEmbedder(fail=True))
    assert type(kb) is KnowledgeBase and kb.mode == "keyword"


@pytest.mark.parametrize("mode", ["embedding", "hybrid"])
@pytest.mark.parametrize("key", ["", "sk-replace_me", "sk-ci-placeholder-not-used"])
def test_falls_back_to_keyword_without_real_key(kb_env, monkeypatch, mode, key):
    def must_not_call(*args, **kwargs):
        raise AssertionError("không được gọi API khi key là placeholder")

    monkeypatch.setattr("voice_agent.knowledge.openai_embedder", must_not_call)
    cfg = load_config({**kb_env, "KB_RETRIEVAL_MODE": mode, "OPENAI_API_KEY": key})
    assert load_knowledge_base(cfg).mode == "keyword"


def test_single_failed_query_uses_keyword_for_that_question(entries):
    embed = FakeEmbedder()
    semantic = EmbeddingKnowledgeBase(entries, embed)
    embed.fail = True  # vd: mất mạng giữa phiên
    keyword = KnowledgeBase(entries)
    assert semantic.search("học phí bao nhiêu") == keyword.search("học phí bao nhiêu")


def test_wrong_number_of_vectors_is_an_embedding_error(entries):
    with pytest.raises(EmbeddingError):
        EmbeddingKnowledgeBase(entries, lambda texts: [[1.0, 0.0]])


# ------------------------------------------------------------------ OpenAI embedder
class FakeOpenAI:
    """Thay ``openai.OpenAI``: không gọi mạng."""

    error: Exception | None = None

    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.embeddings = self

    def create(self, model, input):
        if FakeOpenAI.error is not None:
            raise FakeOpenAI.error
        # API trả kèm ``index``; thứ tự trong list không được đảm bảo.
        data = [SimpleNamespace(index=i, embedding=[float(i), 1.0]) for i in range(len(input))]
        return SimpleNamespace(data=list(reversed(data)))


def test_openai_embedder_keeps_input_order(monkeypatch):
    FakeOpenAI.error = None
    monkeypatch.setattr("openai.OpenAI", FakeOpenAI)
    embed = openai_embedder("sk-test-not-a-real-key", "text-embedding-3-small")
    assert embed(["a", "b", "c"]) == [[0.0, 1.0], [1.0, 1.0], [2.0, 1.0]]


def test_openai_errors_never_include_the_api_key(monkeypatch):
    secret = "sk-proj-SECRET1234567890"
    error = RuntimeError(f"Incorrect API key provided: {secret}")
    error.status_code = 401
    FakeOpenAI.error = error
    monkeypatch.setattr("openai.OpenAI", FakeOpenAI)
    try:
        with pytest.raises(EmbeddingError) as exc:
            openai_embedder(secret, "text-embedding-3-small")(["học phí"])
    finally:
        FakeOpenAI.error = None
    assert str(exc.value) == "RuntimeError (HTTP 401)"
    assert "SECRET" not in str(exc.value)


# ------------------------------------------------------------------ CLI
def use_config(monkeypatch, env):
    monkeypatch.setattr("voice_agent.cli.load_config", lambda: load_config(env))


def test_cli_mode_flag_overrides_env(kb_env, monkeypatch, capsys):
    use_config(monkeypatch, kb_env)  # .env thử nghiệm: keyword
    monkeypatch.setattr("voice_agent.knowledge.openai_embedder", lambda *a, **k: FakeEmbedder())
    assert main(["ask", "--mode", "embedding", "tiền", "trường"]) == 0
    out = capsys.readouterr().out
    assert "Retrieval mode: embedding [text-embedding-3-small]" in out
    assert TUITION in out


def test_cli_reports_fallback(kb_env, monkeypatch, capsys, tmp_path):
    use_config(monkeypatch, {**kb_env, "OPENAI_API_KEY": "sk-replace_me"})
    cases = tmp_path / "cases.json"
    cases.write_text(json.dumps([{"question": "học phí", "expect": TUITION}]), "utf-8")
    assert main(["eval", "--mode", "hybrid", "--path", str(cases)]) == 0
    out = capsys.readouterr().out
    assert "Retrieval mode: keyword [text-embedding-3-small] (không gọi được embedding" in out
    assert "Retrieval accuracy: 100% (1/1)" in out


def test_cli_default_output_unchanged_in_keyword_mode(kb_env, monkeypatch, capsys):
    use_config(monkeypatch, kb_env)
    assert main(["ask", "học", "phí"]) == 0
    assert "Retrieval mode" not in capsys.readouterr().out
