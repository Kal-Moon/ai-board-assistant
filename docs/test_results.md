# 테스트 질문 실행 결과

- 실행 시각: 2026-12-10T23:13:08
- 채팅 모델: `gpt-5.4-mini` (형식 `openai`)
- 임베딩 모델: `text-embedding-3-small` (형식 `openai`)
- 임계값: RAG_MIN_SCORE=0.37, DUP_HIGH_SCORE=0.55, DUP_MEDIUM_SCORE=0.4
- 확인 항목 중 실패: 0개

`scripts/run_test_questions.py`가 만든 파일이다. 체크된 항목은 스크립트가 응답을 검사해 통과한 것이다.

## 1. RAG 질문: 게시판에 답이 있는 질문

`POST /api/rag/ask`

```json
{
  "question": "프로세스와 스레드의 차이가 뭔가요?"
}
```

- 답변: 프로세스는 서로 독립된 가상 주소 공간(Code, Data, Heap, Stack)을 가져 안전성이 높지만 메모리 복사 및 IPC 오버헤드가 큽니다. 반면 스레드는 같은 프로세스 내에서 Code, Data, Heap 영역을 공유하고 함수 호출을 위한 Stack 및 레지스터 상태만 독립 보유하여 메모리 사용량을 줄이고 통신 속도를 극대화합니다. [게시글 2] 프로세스는 개별 가상 메모리 공간을 가져 프로세스간 데이터 교환 시 IPC(Pipe, Socket, Shared Memory)를 거쳐야 하지만, 스레드는 힙과 데이터 영역의 전역 변수 메모리 주소를 직접 공유하므로 포인터 전달만으로 빠른 통신이 가능합니다. [게시글 14]
- 참고 게시글: [2] 프로세스와 스레드의 본질적인 차이점에 대해 문의합니다 (0.47), [14] 스레드는 왜 메모리를 공유하고 프로세스는 왜 독립적인가요? (0.38)
- 근거 부족: False

확인 항목:

- [x] 근거가 충분하다고 판단
- [x] 참고 게시글이 1개 이상
- [x] 답변에 [게시글 ID] 표시

## 2. RAG 질문: 게시판과 무관한 질문

`POST /api/rag/ask`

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

`POST /api/agent/run`

```json
{
  "message": "이 글 초안을 게시판에 올려도 될까요? 비슷한 글이 이미 있는지 확인하고, 더 좋은 제목과 태그를 추천해 주세요.",
  "context": {
    "draft_title": "",
    "draft_body": "프로세스와 스레드 차이를 공부했는데 문맥 교환 비용이 아직 헷갈립니다.\n이 질문을 게시판에 올려도 될까요?"
  }
}
```

- 답변: [게시글 4]가 문맥 교환 비용과 프로세스/스레드 전환의 오버헤드를 직접 다루고 있어서, 초안과 주제가 꽤 겹칩니다. 특히 댓글에서 TLB 무효화와 캐시 미스가 핵심 원인으로 설명되어 있어, 질문의 핵심도 이미 답변된 상태입니다. [게시글 2]는 프로세스와 스레드의 기본 차이를 다루지만, 문맥 교환 비용 자체를 깊게 묻는 글은 아니라서 보조적으로만 관련 있습니다. 따라서 새 글보다는 [게시글 4]에 댓글로 추가 질문을 남기는 쪽을 권합니다.
- 요청 유형: duplicate_check (상태 done)
- 사용한 tool: detect_duplicate, get_post, suggest_tags
- result: `{"duplicate_risk": "high", "improved_title": "프로세스와 스레드의 문맥 교환 비용 차이가 나는 이유가 궁금합니다", "recommendation": "comment_on_existing", "related_posts": [{"post_id": 4, "score": 0.4314, "title": "문맥 교환(Context Switch) 발생 시 프로세스와 스레드의 오버헤드 차이"}, {"post_id": 2, "score": 0.3468, "title": "프로세스와 스레드의 본질적인 차이점에 대해 문의합니다"}], "suggested_tags": ["process", "thread", "context-switch"]}`
- 실행 단계: classify -> detect_duplicate -> get_post -> get_post -> suggest_tags -> final

확인 항목:

- [x] 유형이 duplicate_check
- [x] detect_duplicate, get_post, suggest_tags 사용
- [x] 중복 가능성 high
- [x] 관련 게시글이 1개 이상
- [x] 개선된 제목 있음
- [x] 추천 태그 있음

## 4. Agent: 글쓰기 보조

`POST /api/agent/run`

```json
{
  "message": "DP 점화식 세우는 게 어렵다는 글을 쓰려는데 제목과 태그를 추천해줘"
}
```

