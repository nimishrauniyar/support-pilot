from types import SimpleNamespace

from rag.rca import RunbookChunk, analyze_error_group


class FakeGeminiClient:
    def __init__(self) -> None:
        self.models = self
        self.call = None

    def generate_content(self, **kwargs):  # type: ignore[no-untyped-def]
        self.call = kwargs
        return SimpleNamespace(text='{"root_cause": "Transactions lock rows in different order.", "suggested_fix": "Use one lock order and retry safely."}')


def test_analysis_uses_mocked_gemini_and_returns_retrieved_sources() -> None:
    client = FakeGeminiClient()

    def fake_retrieve(error_text: str, limit: int) -> list[RunbookChunk]:
        assert "deadlock" in error_text
        assert limit == 3
        return [RunbookChunk("Deadlocks occur when lock order differs.", "deadlock.md")]

    answer = analyze_error_group(
        {"category": "deadlock", "signature": "deadlock detected", "count": 2},
        retrieve=fake_retrieve,
        client=client,
    )

    assert answer == {
        "root_cause": "Transactions lock rows in different order.",
        "suggested_fix": "Use one lock order and retry safely.",
        "sources": ["deadlock.md"],
    }
    assert client.call["config"]["system_instruction"].startswith("You are a database support engineer")


def test_analysis_without_context_reports_insufficient_information() -> None:
    answer = analyze_error_group(
        {"category": "other", "signature": "unknown", "count": 1},
        retrieve=lambda _text, _limit: [],
        client=FakeGeminiClient(),
    )
    assert answer["root_cause"] == "insufficient information"
    assert answer["suggested_fix"] == "insufficient information"
    assert answer["sources"] == []
