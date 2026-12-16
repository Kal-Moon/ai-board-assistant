# 테스트 질문 실행 결과

- 실행 시각: 2026-12-16T11:33:20
- 채팅 모델: `gpt-6-luna` (형식 `openai`)
- 임베딩 모델: `text-embedding-3-small`
- 임계값: RAG_MIN_SCORE=0.37, DUP_HIGH_SCORE=0.55, DUP_MEDIUM_SCORE=0.4
- 데이터: 로컬 `app/board.db`(게시글 30,000개, 댓글 37,006개)의 복사본, Chroma chunk 89,612개

- 확인 항목 중 실패: 1개

pytest와 달리 실제 LLM과 임베딩 API를 호출한 결과다. 체크된 항목은 응답을 검사해 통과한 것이다. 모델 응답은 실행할 때마다 조금씩 달라진다.

## 1. RAG 질문: 게시판에 답이 있는 질문

`POST /api/rag/ask` (HTTP 200, 4.9초)

```json
{
  "question": "프로세스와 스레드의 차이가 뭔가요?"
}
```

- 답변: 프로세스는 독립된 가상 주소 공간(Code, Data, Heap, Stack)을 가져 안전성이 높지만, 메모리 복사와 IPC 오버헤드가 큽니다. [게시글 15647] 스레드는 같은 프로세스 안에서 Code, Data, Heap을 공유하고 Stack과 레지스터 상태는 각각 독립적으로 보유하므로 메모리 사용량이 줄고 통신이 빠릅니다. [게시글 15647] 대신 여러 스레드가 공유 자원에 동시에 접근하면 Race Condition이 발생할 수 있어 동기화 처리가 필요합니다. [게시글 22647]
- 참고 게시글: [15647] [스터디] 프로세스와 스레드의 본질적인 차이점에 대해 문의합니다 (초보) (0.5014), [22647] [스터디] 프로세스와 스레드의 본질적인 차이점에 대해 문의합니다 (초보) (0.5013)
- 근거 부족: False

확인 항목:

- [x] 근거가 충분하다고 판단
- [x] 참고 게시글이 1개 이상
- [x] 답변에 [게시글 ID] 표시

## 2. RAG 질문: 게시판과 무관한 질문

`POST /api/rag/ask` (HTTP 200, 1.6초)

```json
{
  "question": "김치찌개 맛있게 끓이는 법 알려줘"
}
```

- 답변: 게시판에서 관련 내용을 충분히 찾지 못했습니다. 새 글로 질문해 보세요.
- 참고 게시글: 없음
- 근거 부족: True

확인 항목:

- [x] 근거 부족으로 판단
- [x] 참고 게시글이 비어 있음

## 3. Agent: 중복 글 확인 (통합 시나리오)

`POST /api/agent/run` (HTTP 200, 20.7초)

```json
{
  "message": "이 글 초안을 게시판에 올려도 될까요? 비슷한 글이 이미 있는지 확인하고, 더 좋은 제목과 태그를 추천해 주세요.",
  "context": {
    "draft_title": "",
    "draft_body": "프로세스와 스레드 차이를 공부했는데 문맥 교환 비용이 아직 헷갈립니다.\n이 질문을 게시판에 올려도 될까요?"
  }
}
```

