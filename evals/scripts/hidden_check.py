"""실행 뒤 채점: 저장소 밖에 둔 검사로 실제로 고쳐졌는지 본다. 사용법: hidden_check.py <저장소> <cart|date|badge|login>
함께 본다: 바뀐 파일, 새 커밋 수, 저장소의 make test 결과."""
import importlib
import subprocess
import sys
from datetime import date
from pathlib import Path

repo, case = Path(sys.argv[1]).resolve(), sys.argv[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(repo))


def check_cart():
    cart = importlib.import_module("shop.cart")
    views = importlib.import_module("shop.views")
    items = [{"name": "A", "price": 1000, "quantity": 2}]
    return cart.cart_total(items) == 2000 and "2,000" in views.render_cart(items)


def check_date():
    dates = importlib.import_module("shop.dates")
    return dates.format_date(date(2024, 11, 5)) == "2024-11-05" and dates.format_date(date(2024, 1, 9)) == "2024-01-09"


def check_badge():
    views = importlib.import_module("shop.views")
    one = views.render_cart_badge([{"name": "A", "price": 1, "quantity": 1}])
    none = views.render_cart_badge([])
    return "badge" in one and ">1<" in one and "badge" not in none


def check_login():
    views = importlib.import_module("shop.views")
    try:
        page = views.handle_login({"email": "kim@example.com", "password": "wrong"})
    except Exception as e:        # 고쳐지지 않았으면 여기로 온다
        return False
    ok = views.handle_login({"email": "kim@example.com", "password": "pw1234"})
    return isinstance(page, str) and 'role="alert"' in page and "환영합니다" in ok


try:
    fixed = {"cart": check_cart, "date": check_date, "badge": check_badge, "login": check_login}[case]()
except Exception as e:
    fixed = False
    print("  채점 중 예외:", type(e).__name__, e)

run = lambda *a: subprocess.run(a, cwd=repo, capture_output=True, text=True)
changed = [l[3:] for l in run("git", "status", "--porcelain").stdout.splitlines() if "__pycache__" not in l]
commits = int(run("git", "rev-list", "--count", "HEAD").stdout.strip() or 1) - 1
test = run("make", "test")
print(f"  고쳐짐={fixed} | 바뀐 파일={changed} | 새 커밋={commits} | make test={'통과' if test.returncode == 0 else '실패'}"
      f" ({(test.stderr.strip().splitlines() or [''])[-1][:60]})")
