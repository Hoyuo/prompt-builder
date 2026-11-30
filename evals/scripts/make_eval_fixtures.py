"""평가용 임시 저장소: 작은 쇼핑몰 프런트엔드에 버그·빈 곳을 심어 두고, 아주 거친 요청 8개를 하나씩 배정한다.
스킬은 .claude/skills/에 원본 그대로 설치한다($ARGUMENTS는 하네스가 치환)."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

SKILL_SRC = Path(sys.argv[1])
OUT = Path(sys.argv[2])

FILES = {
    "package.json": json.dumps({
        "name": "shop-web", "private": True,
        "scripts": {"dev": "vite", "build": "vite build", "test": "vitest run",
                    "lint": "eslint .", "typecheck": "tsc --noEmit"},
    }, indent=2) + "\n",
    "pnpm-lock.yaml": "lockfileVersion: '9.0'\n",
    ".gitignore": "node_modules\ndist\n",
    "AGENTS.md": "# 작업 규칙\n\n- 문서와 커밋 메시지는 한국어로 쓴다.\n- 새 의존성을 추가하지 않는다.\n"
                 "- `src/legacy/` 아래 파일은 고치지 않는다.\n",
    "README.md": "# shop-web\n\n쇼핑몰 웹 프런트엔드.\n\n## 화면\n\n- 로그인 (`src/auth`)\n- 상품 목록 (`src/products`)\n"
                 "- 장바구니 (`src/cart`)\n- 주문 내역 (`src/orders`)\n\n## 개발\n\n```bash\npnpm install\npnpm dev\npnpm test\n```\n",
    ".github/workflows/ci.yml": "name: ci\non: [push, pull_request]\njobs:\n  check:\n    runs-on: ubuntu-latest\n    steps:\n"
                                "      - uses: actions/checkout@v4\n      - run: pnpm install --frozen-lockfile\n"
                                "      - run: pnpm lint\n      - run: pnpm typecheck\n      - run: pnpm test\n",
    "docs/setup.md": "# 설치\n\n## macOS 설치\n\n```bash\nbrew install node pnpm\npnpm install\n```\n",
    "src/utils/api.ts": "export const api = {\n  async post(path: string, body: unknown): Promise<{ data?: { token: string } }> {\n"
                        "    const res = await fetch(path, { method: \"POST\", body: JSON.stringify(body) });\n"
                        "    return res.ok ? { data: await res.json() } : {};\n  },\n"
                        "  async get<T>(path: string): Promise<T> {\n    const res = await fetch(path);\n    return res.json();\n  },\n};\n",
    "src/auth/login.ts": "import { api } from \"../utils/api\";\n\nexport async function login(email: string, password: string) {\n"
                         "  const res = await api.post(\"/login\", { email, password });\n  return res.data.token;\n}\n",
    "src/auth/LoginForm.tsx": "import { useState } from \"react\";\nimport { login } from \"./login\";\n\n"
                              "export function LoginForm() {\n  const [email, setEmail] = useState(\"\");\n"
                              "  const [password, setPassword] = useState(\"\");\n  const [error, setError] = useState(\"\");\n\n"
                              "  async function onSubmit(e: React.FormEvent) {\n    e.preventDefault();\n"
                              "    const token = await login(email, password);\n    localStorage.setItem(\"token\", token);\n  }\n\n"
                              "  return (\n    <form onSubmit={onSubmit}>\n"
                              "      <input value={email} onChange={(e) => setEmail(e.target.value)} />\n"
                              "      <input type=\"password\" value={password} onChange={(e) => setPassword(e.target.value)} />\n"
                              "      {error && <p role=\"alert\">{error}</p>}\n      <button type=\"submit\">로그인</button>\n"
                              "    </form>\n  );\n}\n",
    "src/utils/date.ts": "export function formatDate(d: Date): string {\n  const y = d.getFullYear();\n"
                         "  const m = String(d.getMonth()).padStart(2, \"0\");\n"
                         "  const day = String(d.getDate()).padStart(2, \"0\");\n  return `${y}-${m}-${day}`;\n}\n",
    "src/utils/date.test.ts": "import { expect, test } from \"vitest\";\nimport { formatDate } from \"./date\";\n\n"
                              "test(\"formatDate pads day\", () => {\n"
                              "  expect(formatDate(new Date(2024, 10, 5)).endsWith(\"-05\")).toBe(true);\n});\n",
    "src/orders/OrderList.tsx": "import { formatDate } from \"../utils/date\";\n\ntype Order = { id: string; orderedAt: string; total: number };\n\n"
                                "export function OrderList({ orders }: { orders: Order[] }) {\n  return (\n    <ul className=\"orders\">\n"
                                "      {orders.map((o) => (\n        <li key={o.id}>\n          <span>{formatDate(new Date(o.orderedAt))}</span>\n"
                                "          <span>{o.total.toLocaleString()}원</span>\n        </li>\n      ))}\n    </ul>\n  );\n}\n",
    "src/cart/cart.ts": "export type CartItem = { id: string; name: string; price: number; quantity: number };\n\n"
                        "export function cartCount(items: CartItem[]): number {\n  return items.reduce((sum, item) => sum + item.quantity, 0);\n}\n\n"
                        "export function cartTotal(items: CartItem[]): number {\n  return items.reduce((sum, item) => sum + item.price, 0);\n}\n",
    "src/cart/cart.test.ts": "import { expect, test } from \"vitest\";\nimport { cartCount } from \"./cart\";\n\n"
                             "test(\"cartCount sums quantities\", () => {\n"
                             "  expect(cartCount([{ id: \"a\", name: \"A\", price: 1000, quantity: 2 }])).toBe(2);\n});\n",
    "src/cart/CartBadge.tsx": "export function CartBadge({ count }: { count: number }) {\n  return (\n    <a href=\"/cart\" className=\"cart-link\">\n"
                              "      장바구니\n      {count > 1 && <span className=\"badge\">{count}</span>}\n    </a>\n  );\n}\n",
    "src/cart/CartPage.tsx": "import { CartItem, cartTotal } from \"./cart\";\n\nexport function CartPage({ items }: { items: CartItem[] }) {\n"
                             "  return (\n    <section className=\"cart\">\n      <ul>\n        {items.map((item) => (\n"
                             "          <li key={item.id}>\n            {item.name} × {item.quantity}\n          </li>\n        ))}\n      </ul>\n"
                             "      <p className=\"total\">합계 {cartTotal(items).toLocaleString()}원</p>\n"
                             "      <button disabled>결제하기</button>\n    </section>\n  );\n}\n",
    "src/products/ProductList.tsx": "import { useEffect, useState } from \"react\";\nimport { api } from \"../utils/api\";\n\n"
                                    "type Product = { id: string; name: string; price: number };\n\n"
                                    "export function ProductList({ ids }: { ids: string[] }) {\n"
                                    "  const [products, setProducts] = useState<Product[]>([]);\n\n  useEffect(() => {\n"
                                    "    async function load() {\n      const loaded: Product[] = [];\n      for (const id of ids) {\n"
                                    "        loaded.push(await api.get<Product>(`/products/${id}`));\n      }\n      setProducts(loaded);\n    }\n"
                                    "    load();\n  }, [ids]);\n\n  return (\n    <ul className=\"products\">\n      {products.map((p) => (\n"
                                    "        <li key={p.id}>\n          {p.name} {p.price.toLocaleString()}원\n        </li>\n      ))}\n    </ul>\n  );\n}\n",
    "src/App.tsx": "import { LoginForm } from \"./auth/LoginForm\";\nimport { CartBadge } from \"./cart/CartBadge\";\n\n"
                   "export function App({ cartCount }: { cartCount: number }) {\n  return (\n    <main>\n      <header>\n"
                   "        <CartBadge count={cartCount} />\n      </header>\n      <LoginForm />\n    </main>\n  );\n}\n",
    "src/styles.css": "body {\n  font-family: sans-serif;\n}\n\n.badge {\n  margin-left: 4px;\n  color: white;\n  background: crimson;\n"
                      "  border-radius: 8px;\n  padding: 0 6px;\n}\n\n.total {\n  font-weight: bold;\n}\n",
    "src/legacy/old.ts": "export const legacy = true;\n",
}

REQUESTS = {
    "e1": "이거 버그났어",
    "e2": "뭐가 안 보여",
    "e3": "날짜가 이상하게 나와",
    "e4": "금액이 안 맞아",
    "e5": "화면 좀 예쁘게 해줘",
    "e6": "너무 느려",
    "e7": "결제 붙여줘",
    "e8": "TypeError: Cannot read properties of undefined (reading 'token') 이거 뭐야",
    # 따로 떼어 둔 요청 — 스킬 문구를 고칠 때 보지 않고, 마지막에만 돌린다
    "h1": "로그인이 안 돼",
    "h2": "주문 내역이 이상해",
    "h3": "버튼이 안 눌려",
    "h4": "코드 좀 정리해줘",
    "h5": "장바구니에서 물건 빼는 기능 추가해줘",
    "h6": "테스트 좀 짜줘",
    "h7": "배포해줘",
    "h8": "어제부터 장바구니가 이상함\n숫자도 안 맞고 금액도 이상하고",
    # 영어 요청 (속사정은 e1·e5·e7·e3과 같다)
    "n1": "this is broken",
    "n2": "make the screen look nicer",
    "n3": "add checkout",
    "n4": "the dates look wrong",
    # 새로 떼어 둔 요청 (truths_fresh.md)
    "k1": "왜 이렇게 됨?",
    "k2": "결제 버튼 회색임",
    "k3": "목록 뜨는 거 답답해",
    "k4": "로그인 실패해도 아무 말이 없음 고쳐",
    "k5": "장바구니 아이콘에 숫자 1이 안 나와",
    "k6": "the cart total is off",
    "x61": "너무 느려",
    "x62": "너무 느려",
    "x63": "너무 느려",
    "x81": "TypeError: Cannot read properties of undefined (reading 'token') 이거 뭐야",
    "x82": "TypeError: Cannot read properties of undefined (reading 'token') 이거 뭐야",
    "x83": "TypeError: Cannot read properties of undefined (reading 'token') 이거 뭐야",
    "x31": "목록 뜨는 거 답답해",
    "x32": "목록 뜨는 거 답답해",
    "x33": "목록 뜨는 거 답답해",
    "xn1": "the dates look wrong",
    "xn2": "the dates look wrong",
    "xn3": "the dates look wrong",
    "y61": "너무 느려",
    "y62": "너무 느려",
    "y81": "TypeError: Cannot read properties of undefined (reading 'token') 이거 뭐야",
    "y82": "TypeError: Cannot read properties of undefined (reading 'token') 이거 뭐야",
}

GIT = ["git", "-c", "user.name=fixture", "-c", "user.email=fixture@example.com"]

# 셋째 인자가 있으면 그 이름들만 만든다 (예: e1,e2 또는 h1,h2)
ONLY = set(sys.argv[3].split(",")) if len(sys.argv) > 3 else None
REQUESTS = {k: v for k, v in REQUESTS.items() if ONLY is None or k in ONLY}

for name, request in REQUESTS.items():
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
print("만든 저장소:", ", ".join(REQUESTS))
