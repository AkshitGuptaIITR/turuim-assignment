"""Checks the evaluation itself, with a fake Gemini. The real run is separate, because it needs real answers."""

import asyncio
from pathlib import Path

import pytest

from app.config import Settings
from app.rag.prompts import GeneratedAnswer
from evaluation.run import SavingGemini, evaluate, load_documents, load_questions
from fakes import FakeModels, answer


def test_each_piece_of_evidence_is_in_its_document_exactly_once():
    documents = load_documents()
    for question in load_questions():
        assert question.answerable == (question.kind != "unanswerable")
        assert question.answerable == bool(question.expected)
        for evidence in question.evidence:
            assert documents[evidence.document].count(evidence.quote) == 1, evidence


def test_evaluation_runs_and_reuses_saved_embeddings(
    settings: Settings, fake_gemini: FakeModels, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    async def decline(**call):
        return answer(parsed=GeneratedAnswer(answered=False, answer=""))

    fake_gemini.generate_content = decline

    def embedding_calls(run: str) -> int:
        fake_gemini.calls.clear()
        (tmp_path / run).mkdir()
        gemini = SavingGemini(settings, fake_gemini.client, tmp_path / "embeddings.npz")
        asyncio.run(evaluate(gemini, tmp_path / run, speed_chunks=200))
        return len(fake_gemini.calls)

    assert embedding_calls("first") > 0
    assert embedding_calls("second") == 0
    output = capsys.readouterr().out
    assert "Retrieval by chunk size" in output
    assert "unanswerable  " in output
