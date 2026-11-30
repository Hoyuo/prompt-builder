"""채점 자료: 각 요청의 대화(사용자 말과 스킬의 답)를 순서대로 모은다. 채점자는 이것과 속사정 표만 본다.
사용법: collect_for_grading.py <출력 md> <EVAL_DIR:이름,이름,...> ..."""
import json, sys
from pathlib import Path
out = [ "# 채점 자료 — 각 요청의 대화 기록\n" ]
for spec in sys.argv[2:]:
    d, names = spec.split(":")
    d = Path(d)
    for n in names.split(","):
        req = (d / "fx" / n / ".request.txt").read_text(encoding="utf-8")
        out.append(f"\n\n## {n}\n\n**사용자(1턴):** {req}\n")
        t = 1
        while (d / "out" / f"{n}.t{t}.jsonl").exists():
            if t > 1:
                out.append(f"\n**사용자({t}턴):** " + (d / "replies" / f"{n}.t{t}.txt").read_text(encoding="utf-8") + "\n")
            final = ""
            for line in (d / "out" / f"{n}.t{t}.jsonl").read_text(encoding="utf-8").splitlines():
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if r.get("type") == "result":
                    final = r.get("result", "")
            out.append(f"\n**스킬의 답({t}턴):**\n\n{final}\n")
            t += 1
Path(sys.argv[1]).write_text("".join(out), encoding="utf-8")
print(sys.argv[1], len("".join(out)), "자")
