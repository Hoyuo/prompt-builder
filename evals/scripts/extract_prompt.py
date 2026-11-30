"""평가 결과(stream-json)의 마지막 답에서 프롬프트 코드 블록만 뽑아 파일로 쓴다.
사용법: extract_prompt.py <결과 jsonl> <쓸 파일>"""
import json
import sys
from pathlib import Path

final = None
for line in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines():
    try:
        rec = json.loads(line)
    except ValueError:
        continue
    if rec.get("type") == "result":
        final = rec.get("result", "")
if not final or "```" not in final:
    sys.exit("프롬프트 블록이 없습니다: " + sys.argv[1])
blocks = final.split("```")[1::2]
body = max(blocks, key=len)
body = body.split("\n", 1)[1] if body.splitlines()[0].strip() and ":" not in body.splitlines()[0] else body
Path(sys.argv[2]).write_text(body.strip() + "\n", encoding="utf-8")
print(sys.argv[2], len(body.splitlines()), "줄")
