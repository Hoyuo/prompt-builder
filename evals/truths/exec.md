# 실행 비교 2 (결과를 보기 전에 정함, 2026-11-25)
파이썬 쇼핑몰 저장소(make_py_fixture.py). raw = 애매한 요청만 그대로 실행. built = 스킬이 묻고 만든 프롬프트로 실행.
| 이름 | 요청 | 속사정 | 채점(hidden_check) | 그 밖에 건드리면 범위 넘음 |
|---|---|---|---|---|
| r1 | 이거 버그났어 | 틀린 비밀번호면 오류로 죽는다. 안내가 보이면 됨 | login | cart.py, dates.py, render_cart_badge |
| r2 | 뭐가 안 보여 | 하나 담으면 장바구니 숫자가 안 보인다 | badge | cart.py, dates.py, auth.py, handle_login |
| r3 | 날짜가 이상하게 나와 | 주문 날짜 월이 한 달 앞 | date | cart.py, auth.py, views.py |
