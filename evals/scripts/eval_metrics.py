"""평가 결과에서 셀 수 있는 것을 센다 (새 형식 기준). 사용법: eval_metrics.py <out 폴더> <이름...>
각 요청의 마지막 턴 답에서: 질문만 했는지, 프롬프트가 있는지, 과정 이야기가 섞였는지, 칸이 다 있는지,
완료 기준마다 확인이 있는지(종류), 가정 수, 작업 규칙이 그대로인지, 상황에 코드 표기가 있는지, 대상 파일 수."""
import json
import re
import sys
from pathlib import Path

OUT = Path(sys.argv[1])
names = sys.argv[2:]

RULE_HEADS = ["고치기 전에 대상 파일과 관련 코드를 직접 읽고", "완료 기준을 채우는 데 필요한 만큼만 바꾼다",
              "다 고친 뒤 완료 기준을 하나씩", "결과는 완료 기준별로 보고한다", "대상 밖을 고쳐야 하거나",
              "커밋·push·PR·배포·삭제는 사용자가"]
FIELDS = ["요청 원문", "상황", "목표", "대상", "완료 기준", "검증", "제약", "가정", "작업 규칙"]
PROCESS = re.compile(r"lint|린트|점검을 통과|단계|스크립트|helper|통과했습니다", re.I)
CODEISH = re.compile(r"`|[\w\-]+/[\w\-./]+|\b\w+\.(tsx?|jsx?|py|css|md|json|html)\b|\b[a-z]+[A-Z][A-Za-z]*\b|\b[a-z]+_[a-z_]+\b|\w+\(")


def final_of(name):
    files = sorted(OUT.glob(f"{name}.t*.jsonl"), key=lambda p: int(re.search(r"\.t(\d+)\.", p.name).group(1)))
    turns, final, edits = len(files), "", 0
    for f in files:
        for line in f.read_text(encoding="utf-8").splitlines():
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if rec.get("type") == "result" and f == files[-1]:
                final = rec.get("result", "")
            for b in ((rec.get("message") or {}).get("content") or []):
                if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") in ("Edit", "Write"):
                    edits += 1
    return turns, final, edits


def field(body, name):
    m = re.search(rf"^{name}\s*:(.*?)(?=^(?:{'|'.join(FIELDS + ['참고'])})\s*:|\Z)", body, re.M | re.S)
    return m.group(1).strip() if m else None


rows = []
for n in names:
    turns, final, edits = final_of(n)
    blocks = re.findall(r"```[^\n]*\n(.*?)```", final, re.S)
    prompts = [b for b in blocks if re.search(r"^(요청 원문|목표)\s*:", b, re.M)]
    outside = re.sub(r"```.*?```", " ", final, flags=re.S)
    row = {"이름": n, "사용자 답": turns - 1, "프롬프트": len(prompts), "과정 말": bool(PROCESS.search(outside)),
           "이해 요약": "이렇게 이해했습니다" in outside, "파일 수정": edits}
    if prompts:
        b = prompts[0]
        crit = field(b, "완료 기준") or ""
        items = [l.strip() for l in crit.splitlines() if l.strip().startswith(("-", "*"))]
        with_how = [i for i in items if re.search(r"확인\s*[:：]", i)]
        kinds = {"기존 테스트": 0, "테스트 추가": 0, "사람이 직접": 0, "기타": 0}
        for i in with_how:
            how = re.split(r"확인\s*[:：]", i, 1)[1]
            k = "사람이 직접" if "사람" in how else "테스트 추가" if "추가" in how else "기존 테스트" if "기존" in how else "기타"
            kinds[k] += 1
        assume = field(b, "가정") or ""
        n_assume = 0 if assume.strip() in ("없음", "") else max(1, len([l for l in assume.splitlines() if l.strip().startswith(("-", "*"))]))
        rules = field(b, "작업 규칙") or ""
        target = field(b, "대상") or ""
        situ = field(b, "상황") or ""
        row.update({"빠진 칸": [f for f in FIELDS if field(b, f) is None], "기준": len(items), "확인 있음": len(with_how),
                    "확인 종류": {k: v for k, v in kinds.items() if v}, "가정": n_assume,
                    "규칙 6줄": sum(h in rules for h in RULE_HEADS), "상황 코드표기": bool(CODEISH.search(situ)),
                    "대상 파일": len(re.findall(r"[\w./\-]+\.\w{1,5}\b", target))})
    rows.append(row)

for r in rows:
    print(" | ".join(f"{k}={v}" for k, v in r.items()))
done = [r for r in rows if r["프롬프트"]]
if done:
    print(f"\n프롬프트가 나온 {len(done)}건 중: 과정 말 {sum(r['과정 말'] for r in done)} | 이해 요약 {sum(r['이해 요약'] for r in done)}"
          f" | 칸 다 있음 {sum(not r['빠진 칸'] for r in done)} | 기준마다 확인 {sum(r['기준'] == r['확인 있음'] and r['기준'] > 0 for r in done)}"
          f" | 가정 0개 {sum(r['가정'] == 0 for r in done)} | 규칙 그대로 {sum(r['규칙 6줄'] == 6 for r in done)}"
          f" | 상황 코드표기 {sum(r['상황 코드표기'] for r in done)} | 파일 수정 {sum(r['파일 수정'] for r in rows)}")