- 답변: 비슷한 글이 이미 있어 중복 위험은 높습니다. [게시글 16524]에서 프로세스와 스레드의 문맥 교환 오버헤드를 다루고, 댓글에 TLB 무효화와 캐시 미스 등 관련 설명이 있으니 새 글보다 해당 글에 댓글로 질문을 이어가세요. [게시글 8439]도 같은 주제를 다루지만, 확인한 댓글 답변은 [게시글 16524]에 있습니다.
- 요청 유형: duplicate_check (상태 done)
- 사용한 tool: detect_duplicate, get_post, suggest_tags
- result: `{"duplicate_risk": "high", "improved_title": "프로세스와 스레드 간 문맥 교환 비용은 왜 다를까요?", "recommendation": "comment_on_existing", "related_posts": [{"post_id": 8439, "score": 0.461, "title": "[정리] 문맥 교환(Context Switch) 발생 시 프로세스와 스레드의 오버헤드 차이 - 맞는지 봐주세요"}, {"post_id": 16524, "score": 0.461, "title": "[정리] 문맥 교환(Context Switch) 발생 시 프로세스와 스레드의 오버헤드 차이 - 맞는지 봐주세요"}, {"post_id": 16139, "score": 0.4601, "title": "문맥 교환(Context Switch) 발생 시 프로세스와 스레드의 오버헤드 차이 - 맞는지 봐주세요"}, {"post_id": 29124, "score": 0.4556, "title": "[스터디] 문맥 교환(Context Switch) 발생 시 프로세스와 스레드의 오버헤드 차이 - 맞는지 봐주세요"}, {"post_id": 7039, "score": 0.4528, "title": "[정리] 문맥 교환(Context Switch) 발생 시 프로세스와 스레드의 오버헤드 차이 (초보)"}], "suggested_tags": ["process", "thread", "context-switch", "OS", "study"]}`
- 실행 단계: classify -> detect_duplicate -> get_post -> get_post -> suggest_tags -> final

확인 항목:

- [x] 유형이 duplicate_check
- [x] detect_duplicate, get_post, suggest_tags 사용
- [x] 중복 가능성 high
- [x] 관련 게시글이 1개 이상
- [x] 개선된 제목 있음
- [x] 추천 태그 있음

## 4. Agent: 글쓰기 보조

`POST /api/agent/run` (HTTP 200, 16.9초)

```json
{
  "message": "DP 점화식 세우는 게 어렵다는 글을 쓰려는데 제목과 태그를 추천해줘"
}
```

- 답변: 추천 제목은 ‘동적 계획법 문제에서 점화식을 세우는 방법이 어려운데, 어떻게 접근하면 좋을까요?’입니다. 태그는 DP, algorithm, study를 추천합니다. 본문에는 점화식 세우기가 어려운 고민, 지금까지의 접근이나 궁금한 점, 상태와 점화식을 정하는 기준에 대한 질문을 담아 보세요.
- 요청 유형: writing_help (상태 done)
- 사용한 tool: create_post_draft, suggest_tags
- result: `{"body_outline": ["점화식 세우기가 어렵다고 느끼는 고민", "현재까지 생각해 본 접근이나 궁금한 점", "점화식을 도출할 때 어떤 기준으로 상태와 점화식을 정하는지 질문"], "improved_title": "동적 계획법 문제에서 점화식을 세우는 방법이 어려운데, 어떻게 접근하면 좋을까요?", "suggested_tags": ["DP", "algorithm", "study"]}`
- 실행 단계: classify -> create_post_draft -> suggest_tags -> final

확인 항목:

- [x] 유형이 writing_help
- [x] tool을 1개 이상 사용
- [x] 추천 제목 있음
- [x] 추천 태그 있음

## 5. Agent: 댓글 요약

`POST /api/agent/run` (HTTP 200, 13.4초)

```json
{
  "message": "이 게시글 댓글 흐름을 정리해줘",
  "context": {
    "post_id": 4
  }
}
```

