"""실행까지 해 볼 수 있는 평가용 저장소 (파이썬, 표준 라이브러리만, `make test`가 실제로 돈다).
사용법: make_py_fixture.py <스킬 폴더 또는 "-"> <만들 폴더> — "-"이면 스킬 없이 저장소만 만든다."""
import shutil
import subprocess
import sys
from pathlib import Path

SKILL_SRC = None if sys.argv[1] == "-" else Path(sys.argv[1])
ROOT = Path(sys.argv[2])

FILES = {
    ".gitignore": "__pycache__/\n*.pyc\n",
    "AGENTS.md": "# 작업 규칙\n\n- 문서와 커밋 메시지는 한국어로 쓴다.\n- 표준 라이브러리만 쓴다. 새 의존성을 추가하지 않는다.\n",
    "README.md": "# shop\n\n작은 쇼핑몰 서버. 화면은 HTML 문자열로 만든다.\n\n## 화면\n\n- 로그인 (`shop/auth.py`, `shop/views.py`)\n"
                 "- 장바구니 (`shop/cart.py`, `shop/views.py`)\n- 주문 내역 (`shop/dates.py`, `shop/views.py`)\n\n## 테스트\n\n```bash\nmake test\n```\n",
    "Makefile": "test:\n\tpython3 -m unittest discover -s tests -q\n",
    "shop/__init__.py": "",
    "shop/cart.py": 'def cart_count(items):\n    """장바구니에 담긴 물건 수(수량 합계)"""\n    return sum(item["quantity"] for item in items)\n\n\n'
                    'def cart_total(items):\n    """장바구니 합계 금액"""\n    return sum(item["price"] for item in items)\n',
    "shop/dates.py": 'def format_date(d):\n    """주문 날짜를 2024-11-05 모양으로"""\n    return "%04d-%02d-%02d" % (d.year, d.month - 1, d.day)\n',
    "shop/auth.py": 'USERS = {"kim@example.com": "pw1234"}\n\n\ndef login(email, password):\n    """맞으면 토큰을 돌려준다"""\n'
                    '    if USERS[email] != password:\n        raise ValueError("wrong password")\n    return "token-" + email\n',
    "shop/views.py": 'from shop.auth import login\nfrom shop.cart import cart_count, cart_total\nfrom shop.dates import format_date\n\n\n'
                     'def render_cart_badge(items):\n    count = cart_count(items)\n'
                     '    badge = \'<span class="badge">%d</span>\' % count if count > 1 else ""\n'
                     '    return \'<a href="/cart">장바구니%s</a>\' % badge\n\n\n'
                     'def render_cart(items):\n    rows = "".join("<li>%s × %d</li>" % (i["name"], i["quantity"]) for i in items)\n'
                     '    total = format(cart_total(items), ",")\n'
                     '    return \'<ul>%s</ul><p class="total">합계 %s원</p><button disabled>결제하기</button>\' % (rows, total)\n\n\n'
                     'def render_orders(orders):\n'
                     '    rows = "".join("<li>%s %s원</li>" % (format_date(o["ordered_at"]), format(o["total"], ",")) for o in orders)\n'
                     '    return \'<ul class="orders">%s</ul>\' % rows\n\n\n'
                     'def render_login(error=""):\n    alert = \'<p role="alert">%s</p>\' % error if error else ""\n'
                     '    return (\'<form method="post"><input name="email"><input name="password" type="password">\'\n'
                     '            \'%s<button>로그인</button></form>\' % alert)\n\n\n'
                     'def handle_login(form):\n    """로그인 폼을 처리해 다음에 보여 줄 화면(HTML)을 돌려준다"""\n'
                     '    token = login(form["email"], form["password"])\n'
                     '    return \'<p>환영합니다</p><input type="hidden" name="token" value="%s">\' % token\n',
    "tests/__init__.py": "",
    "tests/test_cart.py": 'import unittest\n\nfrom shop.cart import cart_count\n\n\nclass CartTest(unittest.TestCase):\n'
                          '    def test_count_sums_quantities(self):\n'
                          '        self.assertEqual(cart_count([{"name": "A", "price": 1000, "quantity": 2}]), 2)\n',
    "tests/test_dates.py": 'import unittest\nfrom datetime import date\n\nfrom shop.dates import format_date\n\n\nclass DateTest(unittest.TestCase):\n'
                           '    def test_day_is_padded(self):\n        self.assertTrue(format_date(date(2024, 11, 5)).endswith("-05"))\n',
    "tests/test_views.py": 'import unittest\n\nfrom shop.views import handle_login, render_login\n\n\nclass ViewsTest(unittest.TestCase):\n'
                           '    def test_login_page_has_button(self):\n        self.assertIn("로그인", render_login())\n\n'
                           '    def test_login_success(self):\n'
                           '        self.assertIn("환영합니다", handle_login({"email": "kim@example.com", "password": "pw1234"}))\n',
}

GIT = ["git", "-c", "user.name=fixture", "-c", "user.email=fixture@example.com"]
if ROOT.exists():
    shutil.rmtree(ROOT)
for rel, content in FILES.items():
    p = ROOT / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
if SKILL_SRC:
    dst = ROOT / ".claude" / "skills" / "prompt-builder"
    dst.mkdir(parents=True)
    for f in ("SKILL.md", "prompt_helper.py", "prompt_lint.py"):
        shutil.copy(SKILL_SRC / f, dst / f)
subprocess.run(["git", "init", "-q"], cwd=ROOT, check=True)
subprocess.run(GIT + ["add", "-A"], cwd=ROOT, check=True)
subprocess.run(GIT + ["commit", "-q", "-m", "fixture"], cwd=ROOT, check=True)
print("만듦:", ROOT)