- 답변: DP 점화식을 세우는 과정이 왜 어려운지, 그리고 어떻게 연습하면 좋을지 묻는 방향이 잘 맞습니다. 제목은 조금 더 자연스럽게 다듬어 "DP 점화식을 세우는 게 왜 이렇게 어려울까요?"처럼 쓸 수 있습니다. 태그는 tool 기록에 나온 것처럼 `DP`, `study`를 추천합니다. 글 본문에는 점화식이 막히는 이유, 막히는 구체적인 상황, 연습 방법이나 학습 팁 요청을 넣으면 좋습니다.
- 요청 유형: writing_help (상태 done)
- 사용한 tool: create_post_draft, suggest_tags
- result: `{"body_outline": ["DP 점화식을 세우는 게 특히 어려운 이유를 간단히 정리하기", "어떤 부분에서 막히는지 구체적인 예나 상황 적기", "점화식을 떠올리는 데 도움이 되는 연습 방법이나 접근법 묻기", "관련해서 추천받고 싶은 학습 팁이나 자료 요청하기"], "improved_title": "DP 점화식을 세우는 게 왜 이렇게 어려울까요?", "suggested_tags": ["DP", "study"]}`
- 실행 단계: classify -> create_post_draft -> suggest_tags -> final

확인 항목:

- [x] 유형이 writing_help
- [x] tool을 1개 이상 사용
- [x] 추천 제목 있음
- [x] 추천 태그 있음

## 5. Agent: 댓글 요약

`POST /api/agent/run`

```json
{
  "message": "이 게시글 댓글 흐름을 정리해줘",
  "context": {
    "post_id": 4
  }
}
```

- 답변: [게시글 4]의 댓글 흐름은 프로세스 간 문맥 교환이 왜 스레드 전환보다 무거운지에 대한 원인 분석으로 모였습니다. 댓글에서는 프로세스 전환 시 페이지 테이블 루트 레지스터 변경으로 TLB가 무효화되고, 그 직후 TLB miss가 늘어 지연이 커진다고 설명했습니다. 반면 스레드는 같은 가상 주소 공간을 공유하므로 TLB 플러시가 필요 없고 L1/L2 캐시도 비교적 유지되어 더 가볍다는 점이 정리되었습니다. 추가로 ASID를 사용해 TLB 플러시를 줄이는 CPU 기술도 언급되었습니다.
- 요청 유형: comment_summary (상태 done)
- 사용한 tool: summarize_thread
- result: `{"comment_count": 4, "key_points": ["mentor01: 프로세스 교체 때 페이지 테이블 루트 레지스터가 바뀌고, 이로 인해 TLB가 플러시된다.", "mentor01: TLB 무효화 때문에 전환 직후 TLB miss가 대량 발생해 메모리 접근 지연이 커진다.", "student07: 스레드는 같은 가상 주소 공간을 공유하므로 TLB 플러시가 필요 없고 L1/L2 캐시 데이터도 유지된다.", "student02: TLB 무효화와 L1/L2 캐시 미스가 핵심이라는 점으로 정리했다.", "student10: ASID를 사용해 TLB 플러시를 줄이는 CPU 기술도 언급되었다."], "post_id": 4, "summary": "질문은 프로세스 간 문맥 교환이 같은 프로세스 내 스레드 전환보다 왜 더 큰 오버헤드를 만드는지, 특히 MMU와 캐시 관점에서 어떤 추가 작업이 있는지 묻는 내용입니다. 댓글에서는 프로세스 전환 시 페이지 테이블 루트 레지스터가 바뀌면서 TLB가 무효화되고, 그 결과 직후 메모리 접근에서 TLB miss가 많이 발생해 지연이 커진다고 설명했습니다. 반면 스레드 전환은 같은 가상 주소 공간을 공유하므로 TLB를 플러시할 필요가 없고 L1/L2 캐시도 비교적 유지되어 더 가볍다는 데 의견이 모였습니다.", "title": "문맥 교환(Context Switch) 발생 시 프로세스와 스레드의 오버헤드 차이"}`
- 실행 단계: classify -> summarize_thread -> final

확인 항목:

- [x] 유형이 comment_summary
- [x] summarize_thread 사용
- [x] 요약 있음
- [x] 핵심 포인트 있음

## 추가. Agent: tool 실패 처리 (없는 게시글)

`POST /api/agent/run`

```json
{
  "message": "이 게시글 댓글 흐름을 정리해줘",
  "context": {
    "post_id": 999999
  }
}
```

- 답변: 게시글 [게시글 999999]은(는) 도구에서 찾지 못해 댓글 흐름을 확인할 수 없었습니다. summarize_thread와 get_post 모두 NOT_FOUND로 실패해, 게시글 내용과 댓글을 조회하지 못했습니다. 따라서 이 게시글의 댓글 흐름 정리는 현재 불가능합니다.

일부 tool 호출이 실패했습니다: summarize_thread (NOT_FOUND: 게시글 999999을(를) 찾을 수 없습니다.); get_post (NOT_FOUND: 게시글 999999을(를) 찾을 수 없습니다.)
- 요청 유형: comment_summary (상태 done)
- 사용한 tool: 없음
- 실패한 tool: summarize_thread (NOT_FOUND); get_post (NOT_FOUND)
- result: `{"key_points": ["summarize_thread 실패: NOT_FOUND", "get_post 실패: NOT_FOUND", "게시글과 댓글 내용을 조회하지 못함"], "post_id": null, "summary": "게시글 999999을 찾지 못해 댓글 흐름을 확인할 수 없음", "title": null}`
- 실행 단계: classify -> summarize_thread -> get_post -> final

확인 항목:

- [x] 실패 목록에 NOT_FOUND
- [x] 답변에 실패 이유 포함
