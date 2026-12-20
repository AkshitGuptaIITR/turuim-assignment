"""Measures retrieval at several chunk sizes, then the app's full answers (EVAL-1 to EVAL-3).

Run with: uv run python -m evaluation.run
It calls Gemini with the key from the settings. Embeddings are saved, so later runs need fewer calls.
"""

import asyncio
import hashlib
import json
import logging
import statistics
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from google import genai

from app.config import (
    CHUNK_OVERLAP_TOKENS,
    CHUNK_TOKENS,
    EMBEDDING_DIMENSIONS,
    INGESTION_LIMITS,
    MAX_RETRIEVED_CHUNKS,
    MIN_SCORE,
    Settings,
    load_settings,
)
from app.errors import AppError
from app.gemini import Gemini, Schema, TimeBudget
from app.rag.chunking import split_text
from app.rag.retrieval import Match, find_closest
from app.services.question_answering import QuestionAnsweringService
from app.storage.database import Database
from app.storage.items import ItemStore
from app.storage.messages import MessageStore

FOLDER = Path(__file__).parent
SAVED_EMBEDDINGS = FOLDER / "embeddings.npz"

CHUNK_SIZES = [(250, 25), (500, 50), (1000, 100)]  # Size and overlap, in tokens.
MIN_SCORES = [0.50, 0.55, 0.58, 0.60, 0.62, 0.64, 0.66, 0.68, 0.70, 0.75]


@dataclass(frozen=True)
class Evidence:
    """A sentence that the answer needs. Unlike a chunk number, it means the same at every chunk size."""

    document: str
    quote: str


@dataclass(frozen=True)
class Question:
    kind: str
    text: str
    evidence: list[Evidence]
    expected: list[list[str]]
    """The answer must contain at least one phrase from each list."""

    @property
    def answerable(self) -> bool:
        return bool(self.evidence)


@dataclass(frozen=True)
class Retrieval:
    question: Question
    ranking: list[Match]
    """Every chunk, best first."""

    def evidence_ranks(self) -> list[int]:
        """For each piece of evidence, the position of the first chunk that contains it, starting at 1."""
        return [
            next(rank for rank, match in enumerate(self.ranking, 1) if evidence.quote in match.chunk.text)
            for evidence in self.question.evidence
        ]

    def found_in_top(self, limit: int) -> bool:
        return max(self.evidence_ranks()) <= limit

    def weakest_needed_score(self) -> float:
        return min(self.ranking[rank - 1].score for rank in self.evidence_ranks())


class SavingGemini(Gemini):
    """Adjusted to the free tier: keeps every embedding in a file, and waits longer for an answer than the app does."""

    def __init__(self, settings: Settings, client: genai.Client | None, path: Path) -> None:
        super().__init__(settings, client)
        self._path = path
        self._saved = dict(np.load(path)) if path.exists() else {}

    async def _embed(self, operation: str, texts: list[str], budget: TimeBudget) -> list[list[float]]:
        keys = [hashlib.sha256(f"{self.embedding_model} {text}".encode()).hexdigest() for text in texts]
        missing = {key: text for key, text in zip(keys, texts) if key not in self._saved}
        if missing:
            vectors = await super()._embed(operation, list(missing.values()), budget)
            self._saved |= {key: np.asarray(vector, dtype=np.float32) for key, vector in zip(missing, vectors)}
            np.savez(self._path, **self._saved)
        return [self._saved[key].tolist() for key in keys]

    async def generate(
        self, operation: str, instructions: str, prompt: str, schema: type[Schema], budget: TimeBudget
    ) -> Schema:
        return await super().generate(operation, instructions, prompt, schema, TimeBudget(INGESTION_LIMITS))


def load_documents() -> dict[str, str]:
    return {path.stem: path.read_text(encoding="utf-8").strip() for path in sorted(FOLDER.glob("documents/*.txt"))}


def load_questions() -> list[Question]:
    entries = json.loads((FOLDER / "questions.json").read_text(encoding="utf-8"))
    return [
        Question(
            entry["kind"], entry["question"], [Evidence(**evidence) for evidence in entry["evidence"]], entry["expected"]
        )
        for entry in entries
    ]


