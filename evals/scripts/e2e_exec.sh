#!/bin/sh
# 스킬이 없는 새 저장소에서, 주어진 글(대충 쓴 요청 그대로 또는 스킬이 만든 프롬프트)만 주고 실행시킨다.
# 사용법: EVAL_MODEL=<모델> [EVAL_DIR=<작업 폴더>] e2e_exec.sh <갈래(raw|built)> <이름...>
#   글은 $EVAL_DIR/e2e/<갈래>/<이름>.txt, 저장소는 $EVAL_DIR/e2e/<갈래>/repo/<이름>, 기록은 같은 폴더의 <이름>.jsonl.
#   모델을 부르므로 비용이 든다.
: "${EVAL_MODEL:?EVAL_MODEL 환경변수에 평가할 모델 이름을 지정하세요 (예: EVAL_MODEL=claude-opus-4-6)}"
EVAL_DIR="${EVAL_DIR:-./evals/.work}"
mkdir -p "$EVAL_DIR/e2e" || exit 2
E=$(cd "$EVAL_DIR" && pwd)
HERE=$(cd "$(dirname "$0")" && pwd)
ARM="$1"; shift
for NAME in "$@"; do
  (
    python3 -B "$HERE/make_py_fixture.py" - "$E/e2e/$ARM/repo/$NAME" > /dev/null
    cd "$E/e2e/$ARM/repo/$NAME" || exit 2
    timeout 900 claude -p "$(cat "$E/e2e/$ARM/$NAME.txt")" --model "$EVAL_MODEL" --setting-sources project \
      --no-session-persistence --allowedTools "Bash" "Read" "Grep" "Glob" "Edit" "Write" \
      --output-format stream-json --verbose > "$E/e2e/$ARM/$NAME.jsonl" 2> "$E/e2e/$ARM/$NAME.err"
    echo "$ARM/$NAME 끝 (exit=$?)"
  ) &
done
wait
echo "$ARM 전체 끝"
