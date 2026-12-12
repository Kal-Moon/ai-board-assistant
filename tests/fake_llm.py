"""가짜 LLM과 테스트 공용 도구 (설계 §7.3, §12.2).

FakeLLM.chat은 미리 적은 응답을 차례로 돌려주고, 받은 호출을 모두 calls에 남긴다. 대본이 바닥나면 ScriptExhausted로 크게 실패한다.
FakeLLM.embed는 글자 2·3-gram을 해시해 세는 벡터다. 글자가 많이 겹치는 문장끼리 점수가 높아서,
검색 순서와 중복 판정을 "의미가 아니라 글자 겹침" 기준으로 손으로 따라가 볼 수 있다.
"""
import copy
import os
import re
import tempfile
import zlib

import numpy as np

import config
from ai import llm_client, rag
from db import seed

DIM = 512

# 테스트 전용 값. 실제 임베딩 모델의 임계값이 아니다 (실제 값은 config.py에 §8.6 절차로 따로 적는다).
# 이 n-gram 임베더로 2026-12-11에 잰 최고 점수: 답이 있는 질문 5개 0.3126~0.4928, 없는 질문 5개 0.1703~0.3232.
# 두 묶음이 겹쳐서 §8.6 규칙대로 "없음" 쪽이 모두 떨어지는 0.35를 골랐다. 그 대가로 "malloc 처리량을 올리는 방법"(0.3126)은 근거 부족으로 떨어진다.
# 중복: 통합 시나리오 초안의 1위 점수 0.4956(#2), 다른 질문 초안 0.3187 → HIGH 0.45, MEDIUM 0.35.
TEST_THRESHOLDS = {"EVIDENCE_THRESHOLD": 0.35, "DUP_HIGH": 0.45, "DUP_MEDIUM": 0.35}


def ngram_vector(text, dim=DIM):
    v = np.zeros(dim, np.float32)
    s = re.sub(r"\s+", " ", text.lower())
    for n in (2, 3):
        for i in range(len(s) - n + 1):
            g = s[i:i + n]
            if g.strip():
                v[zlib.crc32(g.encode("utf-8")) % dim] += 1
    if not v.any():
        v[0] = 1
    return v


class ScriptExhausted(BaseException):
    """BaseException이라 run_tool의 except Exception에 잡히지 않는다: 대본 부족을 EXECUTION_ERROR로 숨기지 않기 위함."""


class FakeLLM:
    def __init__(self, script=None):
        self.script = list(script or [])
        self.calls = []        # chat 호출마다 {"messages", "tools"(이름 목록), "tool_choice"}
        self.embed_calls = []

    def chat(self, messages, tools=None, tool_choice="auto"):
        self.calls.append({"messages": copy.deepcopy(messages), "tools": [t["name"] for t in tools or []],
                           "tool_choice": tool_choice})
        if not self.script:
            raise ScriptExhausted(f"FakeLLM 대본이 바닥났다 ({len(self.calls)}번째 chat 호출)")
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        if callable(item):
            item = item(messages, tools)
        return {"text": item, "tool_calls": []} if isinstance(item, str) else item

    def embed(self, texts):
        self.embed_calls.append(list(texts))
        return [ngram_vector(t) for t in texts]


def tool_call(name, **args):
    """대본 한 줄: tool 요청 1개."""
    return {"text": "", "tool_calls": [{"id": f"c_{name}", "name": name, "arguments": args}]}


def tool_calls(*pairs):
    """대본 한 줄: 한 응답에 tool 요청 여러 개. pairs = (name, args) ..."""
    return {"text": "", "tool_calls": [{"id": f"c{i}", "name": n, "arguments": a} for i, (n, a) in enumerate(pairs)]}


_tmpdir = tempfile.mkdtemp(prefix="board_test_")
_counter = [0]


def fresh_db(index=True, script=None):
    """새 임시 DB에 seed를 넣고(index=True면 가짜 임베딩으로 인덱싱까지) FakeLLM을 꽂아 돌려준다."""
    _counter[0] += 1
    config.DB_PATH = os.path.join(_tmpdir, f"t{_counter[0]}.db")
    config.EMBED_MODEL = "fake-ngram"
    for k, v in TEST_THRESHOLDS.items():
        setattr(config, k, v)
    rag.clear_cache()
    seed.load_seed()
    fake = FakeLLM(script)
    llm_client.set_backend(fake)
    if index:
        rag.reindex_all()
        fake.embed_calls.clear()
    return fake


def no_backend():
    llm_client.set_backend(None)
    config.LLM_PROVIDER = ""  # .env에 실제 키가 있어도 require_backend가 네트워크를 부르지 않게 한다
    config.CHAT_PROVIDER = ""
    config.EMBED_PROVIDER = ""
    config.FALLBACK_CHAT_PROVIDER = ""
