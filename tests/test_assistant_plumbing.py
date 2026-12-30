# Test the assistant plumbing with a fake Groq-style client, so no key or
# network is needed. Tests must not write to the real logs/ folder.

import os

from src import assistant


class Message:
    def __init__(self, content):
        self.content = content


class Choice:
    def __init__(self, content, finish_reason):
        self.message = Message(content)
        self.finish_reason = finish_reason


class Usage:
    def __init__(self, p, c):
        self.prompt_tokens = p
        self.completion_tokens = c
        self.total_tokens = (p or 0) + (c or 0)


class FakeResponse:
    def __init__(self, content, finish_reason="stop", usage=(500, 60)):
        self.choices = [Choice(content, finish_reason)]
        self.usage = Usage(*usage) if usage else None


class FakeCompletions:
    def __init__(self, response=None, error=None):
        self._response = response
        self._error = error
        self.last_kwargs = None

    def create(self, **kwargs):
        self.last_kwargs = kwargs
        if self._error:
            raise self._error
        return self._response


class FakeClient:
    def __init__(self, response=None, error=None):
        self.completions = FakeCompletions(response, error)
        self.chat = self


CONTEXT = {
    "scenario": "widen_2020_rate_up_100",
    "as_of": "2026-12-28",
    "rate_shift_bps": 100,
    "portfolio": {"num_bonds": 20, "full_pct": -16.23, "approx_dur_cvx_pct": -15.53,
                  "gap_pp": -0.7, "worst_bond": "SYN-16", "worst_bond_gap_pp": -7.9},
    "by_rating": [{"rating": "BBB", "full_pct": -18.2}],
    "by_bond": [{"bond_id": "SYN-16", "rating": "B", "maturity_years": 10, "coupon_pct": 6.5,
                 "spread_shift_bps": 896.3, "price_base": 103.4, "price_shocked": 78.0,
                 "full_pct": -24.5, "approx_dur_cvx_pct": -23.0, "gap_pp": -1.5}],
    "definitions": {"full_pct": "percent change"},
    "note": "synthetic",
}


def test_reads_text_scores_grounded_and_logs(tmp_path, monkeypatch):
    monkeypatch.setattr(assistant, "LOGS", str(tmp_path))
    client = FakeClient(FakeResponse("The portfolio fell 16.23%."))
    rec = assistant.ask(CONTEXT, "What happened?", client=client)
    assert rec["answer"] == "The portfolio fell 16.23%."
    assert rec["grounded"] is True
    assert rec["usage"]["total_tokens"] == 560
    assert rec["error"] is None
    assert os.path.exists(os.path.join(str(tmp_path), "assistant.jsonl"))


def test_flags_ungrounded(tmp_path, monkeypatch):
    monkeypatch.setattr(assistant, "LOGS", str(tmp_path))
    client = FakeClient(FakeResponse("The portfolio fell 99.9%."))
    rec = assistant.ask(CONTEXT, "What happened?", client=client)
    assert rec["grounded"] is False


def test_detects_refusal_prefix(tmp_path, monkeypatch):
    monkeypatch.setattr(assistant, "LOGS", str(tmp_path))
    client = FakeClient(FakeResponse("NOT IN DATA: no issuer name here."))
    rec = assistant.ask(CONTEXT, "Who is the issuer?", client=client)
    assert rec["refused"] is True


def test_empty_content_is_error(tmp_path, monkeypatch):
    monkeypatch.setattr(assistant, "LOGS", str(tmp_path))
    client = FakeClient(FakeResponse(""))
    rec = assistant.ask(CONTEXT, "anything", client=client)
    assert rec["error"] == "empty response from model"
    assert rec["grounded"] is None


def test_length_finish_reason_recorded(tmp_path, monkeypatch):
    monkeypatch.setattr(assistant, "LOGS", str(tmp_path))
    client = FakeClient(FakeResponse("The portfolio fell 16.23%.", finish_reason="length"))
    rec = assistant.ask(CONTEXT, "anything", client=client)
    assert rec["finish_reason"] == "length"


def test_api_error_recorded_not_raised(tmp_path, monkeypatch):
    monkeypatch.setattr(assistant, "LOGS", str(tmp_path))
    import groq
    err = groq.APIConnectionError(request=None)
    client = FakeClient(error=err)
    rec = assistant.ask(CONTEXT, "anything", client=client)
    assert rec["finish_reason"] == "error"
    assert rec["error"]
    assert rec["answer"] is None


def test_sends_model_and_params(tmp_path, monkeypatch):
    monkeypatch.setattr(assistant, "LOGS", str(tmp_path))
    client = FakeClient(FakeResponse("The portfolio fell 16.23%."))
    assistant.ask(CONTEXT, "What happened?", client=client)
    kw = client.completions.last_kwargs
    assert kw["model"] == assistant.model_name()
    assert kw["temperature"] == 0
    assert kw["reasoning_effort"] == "low"
    assert "max_completion_tokens" in kw