async def save_documents(gemini: Gemini, database: Database, size: int, overlap: int) -> ItemStore:
    items = ItemStore(database)
    for name, text in load_documents().items():
        title = text.splitlines()[0]
        item = items.create_or_retry("note", name, title=title, content=text)
        chunks = split_text(text, size, overlap)
        embeddings = await gemini.embed_documents(chunks, title, TimeBudget(INGESTION_LIMITS))
        items.mark_ready(item.id, chunks, embeddings, gemini.embedding_model)
    return items


async def retrieve(gemini: Gemini, items: ItemStore, questions: list[Question]) -> list[Retrieval]:
    chunk_ids, embeddings = items.load_embeddings()
    results = []
    for question in questions:
        vector = await gemini.embed_question(question.text, TimeBudget(INGESTION_LIMITS))
        results.append(Retrieval(question, find_closest(items, chunk_ids, embeddings, vector, limit=len(chunk_ids))))
    return results


def print_chunk_size(size: int, results: list[Retrieval]) -> None:
    answerable = [result for result in results if result.question.answerable]
    unanswerable = [result for result in results if not result.question.answerable]
    sent = [sum(len(match.chunk.text) for match in result.ranking[:MAX_RETRIEVED_CHUNKS]) for result in results]
    total = len(answerable)
    print(
        f"{size:>6} {len(results[0].ranking):>7}"
        f" {sum(min(result.evidence_ranks()) == 1 for result in answerable):>12}/{total}"
        f" {sum(result.found_in_top(3) for result in answerable):>10}/{total}"
        f" {sum(result.found_in_top(MAX_RETRIEVED_CHUNKS) for result in answerable):>10}/{total}"
        f" {statistics.mean(sent):>16,.0f}"
        f" {min(result.weakest_needed_score() for result in answerable):>14.3f}"
        f" {max(result.ranking[0].score for result in unanswerable):>18.3f}"
    )


def print_questions(results: list[Retrieval]) -> None:
    print("  best score  position and score of each needed chunk")
    for result in results:
        needed = ", ".join(f"#{rank} {result.ranking[rank - 1].score:.3f}" for rank in result.evidence_ranks())
        print(f"  {result.ranking[0].score:>10.3f}  {needed or '-':<24} {result.question.kind}: {result.question.text}")


def print_min_scores(results: list[Retrieval]) -> None:
    answerable = [result for result in results if result.question.answerable]
    unanswerable = [result for result in results if not result.question.answerable]
    print("  minimum  keeps everything needed  stops unanswerable  chunks sent on average")
    for min_score in MIN_SCORES:
        kept = sum(
            result.found_in_top(MAX_RETRIEVED_CHUNKS) and result.weakest_needed_score() >= min_score
            for result in answerable
        )
        stopped = sum(result.ranking[0].score < min_score for result in unanswerable)
        sent = statistics.mean(
            sum(match.score >= min_score for match in result.ranking[:MAX_RETRIEVED_CHUNKS]) for result in results
        )
        print(f"  {min_score:>7.2f} {kept:>20}/{len(answerable)} {stopped:>17}/{len(unanswerable)} {sent:>23.1f}")


async def print_answers(service: QuestionAnsweringService, messages: MessageStore, results: list[Retrieval]) -> None:
    """Runs the same service as POST /query, and checks each answer for the expected facts and sources.
    Each question starts a new chat, so that it isn't read as a follow-up to the one before."""
    titles = {name: text.splitlines()[0] for name, text in load_documents().items()}
    correct: dict[str, list[bool]] = {}
    for result in results:
        question = result.question
        messages.delete_all()
        try:
            message = await service.answer(question.text)
        except AppError as error:
            print(f"  FAILED    {question.kind}: {question.text}\n            {error.message}")
            correct.setdefault(question.kind, []).append(False)
            continue

        cited = {source.title for source in message.sources}
        problems = []
        if message.answered != question.answerable:
            problems.append("should have been declined" if message.answered else "should have been answered")
        elif message.answered:
            text = message.answer.lower()
            problems += [
                f"doesn't mention {' or '.join(phrases)}"
                for phrases in question.expected
                if not any(phrase.lower() in text for phrase in phrases)
            ]
            problems += [
                f"doesn't cite '{titles[evidence.document]}'"
                for evidence in question.evidence
                if titles[evidence.document] not in cited
            ]
        correct.setdefault(question.kind, []).append(not problems)
        print(f"  {'WRONG' if problems else 'ok':<9} {question.kind}: {question.text}\n            {message.answer}")
        if cited:
            print(f"            Cites: {'; '.join(sorted(cited))}")
        elif not question.answerable:
            stopped = result.ranking[0].score < MIN_SCORE
            print(f"            Declined by {'the minimum score' if stopped else 'the model'}")
        for problem in problems:
            print(f"            Problem: {problem}")

    print("\n  Correct answers")
    for kind, outcomes in correct.items():
        print(f"  {kind:<13} {sum(outcomes)}/{len(outcomes)}")


