#!/bin/sh
# prompt-builder 스킬을 지정한 스킬 폴더에 설치합니다 (추적되는 파일 세 개만 복사).
# 사용법: 설치할 프로젝트 폴더에서 /path/to/prompt-builder/install.sh <스킬 폴더>
#   예) /path/to/prompt-builder/install.sh .agents/skills   /path/to/prompt-builder/install.sh ~/.claude/skills
set -eu

if [ $# -lt 1 ] || [ -z "$1" ]; then
  cat >&2 <<'USAGE'
사용법: install.sh <스킬 폴더>
상대 경로는 지금 있는 폴더 기준입니다. 설치할 프로젝트 폴더에서 실행하세요.

스킬 폴더 예:
  .agents/skills        이 저장소에서만 쓸 때 (에이전트 공용 위치)
  .claude/skills        이 저장소에서만 쓸 때 (Claude Code)
  ~/.claude/skills      모든 저장소에서 쓸 때 (Claude Code)

<스킬 폴더>/prompt-builder/ 에 SKILL.md, prompt_helper.py, prompt_lint.py 를 복사합니다.
USAGE
  exit 2
fi

# 심볼릭 링크로 실행해도 이 스크립트의 실제 위치를 찾습니다 (readlink -f 없이 한 단계씩 따라감).
SELF=$0
while [ -h "$SELF" ]; do
  DIR=$(cd -P "$(dirname "$SELF")" && pwd)
  if command -v readlink >/dev/null 2>&1; then
    LINK=$(readlink "$SELF")
  else
    LINK=$(ls -ld "$SELF" | sed 's/^.* -> //')
  fi
  case $LINK in
    /*) SELF=$LINK ;;
    *) SELF=$DIR/$LINK ;;
  esac
done
SRC=$(cd -P "$(dirname "$SELF")/skills/prompt-builder" && pwd)
DEST="${1%/}/prompt-builder"

for f in SKILL.md prompt_helper.py prompt_lint.py; do
  if [ ! -f "$SRC/$f" ]; then
    echo "원본 파일이 없습니다: $SRC/$f" >&2
    exit 1
  fi
done

# 이미 있는 폴더는 prompt-builder 설치본일 때만 덮어씁니다. SKILL.md 첫 줄이 ---이고,
# 닫는 --- 앞에 name: prompt-builder 줄이 있어야 합니다 (frontmatter가 없으면 설치본이 아닙니다).
is_install() {
  [ -f "$1/SKILL.md" ] && awk '
    NR == 1 { if ($0 !~ /^---[ \t\r]*$/) { bad = 1; exit } next }
    /^---[ \t\r]*$/ { closed = 1; exit }
    /^name:[ \t]*prompt-builder[ \t\r]*$/ { found = 1 }
    END { exit (!bad && closed && found) ? 0 : 1 }
  ' "$1/SKILL.md" 2>/dev/null
}

if [ -e "$DEST" ]; then
  if ! is_install "$DEST"; then
    echo "중단: $DEST 는 prompt-builder 설치본이 아닙니다. 덮어쓰지 않았습니다." >&2
    echo "다른 폴더를 지정하거나, 그 폴더를 직접 확인한 뒤 지우고 다시 실행하세요." >&2
    exit 1
  fi
  ACTION="갱신"
else
  ACTION="설치"
fi

mkdir -p "$DEST"
for f in SKILL.md prompt_helper.py prompt_lint.py; do
  cp "$SRC/$f" "$DEST/$f"
done

echo "prompt-builder $ACTION 완료: $DEST"
for f in SKILL.md prompt_helper.py prompt_lint.py; do
  echo "  - $f"
done
