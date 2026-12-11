#!/bin/bash
# macOS에서 더블클릭으로 게시판을 실행한다.
# 의존성 설치 -> 초기 데이터 입력(게시글이 없을 때만) -> AI 색인(비어 있을 때만) -> 서버 시작 -> 브라우저 열기

cd "$(dirname "$0")" || exit 1
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"

fail() {
  echo
  echo "[오류] $1"
  echo
  read -r -p "Enter 키를 누르면 종료합니다. " _
  exit 1
}

command -v uv >/dev/null 2>&1 || fail "uv가 설치되어 있지 않습니다. 터미널에서 'brew install uv'를 실행한 뒤 다시 시도하세요."

echo "[1/4] 의존성을 확인합니다."
uv sync --quiet || fail "의존성 설치에 실패했습니다. 위의 메시지를 확인하세요."

echo "[2/4] 데이터베이스를 확인합니다."
uv run python seed.py --if-empty || fail "초기 데이터 입력에 실패했습니다. 위의 메시지를 확인하세요."

echo "[3/4] AI 검색 색인을 확인합니다."
if ! uv run python rag.py --if-empty; then
  echo "      AI 기능(RAG 질문, AI로 점검)은 색인이 준비된 뒤에 쓸 수 있습니다. 게시판 기능은 그대로 동작합니다."
fi

PORT=5000
while lsof -nP -iTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1; do
  PORT=$((PORT + 1))
  [ "$PORT" -gt 5020 ] && fail "5000~5020번 포트가 모두 사용 중입니다."
done
URL="http://127.0.0.1:$PORT"

# 서버가 응답하기 시작하면 브라우저를 연다.
(
  for _ in $(seq 1 40); do
    if curl -s -o /dev/null "$URL"; then
      open "$URL"
      exit 0
    fi
    sleep 0.5
  done
) &
OPENER=$!
trap 'kill "$OPENER" 2>/dev/null' EXIT

echo "[4/4] 서버를 시작합니다: $URL"
echo "      종료하려면 이 창에서 Ctrl+C를 누르세요."
echo
uv run flask --app app run --port "$PORT"
STATUS=$?

# 130은 Ctrl+C로 끝낸 경우다.
if [ "$STATUS" -ne 0 ] && [ "$STATUS" -ne 130 ]; then
  fail "서버가 비정상 종료되었습니다. (종료 코드 $STATUS)"
fi
