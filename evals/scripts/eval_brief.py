"""평가 결과를 짧게 본다: 답에서 프롬프트 밖의 말은 그대로, 프롬프트는 작업 규칙을 빼고 줄마다 잘라서.
사용법: [EVAL_DIR=...] eval_brief.py <턴> <이름...>"""
import json
import os
import re
import sys
from pathlib import Path

E = Path(os.environ.get("EVAL_DIR", "./evals/.work"))
turn, names = sys.argv[1], sys.argv[2:]
W = int(os.environ.get("WIDTH", "175"))

for name in names:
    path = E / "out" / f"{name}.t{turn}.jsonl"
    final, lint = None, []
    for line in path.read_text(encoding="utf-8").splitlines() if path.exists() else []:
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if rec.get("type") == "result":
            final = rec.get("result", "")
        for b in ((rec.get("message") or {}).get("content") or []):
            if isinstance(b, dict) and b.get("type") == "tool_result":
                c = b.get("content")
                c = "\n".join(x.get("text", "") for x in c if isinstance(x, dict)) if isinstance(c, list) else str(c)
                if "판정:" in c:
                    lint.append((c.count("✗"), c.count("△"), [l.strip()[:150] for l in c.splitlines() if "✗" in l or "△" in l]))
    req = (E / "fx" / name / ".request.txt").read_text(encoding="utf-8").replace("\n", " / ")
    print(f"\n━━ {name} t{turn} · {req[:50]} · lint {[(e, w) for e, w, _ in lint]}")
    for _, _, ls in lint:
        for l in ls:
            print("   ·", l)
    if final is None:
        print("   (결과 없음)", (path.with_suffix(".err").read_text(encoding="utf-8")[:200] if path.with_suffix(".err").exists() else ""))
        continue
    out, in_block, in_rules = [], False, False
    for l in final.splitlines():
        if l.strip().startswith("```"):
            in_block, in_rules = not in_block, False
            out.append("```")
            continue
        if in_block:
            if l.startswith("작업 규칙"):
                in_rules = True
                out.append("작업 규칙: …")
                continue
            if in_rules:
                continue
        if l.strip():
            out.append(l[:W])
    print("\n".join(out))