def print_search_speed(database: Database, chunk_count: int = 10_000, runs: int = 30) -> None:
    """Uses random vectors, because the speed doesn't depend on what they mean."""
    items = ItemStore(database)
    random = np.random.default_rng(seed=1)
    per_item = 100
    for number in range(chunk_count // per_item):
        vectors = random.normal(size=(per_item, EMBEDDING_DIMENSIONS))
        vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
        item = items.create_or_retry("note", str(number), title="Title", content="Text")
        items.mark_ready(item.id, ["word " * 400] * per_item, vectors, "random")

    loading, searching = [], []
    for _ in range(runs):
        question = random.normal(size=EMBEDDING_DIMENSIONS)
        started_at = time.perf_counter()
        chunk_ids, embeddings = items.load_embeddings()
        loaded_at = time.perf_counter()
        find_closest(items, chunk_ids, embeddings, question, MAX_RETRIEVED_CHUNKS)
        loading.append((loaded_at - started_at) * 1000)
        searching.append((time.perf_counter() - loaded_at) * 1000)
    for name, times in (("Loading the embeddings from SQLite", loading), ("Finding the closest chunks", searching)):
        print(f"  {name:<36} median {statistics.median(times):6.1f} ms, slowest {max(times):6.1f} ms")


async def evaluate(gemini: Gemini, folder: Path, speed_chunks: int = 10_000) -> None:
    questions = load_questions()
    print(f"{len(load_documents())} documents, {len(questions)} questions\n")

    print(f"Retrieval by chunk size. The app uses {CHUNK_TOKENS} tokens and sends the top {MAX_RETRIEVED_CHUNKS}.")
    print(
        "  size  chunks  right chunk first  all in top 3  all in top 5  characters sent"
        "  weakest needed  best unanswerable"
    )
    current = None
    for size, overlap in dict.fromkeys([*CHUNK_SIZES, (CHUNK_TOKENS, CHUNK_OVERLAP_TOKENS)]):
        database = Database(folder / f"{size}-{overlap}.db")
        items = await save_documents(gemini, database, size, overlap)
        results = await retrieve(gemini, items, questions)
        print_chunk_size(size, results)
        if (size, overlap) == (CHUNK_TOKENS, CHUNK_OVERLAP_TOKENS):
            current = (database, items, results)
    database, items, results = current

    print(f"\nEach question at {CHUNK_TOKENS} tokens")
    print_questions(results)
    print(f"\nMinimum scores at {CHUNK_TOKENS} tokens. The app uses {MIN_SCORE}.")
    print_min_scores(results)

    print(f"\nFull answers with {CHUNK_TOKENS} tokens and a minimum score of {MIN_SCORE}")
    messages = MessageStore(database)
    await print_answers(QuestionAnsweringService(items, messages, gemini), messages, results)

    print(f"\nSearch speed with {speed_chunks:,} chunks")
    print_search_speed(Database(folder / "speed.db"), speed_chunks)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    # A rate limit can mean a minute of waiting, so say what is happening.
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("  (Gemini call failed: %(outcome)s, next try in %(retry_in_ms)s ms)"))
    logging.getLogger("app.gemini").addHandler(handler)

    gemini = SavingGemini(load_settings(), None, SAVED_EMBEDDINGS)
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(evaluate(gemini, Path(folder)))


if __name__ == "__main__":
    main()
