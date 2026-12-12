"""테스트 질문 5개 + 통합 시나리오를 임시 DB로 실행하고 app/tests/results.md에 저장. 실행: python app/tests/run_questions.py"""
import os
import sys
import tempfile
import time

PAUSE = int(os.environ.get("PAUSE", 45))  # Gemini 무료 등급의 분당 요청 한도를 피하려고 질문 사이에 쉼
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["BOARD_DB"] = os.path.join(tempfile.mkdtemp(), "questions.db")  # 실제 board.db를 지우지 않게

import agent  # noqa: E402
import rag  # noqa: E402
import seed  # noqa: E402

seed.seed()  # 매번 같은 데이터에서 실행
rag.rebuild()

QUESTIONS = [
    ("RAG", "프로세스와 스레드 차이를 설명한 글을 찾아줘"),
    ("RAG", "쿠버네티스 배포 방법 알려줘"),  # 근거 부족 케이스
    ("Agent", "이번 주 많이 나온 주제를 알려줘"),
    ("Agent", "논쟁이 심한 댓글이 있는지 봐줘"),
    ("Agent", "#16 게시글 댓글 흐름을 정리해줘"),
]
SCENARIO = {"title": "문맥 교환 비용이 헷갈립니다",
            "body": "프로세스와 스레드 차이를 공부했는데 문맥 교환 비용이 아직 헷갈립니다.\n이 질문을 게시판에 올려도 될까요?"}

out = ["# 테스트 실행 결과\n"]
for i, (kind, q) in enumerate(QUESTIONS, 1):
    if i > 1:
        time.sleep(PAUSE)
    print(f"[{i}] {q}", flush=True)
    if kind == "RAG":
        r = rag.ask(q)
        src = ", ".join(f"[#{s['id']}] {s['title']} ({s['score']})" for s in r["sources"]) or "없음"
        out.append(f"## {i}. ({kind}) {q}\n\n{r['answer']}\n\n**참고 게시글**: {src}\n")
    else:
        r = agent.run(q)
        out.append(f"## {i}. ({kind}, 유형: {r['intent_desc']}, 모드: {r['mode']}) {q}\n\n{r['answer']}\n")

time.sleep(PAUSE)
print("[통합 시나리오]", flush=True)
r = agent.run("", draft=SCENARIO)
out.append(f"## 통합 시나리오: AI로 점검 (유형: {r['intent_desc']}, 모드: {r['mode']})\n\n"
           f"입력 제목: {SCENARIO['title']}\n\n입력 본문: {SCENARIO['body']}\n\n### 출력\n\n{r['answer']}\n")

path = os.path.join(ROOT, "tests", "results.md")
with open(path, "w", encoding="utf-8") as f:
    f.write("\n".join(out))
print("saved", path)
