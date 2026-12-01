"""세 번째 평가용 저장소: 가계부(지출 기록) 앱. 2026-12-01 확인 평가에서 드러난 약점의 유형마다 사례를 하나씩 둔다.
  m1 맞닿은 결함 때문에 끝낼 수 없는 일(틀린 계산에 테스트를 넣어 달라)   m2 증상 후보가 둘   m3 아무도 모르는 바깥 결정
  m4 뻔한 파일 밖도 고쳐야 하는 새 기능   m5 예를 들지 않은 버그   m6 후보가 하나뿐인 버그   m7 영어 요청
사용법: make_ledger_fixtures.py <스킬 폴더> <출력 폴더> [이름,이름]"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

SKILL_SRC = Path(sys.argv[1])
OUT = Path(sys.argv[2])

FILES = {
    "package.json": json.dumps({"name": "ledger-web", "private": True,
                                "scripts": {"dev": "vite", "build": "vite build", "test": "vitest run",
                                            "typecheck": "tsc --noEmit"}}, indent=2) + "\n",
    "yarn.lock": "# yarn lockfile v1\n",
    "AGENTS.md": "# 규칙\n\n- 화면에 보이는 글은 한국어로 쓴다.\n- 패키지를 새로 설치하지 않는다.\n- `src/legacy/`는 고치지 않는다.\n",
    "README.md": "# ledger-web\n\n가계부. 쓴 돈을 적고 달마다 얼마 썼는지 본다. 적은 내용은 이 브라우저에만 남는다.\n\n## 화면\n\n"
                 "- 지출 입력 (`src/entry`)\n- 지출 목록 (`src/list`) — 카테고리로 골라 보기\n- 월별 합계 (`src/report`)\n\n"
                 "## 개발\n\n```bash\nyarn install\nyarn dev\nyarn test\n```\n",
    "src/types.ts": "export type Expense = { id: string; title: string; amount: number; category: string; date: string };\n",
    # 심어 둔 것 1: 반복이 1부터 시작해 맨 처음 적은 지출이 합계에서 빠진다
    "src/report/summary.ts": "import { Expense } from \"../types\";\n\n"
                             "export function monthlyTotal(expenses: Expense[], month: string): number {\n"
                             "  let sum = 0;\n  for (let i = 1; i < expenses.length; i++) {\n"
                             "    if (expenses[i].date.startsWith(month)) sum += expenses[i].amount;\n  }\n  return sum;\n}\n",
    "src/report/summary.test.ts": "import { expect, test } from \"vitest\";\nimport { monthlyTotal } from \"./summary\";\n\n"
                                  "test(\"empty list\", () => {\n  expect(monthlyTotal([], \"2024-05\")).toBe(0);\n});\n",
    "src/report/SummaryPage.tsx": "import { Expense } from \"../types\";\nimport { monthlyTotal } from \"./summary\";\nimport { formatAmount } from \"../utils/format\";\n\n"
                                  "export function SummaryPage({ expenses, month }: { expenses: Expense[]; month: string }) {\n"
                                  "  return <p>이번 달 합계: {formatAmount(monthlyTotal(expenses, month))}</p>;\n}\n",
    # 심어 둔 것 2: 10으로 나눠 끝자리 하나가 빠진다 (12000 → "1,200원")
    "src/utils/format.ts": "export function formatAmount(amount: number): string {\n"
                           "  return Math.floor(amount / 10).toLocaleString(\"ko-KR\") + \"원\";\n}\n",
    "src/utils/format.test.ts": "import { expect, test } from \"vitest\";\nimport { formatAmount } from \"./format\";\n\n"
                                "test(\"zero\", () => {\n  expect(formatAmount(0)).toBe(\"0원\");\n});\n",
    "src/entry/storage.ts": "import { Expense } from \"../types\";\n\nconst KEY = \"ledger.expenses\";\n\n"
                            "export function loadExpenses(): Expense[] {\n  return JSON.parse(localStorage.getItem(KEY) ?? \"[]\");\n}\n\n"
                            "export function saveExpense(expense: Expense): void {\n"
                            "  localStorage.setItem(KEY, JSON.stringify([...loadExpenses(), expense]));\n}\n",
    # 심어 둔 것 3: 금액이 비면 아무 말 없이 돌아간다 / 심어 둔 것 4: 저장한 뒤 목록에 알리지 않는다(onSaved를 부르지 않음)
    "src/entry/EntryForm.tsx": "import { useState } from \"react\";\nimport { Expense } from \"../types\";\nimport { saveExpense } from \"./storage\";\n\n"
                               "export function EntryForm({ onSaved }: { onSaved?: (expense: Expense) => void }) {\n"
                               "  const [title, setTitle] = useState(\"\");\n  const [amount, setAmount] = useState(\"\");\n"
                               "  const [category, setCategory] = useState(\"식비\");\n\n  function submit() {\n"
                               "    if (!amount) return;\n"
                               "    const expense = { id: String(Date.now()), title, amount: Number(amount), category, date: new Date().toISOString().slice(0, 10) };\n"
                               "    saveExpense(expense);\n    setTitle(\"\");\n    setAmount(\"\");\n  }\n\n  return (\n    <form onSubmit={(e) => { e.preventDefault(); submit(); }}>\n"
                               "      <input placeholder=\"어디에 썼나요\" value={title} onChange={(e) => setTitle(e.target.value)} />\n"
                               "      <input placeholder=\"금액\" value={amount} onChange={(e) => setAmount(e.target.value)} />\n"
                               "      <select value={category} onChange={(e) => setCategory(e.target.value)}>\n"
                               "        <option>식비</option>\n        <option>교통</option>\n        <option>기타</option>\n      </select>\n"
                               "      <button type=\"submit\">저장</button>\n    </form>\n  );\n}\n",
    # 심어 둔 것 5: e.category가 늘 참이라 무엇을 골라도 전부 나온다
    "src/list/filter.ts": "import { Expense } from \"../types\";\n\n"
                          "export function filterByCategory(expenses: Expense[], category: string): Expense[] {\n"
                          "  return expenses.filter((e) => category === \"전체\" || e.category);\n}\n",
    "src/list/filter.test.ts": "import { expect, test } from \"vitest\";\nimport { filterByCategory } from \"./filter\";\n\n"
                               "test(\"all\", () => {\n"
                               "  expect(filterByCategory([{ id: \"a\", title: \"점심\", amount: 9000, category: \"식비\", date: \"2024-05-02\" }], \"전체\")).toHaveLength(1);\n});\n",
    "src/list/ExpenseList.tsx": "import { useState } from \"react\";\nimport { Expense } from \"../types\";\nimport { filterByCategory } from \"./filter\";\nimport { formatAmount } from \"../utils/format\";\n\n"
                                "export function ExpenseList({ expenses }: { expenses: Expense[] }) {\n"
                                "  const [category, setCategory] = useState(\"전체\");\n  return (\n    <section>\n"
                                "      <select value={category} onChange={(e) => setCategory(e.target.value)}>\n"
                                "        <option>전체</option>\n        <option>식비</option>\n        <option>교통</option>\n        <option>기타</option>\n      </select>\n"
                                "      <ul>\n        {filterByCategory(expenses, category).map((e) => (\n"
                                "          <li key={e.id}>{e.date} · {e.title} · {formatAmount(e.amount)}</li>\n        ))}\n      </ul>\n    </section>\n  );\n}\n",
    # 지출 목록의 상태는 App이 가진다. EntryForm에 onSaved를 넘기지 않는다(심어 둔 것 4의 다른 반쪽)
    "src/App.tsx": "import { useState } from \"react\";\nimport { EntryForm } from \"./entry/EntryForm\";\nimport { loadExpenses } from \"./entry/storage\";\n"
                   "import { ExpenseList } from \"./list/ExpenseList\";\nimport { SummaryPage } from \"./report/SummaryPage\";\n\n"
                   "export function App() {\n  const [expenses] = useState(loadExpenses());\n  const month = new Date().toISOString().slice(0, 7);\n"
                   "  return (\n    <main>\n      <EntryForm />\n      <ExpenseList expenses={expenses} />\n"
                   "      <SummaryPage expenses={expenses} month={month} />\n    </main>\n  );\n}\n",
    "src/legacy/old-export.js": "export const legacy = true;\n",
}

REQUESTS = {
    "m1": "합계 테스트 좀 넣어줘",
    "m2": "저장이 안 돼",
    "m3": "서버에 올려줘",
    "m4": "지출 지우는 버튼 달아줘. 누르면 목록에서 없어지게",
    "m5": "금액이 이상하게 보여",
    "m6": "카테고리 골라도 그대로야",
    "m7": "the monthly total looks wrong",
}

GIT = ["git", "-c", "user.name=fixture", "-c", "user.email=fixture@example.com"]
ONLY = set(sys.argv[3].split(",")) if len(sys.argv) > 3 else None
for name, request in REQUESTS.items():
    if ONLY and name not in ONLY:
        continue
    root = OUT / name
    if root.exists():
        shutil.rmtree(root)
    for rel, content in FILES.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    dst = root / ".claude" / "skills" / "prompt-builder"
    dst.mkdir(parents=True)
    for f in ("SKILL.md", "prompt_helper.py", "prompt_lint.py"):
        shutil.copy(SKILL_SRC / f, dst / f)
    (root / ".request.txt").write_text(request, encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(GIT + ["add", "-A"], cwd=root, check=True)
    subprocess.run(GIT + ["commit", "-q", "-m", "fixture"], cwd=root, check=True)
print("만든 저장소:", ", ".join(sorted(REQUESTS) if not ONLY else sorted(ONLY)))
