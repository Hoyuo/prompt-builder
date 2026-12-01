#!/bin/sh
# 평가 한 턴을 여러 저장소에서 동시에 돌린다 (실제 스킬 호출).
# 사용법: EVAL_MODEL=<모델> [EVAL_DIR=<작업 폴더>] [EVAL_EFFORT=<low|medium|high|xhigh|max>] eval_turn.sh <턴 번호> <이름...>
#   EVAL_EFFORT를 주면 그 실행 강도로 돌린다(안 주면 모델의 기본값).
#   1턴은 /prompt-builder <요청>, 2턴부터는 $EVAL_DIR/replies/<이름>.t<턴>.txt 를 사용자 답으로 보낸다.
#   저장소는 $EVAL_DIR/fx/<이름>, 기록은 $EVAL_DIR/out/ 에 쌓인다. 모델을 부르므로 비용이 든다.
: "${EVAL_MODEL:?EVAL_MODEL 환경변수에 평가할 모델 이름을 지정하세요 (예: EVAL_MODEL=claude-opus-4-6)}"
EVAL_DIR="${EVAL_DIR:-./evals/.work}"
mkdir -p "$EVAL_DIR/out" || exit 2
EFFORT_ARGS=""; [ -n "${EVAL_EFFORT:-}" ] && EFFORT_ARGS="--effort $EVAL_EFFORT"
E=$(cd "$EVAL_DIR" && pwd)
TURN="$1"; shift
OUT="$E/out"
for NAME in "$@"; do
  (
    cd "$E/fx/$NAME" || exit 2
    if [ "$TURN" = "1" ]; then
      SID=$(uuidgen | tr 'A-Z' 'a-z'); echo "$SID" > "$OUT/$NAME.sid"
      timeout 900 claude -p "/prompt-builder $(cat .request.txt)" --model "$EVAL_MODEL" $EFFORT_ARGS --setting-sources project \
        --session-id "$SID" --allowedTools "Bash" "Read" "Grep" "Glob" "Edit" "Write" \
        --output-format stream-json --verbose > "$OUT/$NAME.t1.jsonl" 2> "$OUT/$NAME.t1.err"
    else
      timeout 900 claude -p "$(cat "$E/replies/$NAME.t$TURN.txt")" --model "$EVAL_MODEL" $EFFORT_ARGS --setting-sources project \
        --resume "$(cat "$OUT/$NAME.sid")" --allowedTools "Bash" "Read" "Grep" "Glob" "Edit" "Write" \
        --output-format stream-json --verbose > "$OUT/$NAME.t$TURN.jsonl" 2> "$OUT/$NAME.t$TURN.err"
    fi
    echo "$NAME t$TURN 끝 (exit=$?)"
  ) &
done
wait
echo "턴 $TURN 전체 끝"
