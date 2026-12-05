import httpx2 as httpx
import openai
import pytest
from pydantic import BaseModel

from amber import llm

REQ = httpx.Request("POST", "http://test")


def _err(cls, code):
    return cls("boom", response=httpx.Response(code, request=REQ), body=None)


class _Resp:
    def __init__(self, text):
        msg = type("M", (), {"content": text})
        self.choices = [type("C", (), {"message": msg})]
        self.usage = type("U", (), {"prompt_tokens": 3, "completion_tokens": 2})


class FakeFactory:
    """Per-endpoint scripted outcomes: list of exceptions or strings, consumed in order."""

    def __init__(self, script):
        self.script = script
        self.calls = []

    def __call__(self, ep):
        factory = self

        class Completions:
            def create(self, **kw):
                factory.calls.append(ep.id)
                outcome = factory.script[ep.id].pop(0)
                if isinstance(outcome, Exception):
                    raise outcome
                return _Resp(outcome)

        return type("Client", (), {"chat": type("Chat", (), {"completions": Completions()})()})()


EP1 = llm.Endpoint("gemini", "m", "k1", 1)
EP2 = llm.Endpoint("gemini", "m", "k2", 2)


@pytest.fixture(autouse=True)
def _reset():
    llm.reset_state()
    yield
    llm.reset_state()


def run(script, schema=None, eps=(EP1, EP2)):
    f = FakeFactory(script)
    out, meta = llm.complete([{"role": "user", "content": "hi"}], schema,
                             endpoints=list(eps), client_factory=f, sleep=lambda s: None)
    return out, meta, f.calls


def test_first_key_used_when_ok():
    out, meta, calls = run({EP1.id: ["hello"], EP2.id: []})
    assert out == "hello" and meta["key_index"] == 1 and calls == [EP1.id]


def test_rate_limited_key_switches_to_next_and_cools_down():
    out, meta, calls = run({EP1.id: [_err(openai.RateLimitError, 429)], EP2.id: ["from2", "again"]})
    assert out == "from2" and meta["key_index"] == 2
    # key 1 is cooling down, so the next call goes straight to key 2
    f = FakeFactory({EP1.id: ["unused"], EP2.id: ["again"]})
    llm.complete([{"role": "user", "content": "x"}], endpoints=[EP1, EP2], client_factory=f, sleep=lambda s: None)
    assert f.calls == [EP2.id]


def test_bad_key_skipped():
    out, meta, calls = run({EP1.id: [_err(openai.AuthenticationError, 401)], EP2.id: ["ok"]})
    assert out == "ok" and calls == [EP1.id, EP2.id]


def test_overloaded_retries_then_succeeds():
    e503 = _err(openai.InternalServerError, 503)
    out, _, calls = run({EP1.id: [e503, "late ok"], EP2.id: [e503]})
    assert out == "late ok" and calls == [EP1.id, EP2.id, EP1.id]


def test_all_rate_limited_raises():
    with pytest.raises(llm.LLMError, match="rate limited"):
        run({EP1.id: [_err(openai.RateLimitError, 429)], EP2.id: [_err(openai.RateLimitError, 429)]})


class Item(BaseModel):
    name: str
    qty: int


def test_schema_parsed_and_fence_stripped():
    out, _, _ = run({EP1.id: ['```json\n{"name": "bolt", "qty": 4}\n```']}, Item, eps=[EP1])
    assert out == Item(name="bolt", qty=4)


def test_schema_repair_retry_once():
    out, _, calls = run({EP1.id: ['{"name": "bolt"}', '{"name": "bolt", "qty": 1}']}, Item, eps=[EP1])
    assert out.qty == 1 and len(calls) == 2


def test_schema_fails_twice_raises():
    with pytest.raises(llm.LLMError, match="failed schema"):
        run({EP1.id: ['{"x": 1}', '{"y": 2}']}, Item, eps=[EP1])


def test_no_endpoints_raises():
    with pytest.raises(llm.LLMError):
        llm.complete([{"role": "user", "content": "x"}], endpoints=[])


def test_single_object_in_list_is_unwrapped():
    out, _, _ = run({EP1.id: ['[{"name": "bolt", "qty": 2}]']}, Item, eps=[EP1])
    assert out.qty == 2
