"""일반화 평가용 저장소: 쇼핑몰과 전혀 다른 할 일 관리 앱. 버그·빈 곳을 심고 요청을 하나씩 배정한다.
사용법: make_todo_fixtures.py <스킬 폴더> <출력 폴더> [이름,이름]"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

SKILL_SRC = Path(sys.argv[1])
OUT = Path(sys.argv[2])

FILES = {
    "package.json": json.dumps({"name": "todo-web", "private": True,
                                "scripts": {"dev": "vite", "build": "vite build", "test": "vitest run", "lint": "eslint ."}},
                               indent=2) + "\n",
    "package-lock.json": "{}\n",
    "AGENTS.md": "# 규칙\n\n- 화면 문구는 한국어로 쓴다.\n- 외부 라이브러리를 새로 넣지 않는다.\n- `src/vendor/`는 고치지 않는다.\n",
    "README.md": "# todo-web\n\n할 일 관리 앱.\n\n## 화면\n\n- 할 일 목록 (`src/todos`) — 전체 / 진행 중 / 끝냄 필터, 마감까지 남은 날\n"
                 "- 검색 (`src/search`)\n- 설정 (`src/settings`) — 다크 모드\n- 동기화 (`src/sync`)\n\n## 개발\n\n```bash\nnpm install\nnpm test\n```\n",
    "src/todos/todo.ts": "export type Todo = { id: string; title: string; done: boolean; due: string };\n\n"
                         "export function filterTodos(todos: Todo[], filter: \"all\" | \"active\" | \"done\"): Todo[] {\n"
                         "  if (filter === \"active\") return todos.filter((t) => t.done !== false || !t.done);\n"
                         "  if (filter === \"done\") return todos.filter((t) => t.done);\n  return todos;\n}\n\n"
                         "export function daysLeft(due: string, today: Date): number {\n"
                         "  const ms = new Date(due).getTime() - today.getTime();\n  return Math.floor(ms / 86400000) - 1;\n}\n",
    "src/todos/todo.test.ts": "import { expect, test } from \"vitest\";\nimport { filterTodos } from \"./todo\";\n\n"
                              "test(\"done filter\", () => {\n"
                              "  expect(filterTodos([{ id: \"a\", title: \"A\", done: true, due: \"2024-11-30\" }], \"done\")).toHaveLength(1);\n});\n",
    "src/todos/TodoList.tsx": "import { useState } from \"react\";\nimport { Todo, filterTodos, daysLeft } from \"./todo\";\n\n"
                              "export function TodoList({ todos }: { todos: Todo[] }) {\n"
                              "  const [filter, setFilter] = useState<\"all\" | \"active\" | \"done\">(\"all\");\n  return (\n    <section>\n"
                              "      <button onClick={() => setFilter(\"all\")}>전체</button>\n"
                              "      <button onClick={() => setFilter(\"active\")}>진행 중</button>\n"
                              "      <button onClick={() => setFilter(\"done\")}>끝냄</button>\n      <ul>\n"
                              "        {filterTodos(todos, filter).map((t) => (\n          <li key={t.id}>\n"
                              "            {t.title} · {daysLeft(t.due, new Date())}일 남음\n"
                              "            <button className=\"remind\">알림 받기</button>\n          </li>\n        ))}\n"
                              "      </ul>\n    </section>\n  );\n}\n",
    "src/search/search.ts": "import { Todo } from \"../todos/todo\";\n\nexport function searchTodos(todos: Todo[], q: string): Todo[] {\n"
                            "  return todos.filter((t) => t.title.startsWith(q));\n}\n",
    "src/search/SearchBox.tsx": "import { useState } from \"react\";\nimport { Todo } from \"../todos/todo\";\nimport { searchTodos } from \"./search\";\n\n"
                                "export function SearchBox({ todos }: { todos: Todo[] }) {\n  const [q, setQ] = useState(\"\");\n  return (\n    <div>\n"
                                "      <input placeholder=\"할 일 검색\" value={q} onChange={(e) => setQ(e.target.value)} />\n"
                                "      <ul>{searchTodos(todos, q).map((t) => <li key={t.id}>{t.title}</li>)}</ul>\n    </div>\n  );\n}\n",
    "src/settings/SettingsPage.tsx": "import { useState } from \"react\";\n\nexport function SettingsPage() {\n"
                                     "  const [dark, setDark] = useState(false);\n  return (\n    <label>\n"
                                     "      <input type=\"checkbox\" checked={dark} onChange={(e) => setDark(e.target.checked)} /> 다크 모드\n"
                                     "    </label>\n  );\n}\n",
    "src/styles.css": "body { background: white; color: #222; }\nbody.dark { background: #111; color: #eee; }\n",
    "src/sync/sync.ts": "import { Todo } from \"../todos/todo\";\n\nexport async function syncAll(todos: Todo[]) {\n"
                        "  for (const t of todos) {\n    await fetch(`/api/todos/${t.id}`, { method: \"PUT\", body: JSON.stringify(t) });\n  }\n}\n",
    "src/sync/SyncButton.tsx": "import { syncAll } from \"./sync\";\nimport { Todo } from \"../todos/todo\";\n\n"
                               "export function SyncButton({ todos }: { todos: Todo[] }) {\n"
                               "  return <button onClick={() => syncAll(todos)}>동기화</button>;\n}\n",
    "src/vendor/date-lib.js": "export const vendored = true;\n",
}

REQUESTS = {
    "g1": "할 일 목록이 이상해",
    "g2": "다크 모드 안 먹어",
    "g3": "검색 좀 제대로 되게",
    "g4": "알림 기능 넣어줘",
    "g5": "동기화 너무 오래 걸림",
    "g6": "마감 며칠 남았는지가 하루씩 틀려",
    "g7": "the todo filter is wrong",
    "g8": "이거 왜 이래?",
    "g9": "검색해도 안 나와",      # 2026-12-01 추가: 같은 말로 설명되는 곳이 둘(앞 글자로만 찾음 / 대소문자를 가림)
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
