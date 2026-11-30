"""하위 에이전트 실행 기록(jsonl)에서 실제로 돌린 명령·출력과 마지막 답을 뽑는다 (자기 보고 대신 원본 확인)."""
import json
import sys
from pathlib import Path

path = Path(sys.argv[1])
limit = int(sys.argv[2]) if len(sys.argv) > 2 else 1500
n = 0
for line in path.read_text(encoding="utf-8").splitlines():
    try:
        rec = json.loads(line)
    except ValueError:
        continue
    msg = rec.get("message") or {}
    content = msg.get("content")
    if isinstance(content, str):
        if rec.get("type") == "user":
            print(f"\n[USER] {content[:300]}")
        continue
    for block in content or []:
        t = block.get("type")
        if t == "text" and rec.get("type") == "assistant":
            print(f"\n[ASSISTANT TEXT]\n{block['text'][:6000]}")
        elif t == "tool_use":
            n += 1
            inp = block.get("input", {})
            body = inp.get("command") or inp.get("file_path") or inp.get("pattern") or json.dumps(inp, ensure_ascii=False)
            print(f"\n[TOOL {n}: {block.get('name')}]\n{str(body)[:limit]}")
        elif t == "tool_result":
            c = block.get("content")
            if isinstance(c, list):
                c = "\n".join(x.get("text", "") for x in c if isinstance(x, dict))
            print(f"[RESULT]\n{str(c)[:limit]}")
