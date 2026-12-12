"""Knowledge base dạng Markdown + tìm kiếm từ khoá đơn giản (không cần embedding).

Định dạng file (xem knowledge/faq.md)::

    # Tiêu đề tuỳ ý (bỏ qua)

    ## Câu hỏi 1?
    Câu trả lời 1, có thể nhiều dòng.

    ## Câu hỏi 2?
    ...

Tìm kiếm chuẩn hoá tiếng Việt (bỏ dấu, chữ thường) và so khớp unigram + bigram âm tiết,
nên "do tre la gi" vẫn khớp với "Độ trễ là gì?". Đây là baseline: học viên có thể
thay bằng embedding/RAG trong bài nâng cao, miễn giữ nguyên interface ``search``.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import threading
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from loguru import logger

from .config import PLACEHOLDER_KEYS

if TYPE_CHECKING:
    from .config import AgentConfig

# Âm tiết quá phổ biến, không mang nghĩa khi so khớp (đã bỏ dấu).
_STOPWORD_TEXT = (
    "la gi cua va co khong the nao nhu cho voi duoc mot cac nhung toi minh ban "
    "em anh chi a oi nhe ha vay thi ma de o tai sao bao nhieu hay lam ra"
)
STOPWORDS = frozenset(_STOPWORD_TEXT.split(" "))

QUESTION_WEIGHT = 1.0
ANSWER_WEIGHT = 0.6


@dataclass(frozen=True)
class Entry:
    question: str
    answer: str


@dataclass(frozen=True)
class Hit:
    entry: Entry
    score: float

    def as_dict(self) -> dict[str, object]:
        return {
            "question": self.entry.question,
            "answer": self.entry.answer,
            "score": round(self.score, 3),
        }


class KnowledgeBaseError(ValueError):
    pass


def normalize(text: str) -> str:
    """Chữ thường, bỏ dấu tiếng Việt, chỉ giữ chữ/số/khoảng trắng."""
    text = text.lower().replace("đ", "d")
    text = unicodedata.normalize("NFD", text)
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def ngrams(text: str) -> set[str]:
    tokens = [t for t in normalize(text).split() if t not in STOPWORDS]
    grams = set(tokens)
    grams.update(f"{a} {b}" for a, b in zip(tokens, tokens[1:], strict=False))
    return grams


def parse_markdown(text: str) -> list[Entry]:
    entries: list[Entry] = []
    question: str | None = None
    body: list[str] = []

    def flush() -> None:
        if question is None:
            return
        answer = "\n".join(body).strip()
        if not answer:
            raise KnowledgeBaseError(f"Câu hỏi không có câu trả lời: {question!r}")
        entries.append(Entry(question=question, answer=answer))

    for line in text.splitlines():
        if line.startswith("## "):
            flush()
            question = line[3:].strip()
            body = []
            if not question:
                raise KnowledgeBaseError("Có heading '## ' rỗng")
        elif line.startswith("# ") or question is None:
            continue
        else:
            body.append(line)
    flush()
    return entries


class KnowledgeBase:
    mode = "keyword"

    def __init__(self, entries: list[Entry]):
        if not entries:
            raise KnowledgeBaseError("Knowledge base rỗng: cần ít nhất một mục '## Câu hỏi'")
        self.entries = entries
        self._index = [(e, ngrams(e.question), ngrams(e.answer)) for e in entries]
        # IDF: n-gram xuất hiện ở ít mục thì quan trọng hơn. N-gram không có trong tài liệu
        # nhận trọng số cao nhất, nên câu hỏi ngoài phạm vi sẽ có điểm thấp.
        df: dict[str, int] = {}
        for _, q_grams, a_grams in self._index:
            for gram in q_grams | a_grams:
                df[gram] = df.get(gram, 0) + 1
        n = len(entries)
        self._idf = {g: math.log(1 + n / c) for g, c in df.items()}
        self._max_idf = math.log(1 + n)

    @classmethod
    def from_file(cls, path: Path) -> KnowledgeBase:
        return cls(parse_markdown(Path(path).read_text(encoding="utf-8")))

    def __len__(self) -> int:
        return len(self.entries)

    def search(self, query: str, top_k: int = 3, min_score: float = 0.0) -> list[Hit]:
        """Trả về tối đa ``top_k`` mục có điểm >= ``min_score``, điểm giảm dần.

        Điểm nằm trong [0, 1]: tổng trọng số IDF của n-gram câu hỏi khớp với mục
        (khớp ở heading tính nặng hơn khớp ở câu trả lời), chia cho tổng trọng số của
        mọi n-gram trong câu hỏi. Hoà điểm thì ưu tiên mục có heading cụ thể hơn.
        """
        query_grams = ngrams(query)
        if not query_grams:
            return []
        weights = {g: self._idf.get(g, self._max_idf) for g in query_grams}
        denominator = sum(weights.values())
        ranked: list[tuple[float, float, Hit]] = []
        for entry, q_grams, a_grams in self._index:
            total = 0.0
            for gram, weight in weights.items():
                if gram in q_grams:
                    total += QUESTION_WEIGHT * weight
                elif gram in a_grams:
                    total += ANSWER_WEIGHT * weight
            score = total / denominator
            if score > 0 and score >= min_score:
                coverage = len(q_grams & query_grams) / len(q_grams) if q_grams else 0.0
                ranked.append((score, coverage, Hit(entry, score)))
        ranked.sort(key=lambda t: (t[0], t[1]), reverse=True)
        return [hit for _, _, hit in ranked[:top_k]]


# ---------------------------------------------------------- bài nâng cao A: embedding
# So khớp theo độ gần nghĩa của vector (OpenAI text-embedding-3-small) thay cho từ khoá, giữ
# nguyên interface ``search(query, top_k, min_score) -> list[Hit]`` nên tools.py và
# evaluation.py không phải đổi. Vector của các mục được cache ra file; vector câu hỏi chỉ giữ
# trong bộ nhớ (không lưu câu người dùng nói xuống đĩa).

# Câu ngoài phạm vi vẫn có cosine 0.26–0.49 với mục gần nhất (đo thật, text-embedding-3-small),
# nên đổi cosine sang thang [0, 1] với điểm 0 tại EMBEDDING_SCORE_FLOOR để dùng chung ngưỡng
# KB_MIN_SCORE với keyword. 0.25 = floor thấp nhất mà hybrid vẫn loại hết câu ngoài phạm vi của
# eval/questions.json (chỉ hiệu chỉnh trên bộ này; bộ câu đồng nghĩa dùng để kiểm tra riêng).
EMBEDDING_SCORE_FLOOR = 0.25
HYBRID_KEYWORD_WEIGHT = 0.5

Embedder = Callable[[Sequence[str]], list[list[float]]]


class EmbeddingError(RuntimeError):
    """Không lấy được embedding: thiếu key, lỗi mạng hoặc API trả lỗi."""


def cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


def embedding_score(cosine: float, floor: float = EMBEDDING_SCORE_FLOOR) -> float:
    return min(1.0, max(0.0, (cosine - floor) / (1.0 - floor)))


def entry_text(entry: Entry) -> str:
    """Văn bản đem đi embed cho một mục: heading + câu trả lời."""
    return f"{entry.question}\n{entry.answer}"


class EmbeddingCache:
    """Cache vector theo sha256(model + văn bản): đổi nội dung hoặc model thì tự tính lại."""

    def __init__(self, path: Path | None, model: str):
        self.path = Path(path) if path else None
        self.model = model
        self._lock = threading.Lock()
        self._memory: dict[str, list[float]] = {}
        self._disk: dict[str, list[float]] = self._load()

    def _key(self, text: str) -> str:
        return hashlib.sha256(f"{self.model}\n{text}".encode()).hexdigest()

    def _load(self) -> dict[str, list[float]]:
        if self.path is None or not self.path.is_file():
            return {}
        try:
            vectors = json.loads(self.path.read_text(encoding="utf-8")).get("vectors", {})
        except (OSError, ValueError, AttributeError):
            vectors = None
        if not isinstance(vectors, dict):
            logger.warning("Bỏ qua cache embedding hỏng: {}", self.path)
            return {}
        return {
            key: vector
            for key, vector in vectors.items()
            if isinstance(vector, list)
            and vector
            and all(type(x) in (int, float) and -math.inf < x < math.inf for x in vector)
        }

    def get(self, text: str) -> list[float] | None:
        key = self._key(text)
        return self._memory[key] if key in self._memory else self._disk.get(key)

    def put(self, vectors: dict[str, list[float]], *, persist: bool) -> None:
        with self._lock:
            target = self._disk if persist else self._memory
            for text, vector in vectors.items():
                target[self._key(text)] = [round(x, 6) for x in vector]
            if persist and self.path is not None:
                try:
                    self.path.parent.mkdir(parents=True, exist_ok=True)
                    tmp = self.path.with_name(self.path.name + ".tmp")
                    payload = {"version": 1, "vectors": self._disk}
                    tmp.write_text(json.dumps(payload), encoding="utf-8")
                    os.replace(tmp, self.path)
                except OSError:
                    logger.warning("Không ghi được cache embedding, chỉ giữ vector trong bộ nhớ")


def openai_embedder(api_key: str, model: str, *, timeout: float = 10.0) -> Embedder:
    from openai import OpenAI

    client = OpenAI(api_key=api_key, timeout=timeout, max_retries=1)

    def embed(texts: Sequence[str]) -> list[list[float]]:
        try:
            response = client.embeddings.create(model=model, input=list(texts))
        except Exception as exc:  # lỗi mạng, 401, 429... đều quy về EmbeddingError
            # Chỉ ghi loại lỗi và mã HTTP: thông báo gốc có thể chứa một phần API key.
            status = getattr(exc, "status_code", None)
            reason = type(exc).__name__ + (f" (HTTP {status})" if status else "")
            raise EmbeddingError(reason) from exc
        ordered = sorted(response.data, key=lambda item: item.index)
        return [list(item.embedding) for item in ordered]

    return embed


class EmbeddingKnowledgeBase(KnowledgeBase):
    """Tìm theo độ gần nghĩa (``embedding``) hoặc trộn với điểm từ khoá (``hybrid``)."""

    def __init__(
        self,
        entries: list[Entry],
        embed: Embedder,
        *,
        mode: str = "embedding",
        cache: EmbeddingCache | None = None,
        floor: float = EMBEDDING_SCORE_FLOOR,
        keyword_weight: float = HYBRID_KEYWORD_WEIGHT,
    ):
        if mode not in ("embedding", "hybrid"):
            raise ValueError(f"mode phải là 'embedding' hoặc 'hybrid', nhận {mode!r}")
        super().__init__(entries)
        self.mode = mode
        self._embed = embed
        self._cache = cache or EmbeddingCache(None, "in-memory")
        self._floor = floor
        self._keyword_weight = keyword_weight
        self._vectors = self._vectors_for([entry_text(e) for e in self.entries], persist=True)

    def _vectors_for(self, texts: list[str], *, persist: bool) -> list[list[float]]:
        missing = [t for t in dict.fromkeys(texts) if self._cache.get(t) is None]
        if missing:
            vectors = self._embed(missing)
            if len(vectors) != len(missing):
                raise EmbeddingError(f"Nhận {len(vectors)} vector cho {len(missing)} văn bản")
            self._cache.put(dict(zip(missing, vectors, strict=True)), persist=persist)
        return [self._cache.get(t) for t in texts]

    def cosine_scores(self, query: str) -> list[float]:
        """Cosine giữa câu hỏi và từng mục (theo thứ tự ``entries``), chưa đổi thang."""
        [vector] = self._vectors_for([query], persist=False)
        if any(len(v) != len(vector) for v in self._vectors):
            raise EmbeddingError("Kích thước vector câu hỏi và tài liệu khác nhau")
        return [cosine_similarity(vector, v) for v in self._vectors]

    def search(self, query: str, top_k: int = 3, min_score: float = 0.0) -> list[Hit]:
        if not ngrams(query):
            return []
        try:
            scores = [embedding_score(c, self._floor) for c in self.cosine_scores(query)]
        except EmbeddingError as exc:
            logger.warning("Embedding lỗi ({}), tạm dùng tìm từ khoá cho câu này", exc)
            return super().search(query, top_k, min_score)
        if self.mode == "hybrid":
            keyword = {id(h.entry): h.score for h in super().search(query, top_k=len(self))}
            w = self._keyword_weight
            scores = [
                w * keyword.get(id(e), 0.0) + (1 - w) * s
                for e, s in zip(self.entries, scores, strict=True)
            ]
        hits = [
            Hit(e, s) for e, s in zip(self.entries, scores, strict=True) if s > 0 and s >= min_score
        ]
        hits.sort(key=lambda h: h.score, reverse=True)
        return hits[:top_k]


def load_knowledge_base(cfg: AgentConfig, *, embedder: Embedder | None = None) -> KnowledgeBase:
    """KB theo ``KB_RETRIEVAL_MODE``. Không có key thật hoặc lỗi mạng thì tự quay về keyword,
    nên CI (offline, key giả) luôn chạy được."""
    entries = parse_markdown(Path(cfg.knowledge_path).read_text(encoding="utf-8"))
    mode = cfg.kb_retrieval_mode
    if mode == "keyword":
        return KnowledgeBase(entries)
    if embedder is None:
        key = cfg.api_key("openai").strip()
        if key in PLACEHOLDER_KEYS or key.startswith("sk-ci-placeholder"):
            logger.warning("KB_RETRIEVAL_MODE={} cần OPENAI_API_KEY thật → dùng keyword", mode)
            return KnowledgeBase(entries)
        embedder = openai_embedder(key, cfg.embedding_model)
    cache = EmbeddingCache(cfg.embedding_cache_path, cfg.embedding_model)
    try:
        return EmbeddingKnowledgeBase(entries, embedder, mode=mode, cache=cache)
    except EmbeddingError as exc:
        logger.warning("Không tạo được embedding ({}) → dùng keyword", exc)
        return KnowledgeBase(entries)