- 답변: [게시글 4]에서는 프로세스 간 문맥 교환이 같은 프로세스 내 스레드 간 교환보다 왜 더 큰 오버헤드를 만드는지 질문했습니다. 댓글에서는 프로세스 전환으로 가상 주소 공간이 바뀌는 점을 핵심 원인으로 설명했습니다. CR3 같은 페이지 테이블 루트 레지스터 교체와 그에 따른 TLB 무효화·TLB 미스가 언급됐고, L1/L2 캐시 미스도 추가 비용으로 제시됐습니다.
- 요청 유형: comment_summary (상태 done)
- 사용한 tool: summarize_thread
- result: `{"comment_count": 2, "key_points": ["질문은 레지스터·PC 저장과 복원 외에 프로세스 전환의 추가 비용이 무엇인지였습니다.", "댓글에서는 가상 메모리 주소 공간의 전환을 핵심 원인으로 들었습니다.", "CR3 등 페이지 테이블 루트 레지스터 교체와 TLB 무효화로 전환 직후 TLB 미스가 늘어난다고 설명했습니다.", "L1/L2 캐시 미스도 오버헤드의 일부로 언급됐습니다."], "post_id": 4, "summary": "작성자는 프로세스 간 문맥 교환이 같은 프로세스 내 스레드 간 교환보다 오버헤드가 큰 이유를 MMU와 캐시 관점에서 질문했습니다. 댓글에서는 프로세스 전환 시 주소 공간이 바뀌며 CR3 같은 페이지 테이블 루트 레지스터가 교체되고, 이에 따른 TLB 무효화와 TLB 미스가 주요 원인이라고 설명했습니다. L1/L2 캐시 미스 오버헤드도 함께 언급됐습니다.", "title": "문맥 교환(Context Switch) 발생 시 프로세스와 스레드의 오버헤드 차이 (초보)"}`
- 실행 단계: classify -> summarize_thread -> final

확인 항목:

- [x] 유형이 comment_summary
- [x] summarize_thread 사용
- [x] 요약 있음
- [x] 핵심 포인트 있음

## 추가. Agent: tool 실패 처리 (없는 게시글)

`POST /api/agent/run` (HTTP 200, 20.5초)

```json
{
  "message": "이 게시글 댓글 흐름을 정리해줘",
  "context": {
    "post_id": 999999
  }
}
```

- 답변: [게시글 999999]을 조회하고 댓글 흐름을 요약하려 했지만, 게시글 조회와 댓글 요약 모두 NOT_FOUND로 실패했습니다. 검색 결과에는 다른 게시글들이 나왔지만, 대상 게시글과 동일하다고 확인할 수 없어 그 내용을 댓글 흐름으로 간주하지 않았습니다. 따라서 이 게시글의 댓글 흐름은 확인할 수 없습니다.

일부 tool 호출이 실패했습니다: summarize_thread (NOT_FOUND: 게시글 999999을(를) 찾을 수 없습니다.); get_post (NOT_FOUND: 게시글 999999을(를) 찾을 수 없습니다.)
- 요청 유형: comment_summary (상태 done)
- 사용한 tool: rag_search, summarize_thread
- 실패한 tool: summarize_thread (NOT_FOUND); get_post (NOT_FOUND)
- result: `{"comment_count": 2, "key_points": ["기술 질문에는 해결 목표, 기대 동작과 실제 결과, 재현 환경, 시도한 해결책을 담으라고 제안함.", "작성자는 rebase 중 대량 충돌로 코드와 커밋 히스토리가 꼬였고, reflog로 이전 커밋을 찾아 복구했다고 설명하며 예방 워크플로우를 질문함.", "댓글 작성자는 해결책을 정리하는 과정에서 오타나 논리 오류를 발견할 수 있다고 언급함.", "다른 댓글 작성자는 템플릿을 감사하며 게시판 글 작성 가이드로 활용하겠다고 함."], "post_id": 3384, "summary": "글은 기술 질문을 명확히 전달하기 위한 네 가지 항목(목표, 기대·실제 결과, 재현 환경, 시도한 해결책)을 제안합니다. 작성자는 `git rebase main` 중 충돌로 코드와 히스토리가 꼬였으나 `git reflog`와 `git reset --hard`로 복구한 경험을 공유하고, 충돌을 예방하는 안전한 워크플로우 팁을 질문했습니다. 댓글에서는 시도한 해결책을 정리하다 오류를 스스로 발견하기도 한다는 점과 템플릿을 가이드로 활용하겠다는 반응이 있었지만, rebase 예방 방법에 대한 답변은 없었습니다.", "title": "[회고] 기술 질문을 작성할 때 멘토님과 동료들에게 의도가 명확히 전달되게 묻는 프레임워크"}`
- 실행 단계: classify -> summarize_thread -> get_post -> rag_search -> summarize_thread -> final

확인 항목:

- [x] 실패 목록에 NOT_FOUND
- [x] 답변에 실패 이유 포함
- [ ] result에 다른 게시글 내용을 넣지 않음
