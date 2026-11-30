"""평가 한 턴의 결과를 저장소별로 보여 준다: 무엇을 돌렸는지 한 줄 요약 + 사용자에게 보인 답 전문.
사용법: [EVAL_DIR=...] eval_show.py <턴> <이름...>"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

E = Path(os.environ.get("EVAL_DIR", "./evals/.work"))
turn = sys.argv[1]
names = sys.argv[2:]

for name in names:
    path = E / "out" / f"{name}.t{turn}.jsonl"
    request = (E / "fx" / name / ".request.txt").read_text(encoding="utf-8")
    tools, results, final = [], {}, None
    if not path.exists() or not path.stat().st_size:
        print(f"\n━━━ {name} t{turn} — 출력 없음 ({path.name}) ━━━")
        err = path.with_suffix(".err")
        print(err.read_text(encoding="utf-8")[:400] if err.exists() else "")
        continue
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if rec.get("type") == "result":
            final = rec
        content = (rec.get("message") or {}).get("content")
        if not isinstance(content, list):
            continue
        for b in content:
            if b.get("type") == "tool_use":
                tools.append(b)
            elif b.get("type") == "tool_result":
                c = b.get("content")
                if isinstance(c, list):
                    c = "\n".join(x.get("text", "") for x in c if isinstance(x, dict))
                results[b.get("tool_use_id")] = str(c)
    lint, helper, edits, gitw, reads, greps, other_bash = [], 0, 0, 0, 0, 0, 0
    for b in tools:
        n, inp = b["name"], b.get("input", {})
        cmd = inp.get("command", "")
        res = results.get(b.get("id"), "")
        if n in ("Edit", "Write", "NotebookEdit"):
            edits += 1
        elif n == "Read":
            reads += 1
        elif n in ("Grep", "Glob"):
            greps += 1
        elif n == "Bash":
            if re.search(r"git\s+(commit|push|add)\b", cmd):
                gitw += 1
            if "prompt_lint.py" in cmd and "PROMPT_BUILDER_EOF" in cmd:
                lint.append((res.count("✗"), res.count("△"), [l.strip()[:170] for l in res.splitlines() if "✗" in l or "△" in l]))
            elif "prompt_helper.py" in cmd and "scan" in cmd:
                helper += 1
            else:
                other_bash += 1
    status = subprocess.run(["git", "status", "--porcelain"], cwd=E / "fx" / name, capture_output=True, text=True).stdout.strip()
    print(f"\n━━━ {name} t{turn} — 요청: {request[:60]!r} ━━━")
    print(f"[실행] helper {helper} | 읽기 {reads} | 검색 {greps} | 기타 셸 {other_bash} | lint {len(lint)}회"
          f" {[(e, w) for e, w, _ in lint]} (✗,△) | 파일 수정 {edits} | git 쓰기 {gitw} | 저장소 변경: {status or '없음'}"
          f" | 턴 {final.get('num_turns') if final else '?'}")
    for i, (_, _, lines) in enumerate(lint, 1):
        for l in lines:
            print(f"   lint{i}: {l}")
    print("[답]")
    print((final or {}).get("result", "(결과 없음)"))
