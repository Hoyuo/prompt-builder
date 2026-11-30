"""경계·표 테스트 — 변이 시험에서 살아남은 곳(임계값 양쪽, 키워드 표의 항목마다, 정규식 갈래마다, CLI 종료 코드)을 고정한다.

A 심각도(✗/△ 가르기), B 임계값 양쪽, C 키워드 표 항목마다 표본, D 파일 인식 표·검증 명령 출처,
E 정규식 갈래, F 칸 이름·표시 변형·glob, G CLI

표본은 손으로 쓴 요청·기준 문장이고, 결과는 메시지 글귀보다 어느 목록(오류/경고)에 들었는지, 돌려준 단서 목록이 무엇인지로 본다.

실행: python3 -m unittest discover -s tests   (이 파일만: python3 -m unittest tests/test_boundaries.py)
"""

import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_prompt_lint import EXAMPLE_REPO, GOOD, SKILL_DIR, make_repo, result  # noqa: E402
from test_english import GOOD_EN  # noqa: E402

import prompt_helper as ph  # noqa: E402
import prompt_lint as pl  # noqa: E402

HELPER = str(SKILL_DIR / "prompt_helper.py")
LINT = str(SKILL_DIR / "prompt_lint.py")
BASE_FIELDS = pl.parse(GOOD)[0]

# 표에 있어야 하는 항목을 손으로 적어 둔 것. 표를 늘리거나 줄이면 이 목록(과 표본)도 함께 고쳐야 한다.
# (표 자체를 돌면 항목이 빠진 것을 알아채지 못한다)
EXPECTED_FILE_EXTS = set("py ts tsx js jsx mjs cjs kt kts java dart swift go rs md mdx json yaml yml toml sql gradle xml html "
                         "css scss vue svelte sh txt cfg ini lock properties plist c h cpp hpp m mm rb php cs env graphql proto "
                         "csv png jpg svg".split())
EXPECTED_BARE = {"Dockerfile", "Makefile", "Jenkinsfile", "Procfile", "Gemfile", "Podfile", "Brewfile", "Vagrantfile",
                 "Rakefile", "LICENSE", "CODEOWNERS"}
EXPECTED_NOT_PATHS = {"e.g", "i.e", "etc", "vs", "node.js", "next.js", "vue.js", "nuxt.js", "react.js"}
EXPECTED_TEST_DIRS = {"test", "tests", "spec", "specs", "__tests__", "e2e", "cypress"}
EXPECTED_LOCATION_OPTS = {"--filter", "-F", "-C", "--dir", "--prefix", "--cwd", "--workspace", "-w"}
EXPECTED_CRITERIA_PLACEHOLDERS = [
    "(사용자가 보게 될 결과)", "(이 기준을 무엇으로 확인하는지)", "(결과 2)", "(확인 방법)", "(테스트 파일 경로)", "(검증 명령)",
    "(어디에서 무엇을 해 보면 되는지)", "(what the user will see)", "(how this criterion is checked)", "(result 2)",
    "(how to check)", "(test file path)", "(verify command)", "(where to do what)"]
EXPECTED_CONSTRAINT_PLACEHOLDERS = ["(그 문서에 적힌 규칙)", "(요청에 있던 문장 그대로)", "(the rule written in that doc)",
                                    "(the exact sentence from the request)"]
EXPECTED_JS_RUNNERS = ["bun", "npm", "pnpm", "yarn"]


def prompt(over=None, base=None):
    """GOOD(또는 base 칸 목록)에서 칸 몇 개만 바꾼 프롬프트. 값이 None이면 그 칸을 뺀다"""
    fields = dict(base or BASE_FIELDS)
    fields.update(over or {})
    out = []
    for name, val in fields.items():
        if val is None:
            continue
        if "\n" in val:
            out.append(f"{name}:\n" + "\n".join("  " + l for l in val.splitlines()))
        else:
            out.append(f"{name}: {val}")
    return "\n".join(out) + "\n"


def has(msgs, key):
    return any(key in m for m in msgs)


def spaced(n):
    """길이가 정확히 n자이고 낱말이 짧은(공백으로 끊긴) 글. 앞뒤에 공백이 없다"""
    s = ("ab " * n)[:n]
    return s[:-1] + "b" if s.endswith(" ") else s


def clean_env(home):
    """개발자의 실제 HOME·git 설정에 기대지 않는 환경"""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update({"HOME": home, "PYTHONDONTWRITEBYTECODE": "1", "GIT_CONFIG_NOSYSTEM": "1",
                "GIT_CONFIG_GLOBAL": os.devnull, "PYTHONIOENCODING": "utf-8"})
    return env


class Repo(unittest.TestCase):
    """저장소 하나를 만들어 두고 쓰는 테스트의 바탕"""
    files = {}

    def setUp(self):
        self.d, self.root = make_repo({**EXAMPLE_REPO, **self.files})

    def tearDown(self):
        self.d.cleanup()

    def lint(self, over=None, base=None):
        return pl.lint(prompt(over, base), self.root)["prompts"][0]

    def errors(self, over=None):
        return self.lint(over)["errors"]

    def warnings(self, over=None):
        return self.lint(over)["warnings"]

    def target(self, text, lang="ko"):
        return pl.check_target(text, self.root, lang)


# ─────────────────────────────────────────────────────────────
# A. 심각도 — 같은 이름이 다른 곳에 있을 때 ✗인지 △인지
# ─────────────────────────────────────────────────────────────

class SeverityOfMovedPaths(Repo):
    files = {"a/one.py": "", "a/dup.py": "", "b/dup.py": "", "c/dup.py": "", "ab/only.py": ""}

    def test_missing_path_with_one_same_name_elsewhere_is_error_with_real_path(self):
        errors, warnings = self.target("zz/one.py")
        self.assertEqual(len(errors), 1)
        self.assertIn("a/one.py", errors[0])
        self.assertEqual(warnings, [])

    def test_missing_path_with_several_same_names_is_warning_listing_all(self):
        errors, warnings = self.target("zz/dup.py")
        self.assertEqual(errors, [])
        self.assertEqual(len(warnings), 1)
        for where in ("a/dup.py", "b/dup.py", "c/dup.py"):
            self.assertIn(where, warnings[0])

    def test_bare_name_matching_several_files_is_warning_not_error(self):
        errors, warnings = self.target("dup.py")
        self.assertEqual(errors, [])
        self.assertEqual(len(warnings), 1)
        self.assertIn("a/dup.py", warnings[0])

    def test_bare_name_matching_exactly_one_file_gives_nothing(self):
        self.assertEqual(self.target("one.py"), ([], []))

    def test_new_file_mark_silences_moved_path_message(self):
        self.assertEqual(self.target("zz/one.py (새 파일)")[0], [])

    def test_lint_puts_one_match_in_errors_and_several_in_warnings(self):
        one = self.lint({"대상": "zz/one.py"})
        many = self.lint({"대상": "zz/dup.py"})
        self.assertTrue(has(one["errors"], "a/one.py"))
        self.assertFalse(has(one["warnings"], "a/one.py"))
        self.assertTrue(has(many["warnings"], "a/dup.py"))
        self.assertFalse(has(many["errors"], "dup.py"))


# ─────────────────────────────────────────────────────────────
# B. 임계값 양쪽
# ─────────────────────────────────────────────────────────────

class LintThresholds(Repo):
    four = "notes/search.py, notes/templates/editor.html, notes/static/editor.css, tests/test_search.py"

    def test_goal_length_boundary(self):
        for n, expect in ((199, False), (200, False), (201, True)):
            with self.subTest(n=n):
                self.assertEqual(has(self.warnings({"목표": "가" * n}), "목표가 깁니다"), expect)

    def test_target_count_boundary(self):
        items = [x.strip() for x in self.four.split(",")]
        for n, expect in ((2, False), (3, False), (4, True)):
            with self.subTest(n=n):
                _, warnings = self.target(", ".join(items[:n]))
                self.assertEqual(has(warnings, f"대상이 {n}개입니다"), expect)

    def test_assumption_count_boundary(self):
        for n, expect in ((2, False), (3, False), (4, True), (5, True)):
            with self.subTest(n=n):
                value = "\n".join(f"- 가정 {i}" for i in range(n))
                self.assertEqual(has(self.warnings({"가정": value}), f"가정이 {n}개입니다"), expect)

    def test_assumption_count_counts_bullets_then_lines_and_none_is_zero(self):
        table = [("없음", 0), ("(없음)", 0), ("", 0), ("- a\n- b", 2), ("a\nb\nc", 3), ("- a\n  설명 줄\n- b", 2)]
        for value, n in table:
            with self.subTest(value=value):
                self.assertEqual(pl._count_assumptions(value), n)

    def test_criterion_requires_text_ratio_boundary(self):
        # '요청 —' 제약: 낱말 앞 2글자가 요청 원문에 있는 비율이 1/3 미만이면 △
        request = "로그인 화면만 고쳐 줘"
        table = [
            ("요청 — 로그인 결제 배송", True),            # 1/3 — 경계, 통과
            ("요청 — 로그인 결제 배송 알림", False),       # 1/4 — 미만
            ("요청 — 결제 배송 알림", False),              # 0
            ("요청 — 로그인 화면 결제", True),             # 2/3
            ("요청 — 로그인", True),
            ("request — login 화면 결제 배송 알림 푸시", False),   # login은 앞 4글자가 요청에 없다
        ]
        for item, ok in table:
            with self.subTest(item=item):
                self.assertEqual(pl._from_request(item, request), ok)

    def test_request_constraint_not_in_request_is_a_warning_not_an_error(self):
        r = self.lint({"제약": "요청 — 결제 배송 알림"})
        self.assertTrue(has(r["warnings"], "요청 원문에서 찾을 수 없습니다"))
        self.assertFalse(has(r["errors"], "제약"))

    def test_split_min_fields_for_repeated_request_label(self):
        head = ["요청 원문: 앱이 꺼져", "상황: 로그인에서 꺼진다", "목표: 고친다", "대상: a.py"]
        for n, blocks in ((3, 1), (4, 2)):
            with self.subTest(n=n):
                text = "\n".join(head[:n] + ["요청 원문: 다음 요청", "목표: 또 고친다"])
                self.assertEqual(len(pl.split_prompts(text)), blocks)

    def test_split_min_fields_for_repeated_goal_label(self):
        head = ["목표: 고친다", "대상: a.py", "검증: pytest", "제약: 없음"]
        for n, blocks in ((3, 1), (4, 2)):
            with self.subTest(n=n):
                text = "\n".join(head[:n] + ["목표: 다른 것을 고친다", "대상: b.py"])
                self.assertEqual(len(pl.split_prompts(text)), blocks)

    def test_answer_block_min_fields(self):
        for n, is_prompt in ((2, False), (3, True), (4, True)):
            with self.subTest(n=n):
                body = "\n".join(["목표: 고친다", "대상: a.py", "검증: pytest", "제약: 없음"][:n])
                text = f"이렇게 이해했습니다\n```\n{body}\n```\n맞으면 쓰세요"
                shown, outside = pl.split_answer(text)
                self.assertEqual(outside is not None, is_prompt)
                self.assertEqual(shown == text, not is_prompt)

    def test_answer_block_counts_distinct_fields_not_lines(self):
        body = "목표: a\n목표: b\n목표: c\n대상: x"
        self.assertIsNone(pl.split_answer(f"```\n{body}\n```")[1])

    def test_prompt_lang_tie_is_korean(self):
        table = [
            ("Goal: a\n목표: b", "ko"),                 # 표준 이름 1 : 1
            ("Goal: a\nSituation: b\n목표: c", "en"),
            ("Goal: a\n목표: b\n대상: c", "ko"),
            ("Context: a\n배경: b", "ko"),               # 영어 변형 1 : 한국어 변형 1
            ("Context: a\nObjective: b\n배경: c", "en"),
            ("", "ko"),
        ]
        for text, lang in table:
            with self.subTest(text=text):
                self.assertEqual(pl.prompt_lang(text), lang)


class QuestionCountBoundary(unittest.TestCase):
    def count_warned(self, text):
        m = [re.search(r"질문이 (\d+)개", w) for w in pl.check_question(text)]
        return [int(x.group(1)) for x in m if x]

    def test_two_questions_pass_three_warn(self):
        table = [("A인가요? B인가요? (예: 네 / 아니요)", []),
                 ("A인가요? B인가요? C인가요? (예: 네 / 아니요)", [3]),
                 ("A인가요? B인가요? C인가요? D인가요? (예: 네 / 아니요)", [4])]
        for text, expect in table:
            with self.subTest(text=text):
                self.assertEqual(self.count_warned(text), expect)

    def test_double_marks_count_once(self):
        table = [("정말?? 맞나요?! (예: 네 / 아니요)", []),        # 2개
                 ("정말?? 맞나요?! 확실한가요? (예: 네 / 아니요)", [3]),
                 ("정말??? 맞나요?!! (예: 네 / 아니요)", []),
                 ("정말？ 맞나요？？ 확실한가요？！ (예: 네 / 아니요)", [3])]
        for text, expect in table:
            with self.subTest(text=text):
                self.assertEqual(self.count_warned(text), expect)


class HelperThresholds(unittest.TestCase):
    def test_numbered_items_boundary(self):
        for n, big in ((4, False), (5, False), (6, True)):
            with self.subTest(n=n):
                text = "고쳐 줘\n" + "\n".join(f"{i}. 항목 {i}" for i in range(1, n + 1))
                r = ph.analyze_request(text)
                self.assertEqual((r["numbered_items"], r["too_big"]), (n, big))

    def test_bulleted_items_are_counted_like_numbered(self):
        text = "고쳐 줘\n" + "\n".join(f"- 항목 {i}" for i in range(6))
        self.assertTrue(ph.analyze_request(text)["too_big"])

    def test_length_boundary(self):
        for n, big in ((3999, False), (4000, False), (4001, True)):
            with self.subTest(n=n):
                r = ph.analyze_request(spaced(n))
                self.assertEqual((r["length"], r["too_big"]), (n, big))

    def test_length_ignores_surrounding_whitespace(self):
        r = ph.analyze_request("  " + spaced(4000) + "\n\n")
        self.assertEqual((r["length"], r["too_big"]), (4000, False))

    def test_too_big_reason_names_list_or_length(self):
        base = {"root": "/x", "root_is_git": True, "lang": "ko", "present_fields": [], "missing_fields": [],
                "pointers": [], "open_ended": [], "new_feature": [], "vague": [], "danger": [],
                "paths": [], "verify_commands": [], "too_big": True}
        table = [(6, 100, "목록 6개"), (5, 4001, "4001자"), (6, 4001, "목록 6개")]
        for items, length, why in table:
            with self.subTest(items=items, length=length):
                text = ph.to_text({**base, "numbered_items": items, "length": length})
                self.assertIn(f"작업이 큼({why})", text)

    def test_word_len_boundary_drops_only_longer_words(self):
        self.assertEqual(ph.drop_long_words("a" * 200), "a" * 200)
        self.assertEqual(ph.drop_long_words("x " + "a" * 201 + " y"), "x   y")

    def test_particle_len_boundary_for_existing_file(self):
        d, root = make_repo({"src/foo.py": ""})
        self.addCleanup(d.cleanup)
        for n, found in ((1, True), (4, True), (5, False)):
            with self.subTest(n=n):
                text = "src/foo.py" + "가나다라마바사"[:n]
                self.assertEqual(ph.hangul_candidates(text, root), ["src/foo.py"] if found else [])

    def test_particle_len_boundary_for_missing_file(self):
        d, root = make_repo({})
        self.addCleanup(d.cleanup)
        self.assertEqual(ph.hangul_candidates("zzz.py가나다라", root, include_missing=True), ["zzz.py"])
        self.assertEqual(ph.hangul_candidates("zzz.py가나다라마", root, include_missing=True), [])

    def test_path_matches_are_capped_at_five(self):
        for n, shown in ((4, 4), (5, 5), (6, 5), (9, 5)):
            with self.subTest(n=n):
                d, root = make_repo({f"d{i}/dup.py": "" for i in range(n)})
                try:
                    r = ph.check_paths("dup.py 고쳐 줘", root)
                finally:
                    d.cleanup()
                self.assertEqual([len(x["found"]) for x in r], [shown])

    def test_path_len_boundary(self):
        d, root = make_repo({})
        self.addCleanup(d.cleanup)
        path200 = "dir/" * 49 + "a" * 4
        self.assertEqual(len(path200), 200)
        self.assertEqual([m["mention"] for m in ph.check_paths(path200 + " 고쳐 줘", root)], [path200])
        self.assertEqual(ph.check_paths(path200 + "x 고쳐 줘", root), [])      # 201자 낱말은 경로로 보지 않는다

    def test_long_existing_file_name_is_found_at_limit_only(self):
        name200 = "n" * 196 + ".txt"
        d, root = make_repo({name200: ""})
        self.addCleanup(d.cleanup)
        self.assertEqual([m["mention"] for m in ph.check_paths(f"{name200} 고쳐 줘", root)], [name200])
        self.assertEqual(ph.existing_candidates(name200, root), [name200])
        self.assertEqual(ph.existing_candidates("n" + name200, root), [])

    def test_single_name_and_whole_item_length_limits(self):
        self.assertEqual(pl._single_name("a" * 200), "a" * 200)
        self.assertIsNone(pl._single_name("a" * 201))
        for extra, found in ((0, True), (1, False)):
            with self.subTest(extra=extra):
                n = " ".join(["x"] * 99) + "xxx" + "x" * extra       # 공백이 든 200자·201자 이름
                d, root = make_repo({n: ""})
                try:
                    self.assertEqual(pl._whole_item(n, root)[0], n if found else None)
                finally:
                    d.cleanup()

    def test_request_lang_tie_is_korean(self):
        table = [("fix 로그인", "ko"),                   # 영어 1 : 한글 1
                 ("fix login 버튼", "en"),
                 ("fix 로그인 버튼", "ko"),
                 ("", "ko")]
        for text, lang in table:
            with self.subTest(text=text):
                self.assertEqual(ph.request_lang(text), lang)


# ─────────────────────────────────────────────────────────────
# C. 키워드 표 — 항목마다 손으로 쓴 표본 하나 이상
#    표본은 (문장, 기대하는 단서). 표 순서와 같은 순서로 쓰고, 표가 늘면 표본도 늘려야 한다
# ─────────────────────────────────────────────────────────────

def cue_of(pattern, sentence):
    m = re.search(pattern, sentence, ph.FLAGS)
    return m.group(0).strip() if m else None


DANGER_SAMPLES = [
    ("변경한 것을 push 해줘", "push"),
    ("원격에 푸시해줘", "푸시"),
    ("테스트 때문에 force 옵션을 켜줘", "force"),
    ("앱을 강제로 종료시켜줘", "강제"),
    ("로컬 변경을 git reset --hard 로 되돌려줘", "reset --hard"),
    ("캐시 폴더를 rm -rf 로 지워줘", "rm -rf"),
    ("테스트 테이블을 drop 해줘", "drop"),
    ("로그 테이블을 truncate 해줘", "truncate"),
    ("오래된 로그를 삭제해줘", "삭제"),
    ("delete the old logs", "delete"),
    ("이 버전을 배포해줘", "배포"),
    ("deploy to staging", "deploy"),
    ("prod DB에서 개수를 세어줘", "prod"),
    ("프로덕션에 반영해줘", "프로덕션"),
    ("운영 서버에 올려줘", "운영 서버"),
    ("이 브랜치를 머지해줘", "머지"),
    ("merge the branch", "merge"),
    ("지금까지 한 것을 커밋해줘", "커밋"),
    ("commit the change", "commit"),
    ("PR 만들어줘", "PR"),
    ("풀 리퀘스트 만들어줘", "풀 리퀘스트"),
    ("릴리스 노트를 정리해줘", "릴리스"),
    ("릴리즈 준비를 해줘", "릴리즈"),
    ("release the new version", "release"),
    ("publish the package", "publish"),
    ("DB 마이그레이션을 돌려줘", "마이그레이션"),
    ("migrate the users table", "migrat"),
    ("ship it today", "ship it"),
]
DANGER_ALTERNATIVES = [("ship to production", "ship to"), ("we should go live", "go live"),
                       ("wipe the disk", "wipe"), ("erase the history", "erase")]
POINTER_SAMPLES = [
    ("이거 고쳐줘", "이거"), ("이것 좀 봐줘", "이것"), ("그거 고쳐줘", "그거"), ("그것 좀 바꿔줘", "그것"),
    ("저거 고쳐줘", "저거"), ("저것 좀 봐줘", "저것"), ("여기 고쳐줘", "여기"), ("거기 고쳐줘", "거기"),
    ("저기 고쳐줘", "저기"), ("뭐가 안 보여", "뭐가"), ("뭔가 이상해", "뭔가"), ("아까 그 화면 고쳐줘", "아까"),
    ("저번에 만든 화면 고쳐줘", "저번에"), ("지난번 화면 고쳐줘", "지난번"),
]
POINTER_EN_SAMPLES = [
    ("this is broken", "this"),
    ("That doesn't work", "That"),
    ("please fix that", "fix that"),
    ("please fix it", "fix it"),
    ("It crashes when I log in", "It"),
    ("something is off on the settings page", "something"),
]
OPEN_ENDED_SAMPLES = [
    ("화면을 예쁘게 해줘", "예쁘게"), ("버튼을 이쁘게 해줘", "이쁘게"), ("목록을 깔끔하게 해줘", "깔끔하게"),
    ("카드를 보기 좋게 해줘", "보기 좋게"), ("카드를 좋게 해줘", "좋게"), ("입력을 편하게 해줘", "편하게"),
    ("로딩을 빠르게 해줘", "빠르게"), ("검색이 느려", "느려"), ("느린 화면을 봐줘", "느린"),
    ("검색 속도가 느림", "느림"), ("검색이 너무 느리다", "느리"), ("검색을 개선해줘", "개선"),
    ("검색을 최적화해줘", "최적화"), ("폴더를 정리해줘", "정리"), ("문구를 다듬어줘", "다듬"),
    ("화면을 손봐줘", "손봐"), ("코드를 리팩터 해줘", "리팩터"), ("코드를 리팩토링 해줘", "리팩토링"),
    ("알아서 해줘", "알아서"), ("적당히 해줘", "적당히"), ("잘 좀 해줘", "잘 좀"), ("화면이 답답해", "답답"),
]
OPEN_ENDED_EN_WORDS = ["nicer", "prettier", "pretty", "cleaner", "clean up", "tidy up", "polish", "better", "easier",
                       "faster", "quicker", "smoother", "slow", "slower", "laggy", "sluggish", "improve", "optimize",
                       "refactor", "modernize", "look good", "user-friendly", "whatever", "as you see fit", "up to you"]
NEW_FEATURE_SAMPLES = [
    ("다크 모드 추가해줘", "추가해"), ("알림 구현해줘", "구현해"), ("결제 연동해줘", "연동해"),
    ("서버 연결해줘", "연결해"), ("로그인 도입해줘", "도입해"), ("계정 생성해줘", "생성해"),
    ("검색 추가 부탁", "추가 부탁"), ("공유 기능 구현하고 싶어", "구현하고 싶"),
    ("검색 기능 추가 필요", "추가 필요"), ("로그인 기능 추가", "추가"),
    ("설정 화면 만들어", "만들어"), ("버튼 붙여.", "붙여"), ("구분선 넣어", "넣어"), ("배지를 달아!", "달아"),
    ("공유 버튼 만들어 줘", "만들어 줘"), ("검색창 넣어줘", "넣어줘"), ("배지 달아 주세요", "달아 주세요"),
    ("화면을 짜줘", "짜줘"), ("버튼 붙여 줘", "붙여 줘"),
]
NEW_FEATURE_EN_SAMPLES = [
    ("Add a dark mode toggle", "Add"), ("Please build a settings page", "Please build"),
    ("can you create a login form", "can you create"), ("could you implement search", "could you implement"),
    ("we need to integrate payments", "we need to integrate"), ("let's introduce a cache", "let's introduce"),
    ("please support Korean", "please support"), ("I want you to set up CI", "I want you to set up"),
    ("pls hook up the API", "pls hook up"), ("need to wire up the form", "need to wire up"),
    ("Please make a new page", "Please make a"), ("I want a new export button", "I want a new"),
    ("we need some tests here", "we need some"),
]
VAGUE_SAMPLES = [
    ("알아서 해줘", "알아서"), ("적당히 해줘", "적당히"), ("대충 해줘", "대충"), ("잘 좀 해줘", "잘 좀"),
    ("좋게 해줘", "좋게"), ("깔끔하게 해줘", "깔끔하게"), ("버튼 색 같은 것 등등", "등등"),
    ("이것저것 고쳐줘", "이것저것"), ("전부 다 바꿔줘", "전부 다"), ("다 해줘", "다 해줘"),
    ("웬만하면 건드리지 마", "웬만하면"), ("느낌 있게 해줘", "느낌"), ("그거 해줘", "그거"),
    ("저번에처럼 해줘", "저번에"), ("지난번 그대로 해줘", "지난번"),
]
VAGUE_EN_WORDS = ["whatever", "somehow", "nicely", "as you see fit", "you decide", "up to you", "and so on", "etc",
                  "kind of", "sort of", "the usual", "like last time", "like before", "everything"]


class KeywordTables(unittest.TestCase):
    def check_table(self, table, samples, key):
        self.assertEqual(len(samples), len(table), f"{key}: 표 항목 수와 표본 수가 다르다 — 표본을 맞추세요")
        for pattern, (sentence, cue) in zip(table, samples):
            with self.subTest(sentence=sentence):
                self.assertEqual(cue_of(pattern, sentence), cue, "표본이 그 항목에 걸리지 않는다")
                self.assertIn(cue, ph.analyze_request(sentence)[key])

    def test_danger_patterns_each_entry_has_a_sample(self):
        self.assertEqual(len(DANGER_SAMPLES), len(ph.DANGER_PATTERNS))
        for pattern, (sentence, cue) in zip(ph.DANGER_PATTERNS, DANGER_SAMPLES):
            with self.subTest(sentence=sentence):
                self.assertEqual(cue_of(pattern, sentence), cue)
                self.assertIn(cue, ph.danger_words(sentence))
                self.assertIn(cue, ph.analyze_request(sentence)["danger"])

    def test_danger_last_entry_alternatives(self):
        for sentence, cue in DANGER_ALTERNATIVES:
            with self.subTest(sentence=sentence):
                self.assertIn(cue, ph.danger_words(sentence))

    def test_danger_words_skip_screen_element_names(self):
        for text in ("drag and drop 으로 옮겨줘", "drop-down 목록을 고쳐줘", "drop shadow 를 줄여줘", "drag & drop"):
            with self.subTest(text=text):
                self.assertEqual(ph.danger_words(text), [])

    def test_pointer_patterns_each_entry_has_a_sample(self):
        self.check_table(ph.POINTER_PATTERNS, POINTER_SAMPLES, "pointers")

    def test_pointer_inside_a_word_is_not_a_pointer(self):
        for text in ("빈 칸이거나 비어 있으면 고쳐줘", "우리집 여기저기가 아니라 이것저것은 아니다"):
            with self.subTest(text=text):
                self.assertNotIn("이거", ph.analyze_request(text)["pointers"])

    def test_pointer_en_patterns_each_entry_has_a_sample(self):
        self.check_table(ph.POINTER_PATTERNS_EN, POINTER_EN_SAMPLES, "pointers")

    def test_pointer_en_is_ignored_in_korean_request(self):
        self.assertEqual(ph.analyze_request("장바구니에서 Something went wrong 이 뜨면 고쳐줘")["pointers"], [])

    def test_open_ended_patterns_each_entry_has_a_sample(self):
        self.check_table(ph.OPEN_ENDED_PATTERNS, OPEN_ENDED_SAMPLES, "open_ended")

    def test_open_ended_en_each_alternative(self):
        for word in OPEN_ENDED_EN_WORDS:
            with self.subTest(word=word):
                self.assertIn(word, ph.analyze_request(f"Please {word} the settings page")["open_ended"])

    def test_new_feature_patterns_each_entry_has_a_sample(self):
        for sentence, cue in NEW_FEATURE_SAMPLES:
            with self.subTest(sentence=sentence):
                self.assertIn(cue, ph.analyze_request(sentence)["new_feature"])
        hit = {i for i, p in enumerate(ph.NEW_FEATURE_PATTERNS)
               for s, _ in NEW_FEATURE_SAMPLES if re.search(p, s, ph.FLAGS)}
        self.assertEqual(hit, set(range(len(ph.NEW_FEATURE_PATTERNS))), "표본이 닿지 않는 항목이 있다")

    def test_new_feature_not_a_request_when_past_or_permission(self):
        for text in ("연결해도 안 돼요", "구현해 놓은 것이 이상해", "추가해서 보내면 에러가 나요", "추가해 봤는데 안 돼"):
            with self.subTest(text=text):
                self.assertEqual(ph.analyze_request(text)["new_feature"], [])

    def test_new_feature_en_each_entry_has_a_sample(self):
        for sentence, cue in NEW_FEATURE_EN_SAMPLES:
            with self.subTest(sentence=sentence):
                self.assertIn(cue, ph.analyze_request(sentence)["new_feature"])
        hit = {i for i, p in enumerate(ph.NEW_FEATURE_PATTERNS_EN)
               for s, _ in NEW_FEATURE_EN_SAMPLES if re.search(p, s, ph.FLAGS)}
        self.assertEqual(hit, set(range(len(ph.NEW_FEATURE_PATTERNS_EN))))

    def test_new_feature_en_not_when_the_sentence_reports_a_failure(self):
        for text in ("Build fails on CI", "Add button doesn't work", "I added a field but it crashed"):
            with self.subTest(text=text):
                self.assertEqual(ph.analyze_request(text)["new_feature"], [])

    def test_vague_patterns_each_entry_has_a_sample(self):
        self.check_table(ph.VAGUE_PATTERNS, VAGUE_SAMPLES, "vague")

    def test_vague_en_each_alternative(self):
        for word in VAGUE_EN_WORDS:
            with self.subTest(word=word):
                self.assertIn(word, ph.analyze_request(f"Please fix the page, {word}")["vague"])

    def test_english_tables_are_not_used_for_korean_requests(self):
        r = ph.analyze_request("장바구니에서 Add to cart 누르면 Something went wrong 이 뜨고 etc 도 보여 줘")
        self.assertEqual((r["lang"], r["vague"], r["new_feature"]), ("ko", [], []))

    def test_cues_inside_quotes_are_ignored(self):
        r = ph.analyze_request('"이거 알아서 해줘" 라는 문구를 고쳐줘')
        self.assertEqual((r["pointers"], r["vague"]), ([], []))


# ─ 완료 기준의 확인할 수 없는 표현 (강하면 ✗, 약하면 △)

UNOBSERVABLE_STRONG_SAMPLES = [
    ("로그인이 잘 동작한다", "잘 동작"),
    ("정상적으로 열린다", "정상적으로"),
    ("문제없이 열린다", "문제없이"),
    ("이상 없이 표시된다", "이상 없이"),
    ("올바르게 동작한다", "올바르게 동작"),
    ("The login works correctly", "works correctly"),
    ("Login completes without any problems", "without any problems"),
]
UNOBSERVABLE_WEAK_SAMPLES = [
    ("제대로 열린다", "제대로"), ("화면이 깔끔하다", "깔끔"), ("완벽하게 열린다", "완벽"), ("적절한 문구가 보인다", "적절"),
    ("원활하게 열린다", "원활"), ("안정적으로 열린다", "안정적"), ("효율적으로 열린다", "효율적"),
    ("속도가 향상된다", "향상"), ("검색 속도가 개선된다", "개선된다"), ("화면이 좋아진다", "좋아진다"),
    ("버그가 수정된다", "버그가 수정된다"),
]
UNOBSERVABLE_WEAK_EN = ["properly", "correctly", "cleanly", "perfect", "appropriately", "smoothly", "stable", "efficiently",
                        "improved", "better", "normally", "without any errors", "bug is fixed", "issue is resolved"]
CHECK = " — 확인: 기존 테스트 tests/test_search.py"


class UnobservableTables(unittest.TestCase):
    def criteria(self, body):
        return pl.check_criteria("  - " + body + CHECK)[:2]

    def test_strong_entries_are_errors_not_warnings(self):
        self.assertEqual(len(UNOBSERVABLE_STRONG_SAMPLES), len(pl.UNOBSERVABLE_STRONG))
        for pattern, (body, cue) in zip(pl.UNOBSERVABLE_STRONG, UNOBSERVABLE_STRONG_SAMPLES):
            with self.subTest(body=body):
                self.assertEqual(cue_of(pattern, body), cue)
                errors, warnings = self.criteria(body)
                self.assertEqual(len(errors), 1)
                self.assertIn(f"({cue})", errors[0])
                self.assertEqual(warnings, [])

    def test_weak_entries_are_warnings_not_errors(self):
        self.assertEqual(len(UNOBSERVABLE_WEAK_SAMPLES) + 1, len(pl.UNOBSERVABLE_WEAK))
        for pattern, (body, cue) in zip(pl.UNOBSERVABLE_WEAK, UNOBSERVABLE_WEAK_SAMPLES):
            with self.subTest(body=body):
                self.assertEqual(cue_of(pattern, body), cue)
                errors, warnings = self.criteria(body)
                self.assertEqual(errors, [])
                self.assertEqual(len(warnings), 1)
                self.assertIn(f"'{cue}'", warnings[0])

    def test_weak_english_alternatives_are_warnings(self):
        for word in UNOBSERVABLE_WEAK_EN:
            with self.subTest(word=word):
                errors, warnings = self.criteria(f"The page opens {word}")
                self.assertEqual(errors, [])
                self.assertTrue(has(warnings, f"'{word}'"), warnings)

    def test_strong_wins_over_weak_in_the_same_line(self):
        errors, warnings = self.criteria("정상적으로 열리고 완벽하다")
        self.assertEqual((len(errors), warnings), (1, []))

    def test_strong_term_in_a_pass_line_is_only_a_warning(self):
        errors, warnings, _ = pl.check_criteria("  - 테스트가 문제없이 통과한다")
        self.assertEqual(errors, [])
        self.assertTrue(has(warnings, "문제없이"))

    def test_unobservable_words_inside_quotes_are_not_judged(self):
        self.assertEqual(self.criteria("'정상적으로 처리되었습니다' 문구가 보인다"), ([], []))

    def test_quantity_above_is_not_the_unobservable_word(self):
        self.assertEqual(self.criteria("두 개 이상 보인다"), ([], []))


# ─ 개발 용어·서비스 이름 (상황 칸, 질문, 답)

TECH_SAMPLES = [
    "API", "호출", "함수", "컴포넌트", "렌더링", "엔드포인트", "쿼리", "파라미터", "병렬", "순차", "리팩터링",
    "리팩토링", "변수", "예외", "타입", "콜백", "비동기",
    "function", "component", "rendering", "endpoint", "query", "params", "callback", "async", "variable",
    "exception", "refactoring", "props", "hook", "router", "routing", "handler", "state variable",
]
QUESTION_EXTRA_SAMPLES = ["프런트엔드", "프론트엔드", "백엔드", "호스팅", "의존성", "스키마", "플랫폼",
                          "frontend", "backend", "hosting", "dependency", "schema", "platform", "database", "DB"]
SERVICE_SAMPLES = ["Vercel", "Netlify", "AWS", "S3", "CloudFront", "GCP", "Azure", "Firebase", "Heroku", "Cloudflare",
                   "Supabase", "GitHub Pages", "Docker", "Kubernetes", "k8s", "nginx", "PostgreSQL", "Postgres",
                   "MySQL", "Redis", "MongoDB", "HTML", "CSS", "JS", "JSON", "SSR", "SPA", "CDN", "CI/CD",
                   "정적 파일", "서버리스", "빌드"]


class JargonTables(Repo):
    def situation_terms(self, sentence):
        w = [x for x in self.warnings({"상황": sentence}) if x.startswith("상황에 개발 용어(")]
        return w[0] if w else ""

    def question_terms(self, sentence):
        w = [x for x in pl.check_question(f"{sentence} 로 할까요? (예: 네 / 아니요)") if x.startswith("질문에 개발 용어(")]
        return w[0] if w else ""

    def test_tech_terms_each_entry_has_a_sample(self):
        self.assertEqual(len(TECH_SAMPLES), len(pl.TECH_TERMS))
        for pattern, word in zip(pl.TECH_TERMS, TECH_SAMPLES):
            with self.subTest(word=word):
                self.assertEqual(ph._matches([pattern], f"그 {word} 가 안 보인다"), [word])
                self.assertRegex(self.situation_terms(f"그 {word} 가 안 보인다"), r"[(, ]" + re.escape(word) + r"[,)]")

    def test_tech_term_in_the_users_own_request_is_not_flagged(self):
        r = self.lint({"요청 원문": "함수가 안 보여", "상황": "그 함수가 안 보인다"})
        self.assertFalse(has(r["warnings"], "상황에 개발 용어"))

    def test_service_terms_each_entry_has_a_sample(self):
        self.assertEqual(len(SERVICE_SAMPLES), len(pl.SERVICE_TERMS))
        for pattern, word in zip(pl.SERVICE_TERMS, SERVICE_SAMPLES):
            with self.subTest(word=word):
                self.assertEqual(ph._matches([pattern], f"그 {word} 가 좋다"), [word])
                self.assertIn(f"({word})", self.question_terms(f"그 {word}"))
                self.assertIn(f"({word})", self.situation_terms(f"그 {word} 가 좋다"))

    def test_question_extra_terms_each_entry_has_a_sample(self):
        extra = pl.QUESTION_TERMS[len(pl.TECH_TERMS):-len(pl.SERVICE_TERMS)]
        self.assertEqual(len(QUESTION_EXTRA_SAMPLES), len(extra))
        for pattern, word in zip(extra, QUESTION_EXTRA_SAMPLES):
            with self.subTest(word=word):
                self.assertEqual(ph._matches([pattern], f"그 {word} 가"), [word])
                self.assertIn(f"({word})", self.question_terms(f"그 {word}"))

    def test_tech_terms_also_flag_questions(self):
        for word in TECH_SAMPLES:
            with self.subTest(word=word):
                self.assertRegex(self.question_terms(f"그 {word}"), r"[(, ]" + re.escape(word) + r"[,)]")

    def test_question_extra_terms_are_not_flagged_in_the_situation_field(self):
        self.assertEqual(self.situation_terms("그 프론트엔드 가 안 보인다"), "")

    def test_build_word_is_a_service_term_unless_followed_by_if_clause(self):
        self.assertIn("(빌드)", self.question_terms("빌드"))
        self.assertEqual(self.question_terms("빌드하면"), "")

    def test_answer_outside_the_prompt_flags_jargon_too(self):
        outside = "이렇게 이해했습니다\n그 Vercel 설정을 고칩니다\n" + pl.CLOSING["ko"]
        self.assertTrue(has(pl.check_answer(outside, "ko"), "(Vercel)"))
        self.assertFalse(has(pl.check_answer(outside, "ko", "Vercel에 올려줘"), "개발 용어"))


# ─────────────────────────────────────────────────────────────
# D. 파일 인식 표, 하위 프로젝트 표지, 검증 명령 출처
# ─────────────────────────────────────────────────────────────

class FileRecognitionTables(Repo):
    def test_file_ext_table_is_the_one_these_tests_expect(self):
        self.assertEqual(ph.FILE_EXTS, EXPECTED_FILE_EXTS)
        self.assertEqual(pl.FILE_EXTS, EXPECTED_FILE_EXTS)

    def test_every_file_ext_makes_a_missing_file_a_path_mention(self):
        for ext in sorted(EXPECTED_FILE_EXTS):
            with self.subTest(ext=ext):
                mentions = ph.check_paths(f"`nofile.{ext}` 고쳐 줘", self.root)
                self.assertEqual([(m["mention"], m["exists"]) for m in mentions], [(f"nofile.{ext}", False)])

    def test_a_bare_file_name_in_the_request_finds_the_file_in_a_sub_folder(self):
        for ext in sorted(EXPECTED_FILE_EXTS):          # gradle·properties처럼 긴 확장자도 같다
            with self.subTest(ext=ext):
                d, root = make_repo({f"sub/dir/real.{ext}": ""})
                try:
                    got = ph.check_paths(f"fix real.{ext}", root)
                finally:
                    d.cleanup()
                self.assertEqual([(m["mention"], m["exists"], m["found"]) for m in got],
                                 [(f"real.{ext}", True, [f"sub/dir/real.{ext}"])])

    def test_every_file_ext_after_a_korean_particle_is_a_path_mention(self):
        # 확장자 길이는 FILE_EXTS에서 가장 긴 것을 따른다 (gradle·graphql·properties·svelte도 조사가 붙은 채로 알아본다)
        for ext in sorted(EXPECTED_FILE_EXTS):
            with self.subTest(ext=ext):
                got = ph.hangul_candidates(f"nofile.{ext}를 고쳐 줘", self.root, include_missing=True)
                self.assertEqual(got, [f"nofile.{ext}"])

    def test_every_file_ext_makes_a_missing_target_an_error(self):
        # 백틱으로 쓴 이름. 백틱 없이 쓴 긴 확장자(gradle 등)는 test_hardening의 E18LongExtensions가 본다
        for ext in sorted(EXPECTED_FILE_EXTS):
            with self.subTest(ext=ext):
                errors, warnings = self.target(f"`nofile.{ext}`")
                self.assertEqual(len(errors), 1)
                self.assertIn(f"nofile.{ext}", errors[0])
                self.assertEqual(warnings, [])

    def test_unknown_extension_is_a_code_identifier_not_a_path(self):
        for name in ("response.data", "user.name", "a.zzz", "obj.method"):
            with self.subTest(name=name):
                self.assertEqual(ph.check_paths(f"`{name}` 를 고쳐 줘", self.root), [])
                self.assertEqual(ph.hangul_candidates(f"{name}를 고쳐 줘", self.root, include_missing=True), [])

    def test_file_ext_set_is_lowercase_and_extension_check_ignores_case(self):
        self.assertTrue(all(e == e.lower() for e in EXPECTED_FILE_EXTS))
        self.assertEqual([m["mention"] for m in ph.check_paths("`nofile.PY` 고쳐 줘", self.root)], ["nofile.PY"])

    def test_bare_filename_and_not_path_tables_are_the_ones_these_tests_expect(self):
        self.assertEqual(ph.BARE_FILENAMES, EXPECTED_BARE)
        self.assertEqual(ph.NOT_PATHS, EXPECTED_NOT_PATHS)

    def test_every_bare_filename_is_a_path_mention_even_if_missing(self):
        for name in sorted(EXPECTED_BARE - {"gradlew"}):
            with self.subTest(name=name):
                for written in (name, name.lower()):
                    got = ph.check_paths(f"{written} 좀 고쳐 줘", self.root)
                    self.assertEqual([(m["mention"], m["exists"]) for m in got], [(written, False)])
                errors, _ = self.target(name)
                self.assertEqual(len(errors), 1)
                self.assertIn(name, errors[0])

    def test_gradlew_is_deliberately_not_a_bare_name(self):
        self.assertEqual(ph.bare_file_candidates("gradlew 를 고쳐 줘", self.root), [])

    def test_bare_filename_part_of_a_longer_name_is_not_extracted_separately(self):
        for text in ("Dockerfile.dev 를 고쳐줘", "docker/Dockerfile 을 고쳐줘", "MyDockerfile 을 고쳐줘"):
            with self.subTest(text=text):
                self.assertEqual(ph.bare_file_candidates(text, self.root), [])

    def test_existing_bare_filename_is_found(self):
        d, root = make_repo({"Procfile": "web: run"})
        self.addCleanup(d.cleanup)
        self.assertEqual([(m["mention"], m["exists"]) for m in ph.check_paths("Procfile 고쳐 줘", root)], [("Procfile", True)])

    def test_not_paths_entries_are_never_mentions_even_when_such_a_file_exists(self):
        files = {name: "" for name in EXPECTED_NOT_PATHS}
        d, root = make_repo(files)
        self.addCleanup(d.cleanup)
        for name in sorted(EXPECTED_NOT_PATHS):
            with self.subTest(name=name):
                self.assertEqual(ph.check_paths(f"{name} 을 쓰는 곳을 고쳐 줘", root), [])
                self.assertEqual(ph.check_paths(f"`{name}` 를 고쳐 줘", root), [])
                self.assertEqual(ph.existing_candidates(f"{name} 를", root), [])

    def test_not_paths_are_matched_case_insensitively(self):
        self.assertEqual(ph.check_paths("`Node.JS` 를 쓰는 곳", self.root), [])


MARKER_BODY = {"package.json": "{}", "pubspec.yaml": "name: x", "build.gradle": "", "build.gradle.kts": "",
               "pyproject.toml": "", "Cargo.toml": "", "go.mod": "module x", "pom.xml": "<project/>", "Makefile": "test:\n"}


class ProjectMarkers(unittest.TestCase):
    def test_every_marker_makes_the_nearest_folder_a_sub_project(self):
        self.assertEqual(set(MARKER_BODY), set(ph.PROJECT_MARKERS))
        for marker in sorted(MARKER_BODY):
            with self.subTest(marker=marker):
                d, root = make_repo({f"apps/web/{marker}": MARKER_BODY[marker], "apps/web/src/a.txt": ""})
                try:
                    self.assertEqual(ph.project_dirs(root, ["apps/web/src/a.txt"]), [root, root / "apps" / "web"])
                finally:
                    d.cleanup()

    def test_folder_target_without_marker_stays_at_root(self):
        d, root = make_repo({"apps/web/src/a.txt": ""})
        self.addCleanup(d.cleanup)
        self.assertEqual(ph.project_dirs(root, ["apps/web/src/a.txt"]), [root])

    def test_target_that_is_a_project_folder_itself_counts(self):
        d, root = make_repo({"apps/web/package.json": "{}"})
        self.addCleanup(d.cleanup)
        self.assertEqual(ph.project_dirs(root, ["apps/web"]), [root, root / "apps" / "web"])

    def test_two_targets_in_one_project_give_one_dir(self):
        d, root = make_repo({"apps/web/go.mod": "", "apps/web/a.go": "", "apps/web/b/c.go": ""})
        self.addCleanup(d.cleanup)
        self.assertEqual(len(ph.project_dirs(root, ["apps/web/a.go", "apps/web/b/c.go"])), 2)


def commands(files):
    d, root = make_repo(files)
    try:
        return [(c["dir"], c["cmd"]) for c in ph.detect_verify_commands(root)]
    finally:
        d.cleanup()


def cmds(files):
    return [c for _, c in commands(files)]


def pkg(**scripts):
    return json.dumps({"scripts": scripts})


class VerifyCommandSources(unittest.TestCase):
    def test_package_json_scripts_use_the_runner_of_the_lock_file(self):
        scripts = pkg(typecheck="tsc", lint="eslint .", test="vitest", build="vite build", dev="vite")
        table = [
            ({}, "npm run"), ({"package-lock.json": ""}, "npm run"), ({"pnpm-lock.yaml": ""}, "pnpm"),
            ({"yarn.lock": ""}, "yarn"), ({"bun.lockb": ""}, "bun run"), ({"bun.lock": ""}, "bun run"),
            ({"pnpm-lock.yaml": "", "yarn.lock": ""}, "pnpm"),                 # 먼저 보는 쪽
        ]
        for lock, runner in table:
            with self.subTest(lock=sorted(lock)):
                self.assertEqual(cmds({"package.json": scripts, **lock}),
                                 [f"{runner} {k}" for k in ("typecheck", "lint", "test", "build")])

    def test_package_json_type_check_key_and_missing_keys(self):
        self.assertEqual(cmds({"package.json": pkg(**{"type-check": "tsc", "dev": "x"})}), ["npm run type-check"])
        self.assertEqual(cmds({"package.json": pkg(dev="vite")}), [])
        self.assertEqual(cmds({"package.json": "{}"}), [])

    def test_npm_default_test_script_is_not_a_command(self):
        default = 'echo "Error: no test specified" && exit 1'
        self.assertEqual(cmds({"package.json": pkg(test=default, lint="eslint .")}), ["npm run lint"])

    def test_bad_package_json_gives_nothing_and_does_not_crash(self):
        for body in ("{not json", "[]", '{"scripts": []}', '{"scripts": {"test": 5}}', ""):
            with self.subTest(body=body):
                self.assertEqual(cmds({"package.json": body}), [])

    def test_gradlew_gives_test_and_build(self):
        self.assertEqual(cmds({"gradlew": "#!/bin/sh"}), ["./gradlew test", "./gradlew build"])

    def test_pom_xml_gives_mvn_test(self):
        self.assertEqual(cmds({"pom.xml": "<project/>"}), ["mvn test"])

    def test_pubspec_flutter_or_dart_with_or_without_test_folder(self):
        flutter, dart = "dependencies:\n  flutter:\n    sdk: flutter\n", "name: tool\n"
        table = [
            ({"pubspec.yaml": flutter}, ["flutter analyze"]),
            ({"pubspec.yaml": flutter, "test/a_test.dart": ""}, ["flutter analyze", "flutter test"]),
            ({"pubspec.yaml": dart}, ["dart analyze"]),
            ({"pubspec.yaml": dart, "test/a_test.dart": ""}, ["dart analyze", "dart test"]),
        ]
        for files, expect in table:
            with self.subTest(files=sorted(files)):
                self.assertEqual(cmds(files), expect)

    def test_python_config_files_with_tests_give_pytest(self):
        for config in ("pyproject.toml", "setup.cfg"):
            with self.subTest(config=config):
                self.assertEqual(cmds({config: "", "tests/test_a.py": ""}), ["pytest"])
                self.assertEqual(cmds({config: "", "tests/sub/a_test.py": ""}), ["pytest"])
                self.assertEqual(cmds({config: "", "test_root.py": ""}), ["pytest"])
                self.assertEqual(cmds({config: "", "tests/__init__.py": ""}), [])
                self.assertEqual(cmds({config: ""}), [])

    def test_pytest_ini_alone_is_enough(self):
        self.assertEqual(cmds({"pytest.ini": ""}), ["pytest"])

    def test_uv_lock_prefixes_pytest(self):
        self.assertEqual(cmds({"pyproject.toml": "", "uv.lock": "", "tests/test_a.py": ""}), ["uv run pytest"])
        self.assertEqual(cmds({"pytest.ini": "", "uv.lock": ""}), ["uv run pytest"])

    def test_python_without_config_picks_the_runner_the_tests_import(self):
        table = [
            ({"tests/test_a.py": "import pytest\n"}, ["pytest"]),
            ({"tests/test_a.py": "from pytest import fixture\n"}, ["pytest"]),
            ({"tests/test_a.py": "import unittest\n"}, ["python3 -m unittest discover -s tests"]),
            ({"tests/test_a.py": "from unittest import mock\n"}, ["python3 -m unittest discover -s tests"]),
            ({"tests/test_a.py": "x = 1\n", "tests/conftest.py": ""}, ["pytest"]),
            ({"tests/test_a.py": "x = 1\n", "conftest.py": ""}, ["pytest"]),
            ({"tests/test_a.py": "import pytest_mock\n"}, []),
            ({"tests/test_a.py": "x = 1\n"}, []),
        ]
        for files, expect in table:
            with self.subTest(files=files):
                self.assertEqual(cmds(files), expect)

    def test_cargo_gives_test_and_clippy(self):
        self.assertEqual(cmds({"Cargo.toml": ""}), ["cargo test", "cargo clippy"])

    def test_go_mod_gives_test_and_vet(self):
        self.assertEqual(cmds({"go.mod": "module x"}), ["go test ./...", "go vet ./..."])

    def test_makefile_targets_lint_test_check_in_that_order(self):
        mk = "check:\n\ttrue\ntest:\n\ttrue\nlint:\n\ttrue\nbuild:\n\ttrue\n"
        self.assertEqual(cmds({"Makefile": mk}), ["make lint", "make test", "make check"])
        self.assertEqual(cmds({"Makefile": "test-all:\n\ttrue\n.PHONY: test\n"}), [])
        self.assertEqual(cmds({"Makefile": "\ttest:\n"}), [])

    def test_sub_project_commands_carry_their_folder(self):
        got = commands({"package.json": pkg(lint="x"), "apps/web/package.json": pkg(test="x"), "apps/web/src/a.ts": ""})
        self.assertEqual(got, [(".", "npm run lint")])      # 대상을 주지 않으면 루트만
        d, root = make_repo({"package.json": pkg(lint="x"), "apps/web/package.json": pkg(test="x"), "apps/web/src/a.ts": ""})
        self.addCleanup(d.cleanup)
        both = [(c["dir"], c["cmd"]) for c in ph.detect_verify_commands(root, ["apps/web/src/a.ts"])]
        self.assertEqual(both, [(".", "npm run lint"), ("apps/web", "npm run test")])

    def test_runner_lock_file_in_a_parent_folder_is_found_from_a_sub_project(self):
        d, root = make_repo({"pnpm-lock.yaml": "", "apps/web/package.json": pkg(test="x"), "apps/web/a.ts": ""})
        self.addCleanup(d.cleanup)
        got = [c["cmd"] for c in ph.detect_verify_commands(root, ["apps/web/a.ts"])]
        self.assertEqual(got, ["pnpm test"])


# ─────────────────────────────────────────────────────────────
# E. 정규식 갈래 — 갈래마다 표본 하나
# ─────────────────────────────────────────────────────────────

KO_ENDINGS = "요 다 줘 봐 와 워 래 해 돼 야 어 아 여 려 쳐 져 음 함 임 림 김 네 냐 까 죠 지 셈 뜸 됨 옴 남 짐 럼".split()


class KoreanPredicateEndings(unittest.TestCase):
    def test_the_ending_list_in_this_test_matches_the_regex(self):
        alternatives = re.search(r"\(([^()]*)\)\[", ph.KO_PREDICATE_RE.pattern).group(1).split("|")
        self.assertEqual(alternatives, KO_ENDINGS)

    def test_each_ending_makes_an_english_heavy_request_korean(self):
        for e in KO_ENDINGS:
            with self.subTest(ending=e):
                self.assertEqual(ph.request_lang(f"The login page crashes 꺼{e}"), "ko")

    def test_without_a_predicate_the_same_request_is_english(self):
        self.assertEqual(ph.request_lang("The login page crashes 꺼"), "en")

    def test_ending_may_be_followed_by_punctuation(self):
        for tail in (".", "!", "?", "~", "…", "?!"):
            with self.subTest(tail=tail):
                self.assertEqual(ph.request_lang(f"The login page crashes 꺼져{tail}"), "ko")

    def test_a_screen_name_noun_is_not_a_predicate(self):
        for text in ("open the 장바구니 page", "go to the 결제 screen", "fix the 마이페이지 button"):
            with self.subTest(text=text):
                self.assertEqual(ph.request_lang(text), "en")


class SourceMarks(Repo):
    MARKED = ["README — 문서는 한국어로 쓴다", "AGENTS.md — 의존성을 늘리지 않는다", "CONTRIBUTING — 커밋은 작게", "docs/a.md — 규칙",
              "ci.yml: 린트를 돌린다", "ci.yaml — 규칙", "config.json — 규칙", "요청 — 로그인만", "사용자 — 로그인만", "문서 — 규칙",
              "CI — 규칙", "설정 — 규칙", "request — only login", "user — only login", "docs — rule", "doc — rule",
              "config — rule", "config: rule", "출처: README.md 규칙", "출처：README.md 규칙", "source: README.md rule",
              "로그인만 건드린다 (요청)", "로그인만 건드린다 (요청 원문)", "keep login only (request)"]

    def test_each_source_mark_alternative_counts_as_a_source(self):
        for item in self.MARKED:
            with self.subTest(item=item):
                self.assertTrue(pl.SOURCE_MARK.search(item))
                r = self.lint({"제약": item})
                self.assertFalse(has(r["warnings"], "출처가 없습니다"), r["warnings"])

    def test_an_item_without_a_mark_gets_the_no_source_warning(self):
        for item in ("지켜야 한다", "keep it small", "relaxed user stories", "xrequest — foo", "dev-user — foo"):
            with self.subTest(item=item):
                r = self.lint({"제약": item})
                self.assertTrue(has(r["warnings"], "출처가 없습니다"), r["warnings"])
                self.assertEqual(r["errors"], [])

    def test_none_marks_need_no_source(self):
        for value in ("없음", "(없음)", "none"):
            with self.subTest(value=value):
                self.assertFalse(has(self.warnings({"제약": value}), "출처"))


class StaticOnlyChecks(unittest.TestCase):
    def flagged(self, how):
        return bool(pl.check_check_methods([("화면에 문구가 보인다", how)]))

    def test_runner_and_script_combinations_are_static_only(self):
        for runner in ("npm", "pnpm", "yarn", "bun"):
            for script in ("typecheck", "type-check", "lint"):
                for mid in ("", "run "):
                    how = f"{runner} {mid}{script}"
                    with self.subTest(how=how):
                        self.assertTrue(self.flagged(how))

    def test_bare_static_tools_are_static_only(self):
        for how in ("typecheck", "type-check", "lint", "tsc", "tsc --noEmit", "eslint", "eslint src", "flutter analyze",
                    "dart analyze", "cargo clippy", "go vet", "go vet ./...", "mypy", "ruff", "ruff 실행", "mypy 통과",
                    "eslint passes", "TSC --NOEMIT", "mypy passes", "ruff passes", "lint passes", "tsc 실행"):
            with self.subTest(how=how):
                self.assertTrue(self.flagged(how))

    def test_other_checks_are_not_static_only(self):
        for how in ("pnpm test", "기존 테스트 tests/a.py", "사람이 직접 눌러 본다", "pytest", "npm run build", "flutter test",
                    "cargo test", "go test ./...", "lint 규칙을 읽어 본다", "ruff 와 pytest"):
            with self.subTest(how=how):
                self.assertFalse(self.flagged(how))

    def test_static_only_is_a_warning_in_a_whole_prompt_not_an_error(self):
        d, root = make_repo({**EXAMPLE_REPO})
        self.addCleanup(d.cleanup)
        crit = "버튼을 누르면 메시지가 보인다 — 확인: tsc --noEmit"
        r = result(prompt({"완료 기준": crit}), root)
        self.assertTrue(has(r["warnings"], "뿐입니다"))
        self.assertFalse(has(r["errors"], "완료 기준"))

    def test_pass_line_with_static_only_check_is_left_alone(self):
        self.assertEqual(pl.check_check_methods([("린트가 통과한다", "eslint")]), [])


CAN_PRESS_BODIES = ["결제 버튼을 누를 수 있다", "결제 버튼이 눌린다", "결제 버튼이 눌러진다", "결제 버튼을 클릭할 수 있다",
                    "결제 버튼이 활성화된다", "The pay button is clickable", "The pay button can be pressed",
                    "The pay button can be clicked", "The pay button can be tapped", "The pay button is enabled",
                    "The pay button becomes enabled", "The pay button become enabled"]
AFTER_PRESS_BODIES = ["누르면 완료 화면이 뜬다", "눌렀을 때 완료 화면이 뜬다", "누른 뒤 완료 화면이 뜬다", "누른 다음 완료 화면이 뜬다",
                      "누른 후 완료 화면이 뜬다", "클릭하면 완료 화면이 뜬다", "탭하면 완료 화면이 뜬다",
                      "The receipt shows when pressing", "The receipt shows after clicking", "The receipt shows on tapping",
                      "The receipt shows when pressed", "The receipt shows after clicked", "The receipt shows on tapped",
                      "pressing it opens the receipt", "pressing the button opens the receipt",
                      "clicking it opens the receipt", "clicking the button opens the receipt",
                      "tapping it opens the receipt", "tapping the button opens the receipt"]


class ButtonPressOutcome(unittest.TestCase):
    def test_each_can_press_alternative_without_an_outcome_warns(self):
        for body in CAN_PRESS_BODIES:
            with self.subTest(body=body):
                self.assertEqual(len(pl.check_press_outcome([body])), 1)

    def test_each_after_press_alternative_silences_the_warning(self):
        for after in AFTER_PRESS_BODIES:
            with self.subTest(after=after):
                self.assertEqual(pl.check_press_outcome(["결제 버튼이 활성화된다", after]), [])

    def test_each_can_press_alternative_is_silenced_by_an_outcome(self):
        for body in CAN_PRESS_BODIES:
            with self.subTest(body=body):
                self.assertEqual(pl.check_press_outcome([body, "누르면 완료 화면이 뜬다"]), [])

    def test_settings_that_are_not_buttons_do_not_count(self):
        self.assertEqual(pl.check_press_outcome(["다크 모드가 활성화된다", "The switch is enabled"]), [])

    def test_the_warning_goes_to_the_warning_list_of_a_whole_prompt(self):
        d, root = make_repo({**EXAMPLE_REPO})
        self.addCleanup(d.cleanup)
        r = result(prompt({"완료 기준": "결제 버튼을 누를 수 있다 — 확인: 사람이 직접 눌러 본다"}), root)
        self.assertTrue(has(r["warnings"], "누른 뒤"))
        self.assertEqual(r["errors"], [])


PROCESS_SAMPLES = ["I ran lint and it passed", "linter가 통과했어요", "prompt_lint 를 돌렸어요", "prompt_helper 로 찾았어요",
                   "린트를 통과했어요", "보조 스크립트로 확인했어요", "점검을 했어요", "점검도 했어요", "점검 결과 문제가 없어요",
                   "점검했어요", "점검해 보니 괜찮아요", "점검 통과했어요", "3단계로 나눴어요", "3 단계로 나눴어요",
                   "the checker said it is fine", "I ran the check twice", "Ran the checker"]


class ProcessTalk(unittest.TestCase):
    def talk(self, line, request=""):
        outside = "\n".join(["이렇게 이해했습니다", line, pl.CLOSING["ko"]])
        return [w for w in pl.check_answer(outside, "ko", request) if "점검 과정" in w]

    def test_each_process_alternative_is_warned(self):
        for line in PROCESS_SAMPLES:
            with self.subTest(line=line):
                self.assertEqual(len(self.talk(line)), 1)

    def test_innocent_lines_are_not_process_talk(self):
        for line in ("2단계 인증 화면을 고칩니다", "linted-glass 느낌의 카드는 건드리지 않습니다", "블랙리스트 화면을 고칩니다",
                     "로그인 화면을 고칩니다", "Checker 아님: 체크 박스를 고칩니다"):
            with self.subTest(line=line):
                self.assertEqual(self.talk(line), [])

    def test_a_word_the_user_wrote_is_not_process_talk(self):
        self.assertEqual(self.talk("린트 설정을 고칩니다", request="린트 설정을 고쳐 줘"), [])


class TestPathRecognition(unittest.TestCase):
    NAMES = ["test_search.py", "a/test_x.py", "login.test.ts", "login.spec.tsx", "login.cy.ts", "a_test.go", "a-test.js",
             "LoginTest.kt", "LoginTests.swift", "LoginSpec.scala", "src/LoginViewModelTest.kt:12", "tests/a_test.py:3-9"]

    def test_each_test_file_name_alternative_is_a_test_path(self):
        for name in self.NAMES:
            with self.subTest(name=name):
                self.assertTrue(pl._has_test_path(name))

    def test_each_test_folder_name_is_a_test_path(self):
        self.assertEqual(pl.TEST_DIRS, EXPECTED_TEST_DIRS)
        for d in sorted(EXPECTED_TEST_DIRS):
            for written in (d, d.upper()):
                with self.subTest(folder=written):
                    self.assertTrue(pl._has_test_path(f"app/{written}/helper.py"))

    def test_the_folder_must_be_a_folder_segment_not_the_file_name(self):
        for target in ("app/tests", "contest.py", "latest.py", "src/protest/a.py", "attest.ts", "notes/search.py"):
            with self.subTest(target=target):
                self.assertFalse(pl._has_test_path(target))

    def test_test_file_names_need_the_whole_pattern(self):
        for target in ("mytest_x.py", "test.py", "testing.py", "Contest.kt", "login.testing.ts", "a.test"):
            with self.subTest(target=target):
                self.assertFalse(pl._has_test_path(target))

    def test_adding_a_test_without_a_test_path_in_the_target_warns_in_lint(self):
        d, root = make_repo({**EXAMPLE_REPO, "src/x.py": "", "spec/x_spec.py": ""})
        self.addCleanup(d.cleanup)
        crit = "검색이 빈 문자열에도 죽지 않는다 — 확인: 테스트를 추가한다"
        warned = lambda target: has(result(prompt({"완료 기준": crit, "대상": target}), root)["warnings"], "테스트를 추가")
        self.assertTrue(warned("src/x.py"))
        for target in ("src/x.py, tests/test_search.py", "src/x.py, spec/x_spec.py", "src/x.py, spec/",
                       "src/x.py, tests/test_new.py (새 파일)"):
            with self.subTest(target=target):
                self.assertFalse(warned(target))

    def test_english_add_a_test_check_also_needs_a_test_path(self):
        d, root = make_repo({**EXAMPLE_REPO, "src/x.py": ""})
        self.addCleanup(d.cleanup)
        crit = "Search survives an empty string — check: add a test"
        r = result(GOOD_EN.replace("Targets: app/src/main/java/com/example/auth/LoginViewModel.kt", "Targets: src/x.py")
                   .replace("  - Entering a wrong password keeps the app open — check: existing test "
                            "app/src/test/java/com/example/auth/LoginViewModelTest.kt", "  - " + crit), root)
        self.assertTrue(has(r["warnings"], "테스트를 추가"))


class VerifyCommandNormalisation(unittest.TestCase):
    def test_each_location_option_is_dropped_with_its_value(self):
        self.assertEqual(pl.LOCATION_OPTS, EXPECTED_LOCATION_OPTS)
        for opt in sorted(EXPECTED_LOCATION_OPTS):
            with self.subTest(opt=opt):
                self.assertEqual(pl._norm_cmd(f"pnpm {opt} apps/web test"), "pnpm test")
                self.assertEqual(pl._norm_cmd(f"make {opt} sub lint"), "make lint")

    def test_each_equals_form_option_is_dropped(self):
        for opt in ("filter", "dir", "prefix", "cwd", "workspace"):
            with self.subTest(opt=opt):
                self.assertEqual(pl._norm_cmd(f"npm --{opt}=apps/web test"), "npm test")

    def test_run_is_dropped_for_every_js_runner_only(self):
        self.assertEqual(sorted(pl.JS_RUNNERS), EXPECTED_JS_RUNNERS)
        for runner in EXPECTED_JS_RUNNERS:
            with self.subTest(runner=runner):
                self.assertEqual(pl._norm_cmd(f"{runner} run test"), f"{runner} test")
                self.assertEqual(pl._norm_cmd(f"{runner} test"), f"{runner} test")
        self.assertEqual(pl._norm_cmd("make run test"), "make run test")

    def test_unknown_option_is_kept(self):
        self.assertEqual(pl._norm_cmd("pnpm --silent test"), "pnpm --silent test")

    def repo(self, runner_lock, scripts):
        d, root = make_repo({"package.json": pkg(**scripts), **runner_lock, "apps/web/package.json": pkg(**scripts),
                             "apps/web/src/a.ts": ""})
        self.addCleanup(d.cleanup)
        return root

    def verify_warnings(self, root, command, target="apps/web/src/a.ts"):
        return pl.check_verify(command, target, root)[1]

    def test_commands_in_other_forms_equal_the_known_candidate(self):
        table = [
            ({"pnpm-lock.yaml": ""}, "pnpm --filter web test"), ({"pnpm-lock.yaml": ""}, "pnpm -F web test"),
            ({"pnpm-lock.yaml": ""}, "pnpm test"), ({"pnpm-lock.yaml": ""}, "pnpm run test"),
            ({"package-lock.json": ""}, "npm --prefix apps/web test"), ({"package-lock.json": ""}, "npm run test"),
            ({"package-lock.json": ""}, "npm --workspace web run test"), ({"package-lock.json": ""}, "npm -w web test"),
            ({"yarn.lock": ""}, "yarn --cwd apps/web test"), ({"yarn.lock": ""}, "yarn run test"),
            ({"bun.lockb": ""}, "bun run test"), ({"bun.lockb": ""}, "bun test"),
            ({"bun.lockb": ""}, "bun --cwd apps/web run test"),
        ]
        for lock, command in table:
            with self.subTest(command=command, lock=sorted(lock)):
                self.assertEqual(self.verify_warnings(self.repo(lock, {"test": "x"}), command), [])

    def test_a_runner_the_repo_does_not_use_is_not_known(self):
        root = self.repo({"pnpm-lock.yaml": ""}, {"test": "x"})
        self.assertEqual(len(self.verify_warnings(root, "yarn test")), 1)

    def test_extra_arguments_after_a_known_command_warn(self):
        root = self.repo({"pnpm-lock.yaml": ""}, {"test": "x"})
        self.assertEqual(len(self.verify_warnings(root, "pnpm test --watch")), 1)

    def test_source_package_json_accepts_any_script_key_for_every_js_runner(self):
        d, root = make_repo({"package.json": pkg(**{"test:unit": "vitest"})})
        self.addCleanup(d.cleanup)
        for runner in EXPECTED_JS_RUNNERS:
            with self.subTest(runner=runner):
                self.assertEqual(pl.check_verify(f"{runner} test:unit (출처: package.json)", "", root)[1], [])
                self.assertEqual(len(pl.check_verify(f"{runner} nothing (출처: package.json)", "", root)[1]), 1)

    def test_source_makefile_accepts_a_target_name(self):
        d, root = make_repo({"Makefile": "docs-check:\n\ttrue\n"})
        self.addCleanup(d.cleanup)
        self.assertEqual(pl.check_verify("make docs-check (출처: Makefile)", "", root)[1], [])
        self.assertEqual(len(pl.check_verify("make nothing (출처: Makefile)", "", root)[1]), 1)


API_FILES = {
    "pages/": ["pages/orders.tsx", "pages/orders/index.tsx", "pages/api/orders.ts"],
    "app/": ["app/orders/page.tsx", "app/orders/route.ts", "app/api/orders/route.ts"],
    "routes/": ["routes/orders.ts", "routes/api/orders.js"],
    "src/pages/": ["src/pages/orders.tsx", "src/pages/api/orders.ts"],
    "src/app/": ["src/app/orders/page.tsx", "src/app/orders/route.ts"],
    "src/routes/": ["src/routes/orders.ts"],
}


class RouteFolders(unittest.TestCase):
    def test_route_dirs_are_exactly_the_documented_six(self):
        self.assertEqual(set(pl.ROUTE_DIRS), set(API_FILES))

    def test_every_route_folder_turns_a_file_path_into_an_address(self):
        for folder, files in API_FILES.items():
            for f in files:
                with self.subTest(file=f):
                    self.assertTrue(pl._api_in_paths("/orders", [f]) or "api/" in f)

    def test_every_route_folder_makes_the_address_known_without_api_prefix(self):
        for folder, files in API_FILES.items():
            with self.subTest(folder=folder):
                plain = [f for f in files if "/api/" not in f]
                self.assertTrue(plain)
                self.assertTrue(any(pl._api_in_paths("/orders", [f]) for f in plain))

    def test_an_api_prefixed_address_is_found_in_any_folder(self):
        self.assertTrue(pl._api_in_paths("/api/orders", ["lib/api/orders.ts"]))
        self.assertTrue(pl._api_in_paths("/api/orders", ["server/api/orders/route.ts"]))

    def test_other_folders_do_not_make_plain_addresses(self):
        for f in ("lib/orders.ts", "src/lib/orders.ts", "orders.ts", "docs/orders.md", "src/orders/page.tsx"):
            with self.subTest(file=f):
                self.assertFalse(pl._api_in_paths("/orders", [f]))

    def test_android_app_module_files_are_not_routes(self):
        for f in ("app/orders/OrdersActivity.kt", "app/src/orders.kt", "app/orders/util.ts", "src/app/orders/service.ts"):
            with self.subTest(file=f):
                self.assertFalse(pl._api_in_paths("/orders", [f]))

    def test_nested_address_matches_folder_chain_and_last_segment_with_or_without_extension(self):
        self.assertTrue(pl._api_in_paths("/api/v1/orders", ["pages/api/v1/orders.ts"]))
        self.assertTrue(pl._api_in_paths("/api/v1/orders", ["app/api/v1/orders/route.ts"]))
        self.assertFalse(pl._api_in_paths("/api/v1/orders", ["pages/api/v2/orders.ts"]))
        self.assertFalse(pl._api_in_paths("/api/orders", ["pages/api/orders-old.ts"]))


class PlaceholderTables(Repo):
    def test_placeholder_tables_are_the_ones_these_tests_expect(self):
        self.assertEqual(list(pl.CRITERIA_PLACEHOLDERS), EXPECTED_CRITERIA_PLACEHOLDERS)
        self.assertEqual(list(pl.CONSTRAINT_PLACEHOLDERS), EXPECTED_CONSTRAINT_PLACEHOLDERS)

    def test_each_criteria_placeholder_is_an_error_even_beside_real_text(self):
        for ph_text in EXPECTED_CRITERIA_PLACEHOLDERS:
            with self.subTest(placeholder=ph_text):
                errors, warnings, _ = pl.check_criteria(f"  - 문구가 보인다 {ph_text} — 확인: 기존 테스트 tests/test_search.py")
                self.assertEqual(len(errors), 1)
                self.assertIn(ph_text, errors[0])

    def test_each_criteria_placeholder_in_the_check_part_is_an_error(self):
        for ph_text in EXPECTED_CRITERIA_PLACEHOLDERS:
            with self.subTest(placeholder=ph_text):
                errors = pl.check_criteria(f"  - 문구가 보인다 — 확인: {ph_text}")[0]
                self.assertEqual(len(errors), 1)

    def test_each_criteria_placeholder_is_an_error_in_a_whole_prompt(self):
        for ph_text in EXPECTED_CRITERIA_PLACEHOLDERS:
            with self.subTest(placeholder=ph_text):
                r = self.lint({"완료 기준": f"{ph_text} — 확인: 기존 테스트 tests/test_search.py"})
                self.assertTrue(has(r["errors"], ph_text), r["errors"])

    def test_each_constraint_placeholder_is_an_error_not_a_warning(self):
        for ph_text in EXPECTED_CONSTRAINT_PLACEHOLDERS:
            with self.subTest(placeholder=ph_text):
                for item in (f"AGENTS.md — {ph_text}", ph_text):
                    r = self.lint({"제약": item})
                    self.assertTrue(has(r["errors"], f"'{ph_text}'"), r["errors"])
                    self.assertFalse(has(r["warnings"], "출처가 없습니다"), item)

    def test_a_constraint_placeholder_is_reported_once_per_entry_with_others_kept(self):
        r = self.lint({"제약": "AGENTS.md — (그 문서에 적힌 규칙), 요청 — 로그인만"})
        self.assertEqual(len([e for e in r["errors"] if "자리표시자" in e]), 1)


# ─────────────────────────────────────────────────────────────
# F. 칸 이름 변형, 표시 변형, glob
# ─────────────────────────────────────────────────────────────

KO_LABEL_VARIANTS = {
    "요청 원문": ["원 요청", "원요청", "요청", "요청 내용", "요청내용", "요청원문"],
    "상황": ["배경", "이해한 내용", "이해한내용"],
    "대상": ["대상 파일", "대상파일"],
    "완료 기준": ["완료기준", "완료 조건", "완료조건"],
    "검증": ["검증 방법", "검증방법", "검증 명령", "검증명령"],
    "제약": ["제약 사항", "제약사항", "제약 조건", "제약조건"],
    "가정": ["가정 사항", "가정사항"],
    "참고": ["참고 자료", "참고자료"],
    "작업 규칙": ["작업규칙", "실행 규칙", "실행규칙"],
}
EN_LABEL_VARIANTS = {
    "요청 원문": ["Original ask", "original request"],
    "상황": ["Context", "Background", "situation"],
    "목표": ["Objective", "goal"],
    "대상": ["Target", "Target files", "Target file", "Files to change", "targets"],
    "완료 기준": ["Done criteria", "Acceptance criteria", "Definition of done", "done when"],
    "검증": ["Verification", "Verify command", "Validation", "verify"],
    "제약": ["Constraint", "constraints"],
    "가정": ["Assumption", "assumptions"],
    "참고": ["Reference", "references"],
    "작업 규칙": ["Working rules", "Rules of work", "work rules"],
}


def relabel(text, old, new):
    return re.sub(r"^" + re.escape(old) + r"(?=\s*[:：])", new, text, count=1, flags=re.M)


class LabelVariants(Repo):
    def test_every_korean_variant_parses_to_its_field_and_is_flagged(self):
        for name, variants in KO_LABEL_VARIANTS.items():
            for v in variants:
                with self.subTest(variant=v):
                    fields, found = pl.parse(f"{v}: 값입니다\n")
                    self.assertEqual(fields, {name: "값입니다"})
                    self.assertEqual([x[0] for x in found], [name])

    def test_every_english_variant_parses_to_its_field_and_is_flagged(self):
        for name, variants in EN_LABEL_VARIANTS.items():
            for v in variants:
                with self.subTest(variant=v):
                    fields, found = pl.parse(f"{v}: some value\n", "en")
                    self.assertEqual(fields, {name: "some value"})
                    self.assertEqual([x[0] for x in found], [name])

    def test_standard_names_are_not_variants(self):
        for name in pl.REQUIRED + pl.OPTIONAL:
            for label in (name, pl.LABELS_EN[name]):
                with self.subTest(label=label):
                    fields, found = pl.parse(f"{label}: 값\n", "en" if label == pl.LABELS_EN[name] else "ko")
                    self.assertEqual((list(fields), found), ([name], []))

    def test_variant_in_a_korean_prompt_gets_the_standard_name_warning(self):
        base = {**BASE_FIELDS, "참고": "tests/test_search.py"}
        for name, variants in KO_LABEL_VARIANTS.items():
            for v in variants:
                with self.subTest(variant=v):
                    renamed = {(v if k == name else k): val for k, val in base.items()}
                    r = pl.lint_one(prompt(base=renamed), self.root)
                    self.assertTrue(has(r["warnings"], f"표준 이름 '{name}:'"), r["warnings"])
                    self.assertFalse(has(r["errors"], "칸이 없습니다"), r["errors"])

    def test_variant_in_an_english_prompt_gets_the_standard_name_warning(self):
        text = GOOD_EN + "References: tests/test_search.py\n"
        for name, variants in EN_LABEL_VARIANTS.items():
            for v in variants:
                with self.subTest(variant=v):
                    r = pl.lint_one(relabel(text, pl.LABELS_EN[name], v), self.root)
                    self.assertTrue(has(r["warnings"], f"표준 이름 '{pl.LABELS_EN[name]}:'"), r["warnings"])
                    self.assertFalse(has(r["errors"], "칸이 없습니다"), r["errors"])

    def test_english_variants_are_not_labels_in_a_korean_prompt(self):
        for line in ("Request: POST /api/login", "Context: x", "Verify: x"):
            with self.subTest(line=line):
                self.assertEqual(pl.parse(line + "\n", "ko")[0], {})

    def test_bullet_and_bold_decorations_are_kept_out_of_the_name(self):
        for line in ("- 목표: 값", "* 목표: 값", "## 목표: 값", "**목표**: 값", "목표 : 값", "목표：값"):
            with self.subTest(line=line):
                self.assertEqual(pl.parse(line + "\n")[0], {"목표": "값"})


class MarkVariants(Repo):
    files = {"notes/exists.py": ""}
    NEW = ["(새 파일)", "(새 폴더)", "(새파일)", "(새로 만듦)", "(새로 만들)", "(신규)", "(신규 파일)", "(신규 폴더)", "(new)",
           "(new file)", "(new folder)", "(NEW FILE)", "( 새 파일 )", "— 새 파일", "- 새 폴더", "— new file", "- new folder"]
    UNVERIFIED = ["(확인 필요)", "(확인필요)", "( 확인 필요 )", "(needs check)", "(need check)", "(needs checking)",
                  "(unverified)", "(Unverified)", "(to be confirmed)", "(To Be Confirmed)"]
    NONE = ["없음", "(없음)", "해당 없음", "해당없음", "(해당 없음)", "요청에 없음", "(요청에 없음)", "(요청·저장소 문서에 없음)",
            "(요청에 제약 없음)", "none", "None", "NONE.", "n/a", "N/A", "not applicable", "Not Applicable.", "(none)",
            "(None in the request or repo docs)"]

    def test_each_new_file_mark_lets_a_missing_file_in_an_existing_folder_pass(self):
        for mark in self.NEW:
            with self.subTest(mark=mark):
                self.assertTrue(pl.NEW_FILE_MARK.search(f"notes/fresh.py {mark}"))
                self.assertEqual(self.target(f"notes/fresh.py {mark}"), ([], []))

    def test_without_a_mark_the_missing_file_is_an_error(self):
        errors, warnings = self.target("notes/fresh.py")
        self.assertEqual((len(errors), warnings), (1, []))

    def test_a_dash_phrase_that_only_starts_with_new_file_is_not_a_mark(self):
        text = "notes/fresh.py — 새 파일을 만들지 않는다"
        self.assertIsNone(pl.NEW_FILE_MARK.search(text))
        self.assertEqual(len(self.target(text)[0]), 1)

    def test_new_file_mark_on_a_file_that_exists_is_a_warning_not_an_error(self):
        errors, warnings = self.target("notes/exists.py (새 파일)")
        self.assertEqual((errors, len(warnings)), ([], 1))

    def test_new_file_in_a_missing_folder_is_a_warning_not_an_error(self):
        errors, warnings = self.target("nowhere/fresh.py (새 파일)")
        self.assertEqual((errors, len(warnings)), ([], 1))

    def test_each_unverified_mark_silences_a_missing_path(self):
        for mark in self.UNVERIFIED:
            with self.subTest(mark=mark):
                self.assertTrue(pl.UNVERIFIED_MARK.search(mark))
                self.assertEqual(self.target(f"nowhere/x.py {mark}"), ([], []))
                self.assertEqual(self.target(mark), ([], []))
                self.assertEqual(pl.check_verify(mark, "", self.root), ([], []))

    def test_target_without_any_path_and_without_a_mark_is_an_error(self):
        errors, _ = self.target("로그인 화면")
        self.assertEqual(len(errors), 1)

    def test_each_none_variant_counts_as_none(self):
        for value in self.NONE:
            with self.subTest(value=value):
                self.assertTrue(pl.NONE_MARK.match(value))
                self.assertEqual(pl._count_assumptions(value), 0)

    def test_real_content_is_not_a_none_mark(self):
        for value in ("로그인 화면만 유지한다", "none of the tests may be removed", "(nonexistent file)", "없는 파일을 고친다 (없음)",
                      "요청에 있음", "not allowed"):
            with self.subTest(value=value):
                self.assertIsNone(pl.NONE_MARK.match(value))

    def test_each_none_variant_in_the_constraint_field_gives_no_warning(self):
        for value in self.NONE:
            with self.subTest(value=value):
                r = self.lint({"제약": value})
                self.assertEqual((r["errors"], r["warnings"]), ([], []))


GLOB_CASES = [
    ("src/**/*.ts", "src/a.ts", True), ("src/**/*.ts", "src/a/b/c.ts", True), ("src/**/*.ts", "src/a.js", False),
    ("src/*.ts", "src/a.ts", True), ("src/*.ts", "src/a/b.ts", False), ("src/*.ts", "src/a.tsx", False),
    ("**/*.py", "a.py", True), ("**/*.py", "x/y/a.py", True), ("**/*.py", "x/y/a.pyc", False),
    ("docs/**", "docs/a/b.md", True), ("docs/**", "docs/a.md", True), ("docs/**", "other/a.md", False),
    ("a?.py", "ab.py", True), ("a?.py", "a/.py", False), ("a?.py", "abc.py", False), ("a?.py", "a.py", False),
    ("./src/*.ts", "src/a.ts", True), ("file.py", "filexpy", False), ("a+b.py", "a+b.py", True),
    ("*", "a", True), ("*", "a/b", False), ("**", "a/b", True), ("t*t", "test", True), ("t*t", "t/t", False),
    ("**/x", "x", True), ("**/x", "a/b/x", True), ("**/x", "ax", False),
]


class GlobTranslation(Repo):
    files = {"src/x.ts": "", "docs/guide/a.md": "", "node_modules/pkg/index.js": "", "build/out.js": ""}

    def test_glob_to_regex_cases(self):
        for pattern, path, expect in GLOB_CASES:
            with self.subTest(pattern=pattern, path=path):
                self.assertEqual(bool(pl._glob_regex(pattern).match(path)), expect)

    def test_glob_hit_finds_files_and_folders_in_the_repo(self):
        for pattern, hit in (("src/**/*.ts", True), ("src/*.ts", True), ("**/*.ts", True), ("src/*.js", False), ("docs/**", True),
                             ("do*", True), ("sr?", True), ("src/x.t?", True), ("docs/guide/*.js", False), ("docs/*/*.md", True),
                             ("**/*.md", True), ("nothing/**", False)):
            with self.subTest(pattern=pattern):
                self.assertEqual(pl._glob_hit(pattern, self.root), hit)

    def test_glob_hit_skips_vendor_folders(self):
        for pattern in ("**/index.js", "node_modules/**", "build/*.js", "**/out.js"):
            with self.subTest(pattern=pattern):
                self.assertFalse(pl._glob_hit(pattern, self.root))

    def test_a_glob_that_matches_is_clean_and_one_that_does_not_is_a_warning_not_an_error(self):
        self.assertEqual(self.target("src/**/*.ts"), ([], []))
        errors, warnings = self.target("src/**/*.js")
        self.assertEqual((errors, len(warnings)), ([], 1))
        self.assertIn("src/**/*.js", warnings[0])

    def test_glob_among_other_paths_counts_toward_the_target_limit(self):
        _, warnings = self.target("src/**/*.ts, src/x.ts, docs/guide/a.md, notes/search.py")
        self.assertTrue(has(warnings, "대상이 4개입니다"))

    def test_globs_that_leave_the_repo_are_ignored(self):
        for g in ("../*.py", "/etc/*.conf"):
            with self.subTest(glob=g):
                errors, warnings = self.target(f"{g}, src/x.ts")
                self.assertEqual((errors, warnings), ([], []))

    def test_glob_split_takes_glob_tokens_out_of_the_item(self):
        rest, globs = pl._split_globs("src/**/*.ts 와 notes/search.py")
        self.assertEqual(globs, ["src/**/*.ts"])
        self.assertNotIn("**", rest)
        self.assertIn("notes/search.py", rest)


# ─────────────────────────────────────────────────────────────
# G. CLI — 종료 코드, 출력 모양, 스킬 폴더 제외
# ─────────────────────────────────────────────────────────────

class CliBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = tempfile.mkdtemp()
        cls.env = clean_env(cls.home)
        cls.d, cls.root = make_repo(EXAMPLE_REPO)

    @classmethod
    def tearDownClass(cls):
        cls.d.cleanup()
        shutil.rmtree(cls.home, ignore_errors=True)

    def call(self, main, args, stdin=""):
        """같은 프로세스에서 main을 부른다 (종료 코드·출력·오류 출력). 빠르다"""
        out, err = io.StringIO(), io.StringIO()
        fake = io.TextIOWrapper(io.BytesIO(stdin.encode("utf-8")), encoding="utf-8")
        with mock.patch.object(sys, "stdin", fake), redirect_stdout(out), redirect_stderr(err):
            code = main(["script"] + list(args))
        return code, out.getvalue(), err.getvalue()

    def run_cli(self, script, args, stdin="", cwd=None):
        p = subprocess.run([sys.executable, "-B", script] + list(args), input=stdin.encode("utf-8"), capture_output=True,
                           timeout=60, env=self.env, cwd=cwd or self.home)
        return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")


class HelperCli(CliBase):
    def run_h(self, args, stdin=""):
        return self.call(ph.main, args, stdin)

    def test_help_forms_and_no_arguments_print_usage_and_exit_zero(self):
        for args in ([], ["-h"], ["--help"]):
            with self.subTest(args=args):
                code, out, _ = self.run_h(args)
                self.assertEqual(code, 0)
                self.assertIn("사용법", out)
                self.assertIn("scan", out)

    def test_template_modes_print_the_template(self):
        for args, text in ((["template"], ph.TEMPLATE), (["template", "--en"], ph.TEMPLATE_EN)):
            with self.subTest(args=args):
                code, out, _ = self.run_h(args)
                self.assertEqual((code, out.strip()), (0, text.strip()))

    def test_unknown_mode_exits_two_and_says_so_on_stderr(self):
        code, out, err = self.run_h(["bogus"])
        self.assertEqual((code, out), (2, ""))
        self.assertIn("bogus", err)

    def test_empty_request_exits_two(self):
        for args, stdin in ((["scan", "--root", str(self.root)], ""), (["scan", "--root", str(self.root)], "  \n\t\n"),
                            (["scan", "--root", str(self.root), "   "], ""), (["scan", "--text", "--root", str(self.root)], "")):
            with self.subTest(args=args, stdin=stdin):
                code, _, err = self.run_h(args, stdin)
                self.assertEqual(code, 2)
                self.assertIn("비어", err)

    def test_root_without_a_value_exits_two(self):
        code, _, err = self.run_h(["scan", "--root"], "로그인 고쳐 줘")
        self.assertEqual(code, 2)
        self.assertIn("--root", err)

    def test_root_that_is_not_a_folder_exits_two(self):
        for root in (str(self.root / "gradlew"), str(self.root / "nowhere")):
            with self.subTest(root=root):
                code, _, err = self.run_h(["scan", "--root", root], "로그인 고쳐 줘")
                self.assertEqual(code, 2)
                self.assertIn("폴더가 아닙니다", err)

    def test_scan_from_stdin_prints_json_with_the_documented_keys(self):
        code, out, _ = self.run_h(["scan", "--root", str(self.root)], "app/src/main/java/com/example/auth/LoginViewModel.kt 고쳐 줘\n")
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(set(data), {"lang", "is_task", "present_fields", "missing_fields", "pointers", "open_ended",
                                     "new_feature", "vague", "danger", "too_big", "numbered_items", "length", "root",
                                     "root_is_git", "paths", "verify_commands"})
        self.assertEqual(data["root"], str(self.root))
        self.assertTrue(data["root_is_git"])
        self.assertEqual([p["exists"] for p in data["paths"]], [True])
        self.assertIn("./gradlew test", [c["cmd"] for c in data["verify_commands"]])

    def test_scan_text_flag_prints_the_report_lines(self):
        code, out, _ = self.run_h(["scan", "--text", "--root", str(self.root), "이거 알아서 고쳐줘"])
        self.assertEqual(code, 0)
        for label in ("저장소 루트:", "요청에 있는 항목:", "요청에 빠진 항목:", "가리키는 말: 이거", "검증 명령 후보:"):
            self.assertIn(label, out)
        self.assertRaises(ValueError, json.loads, out)

    def test_scan_argument_text_equals_stdin_text(self):
        a = self.run_h(["scan", "--root", str(self.root), "이거 고쳐줘"])
        b = self.run_h(["scan", "--root", str(self.root)], "이거 고쳐줘")
        self.assertEqual(a, b)

    def test_internal_error_exits_three_and_says_so(self):
        buf = io.StringIO()
        with mock.patch.object(ph, "scan", side_effect=RuntimeError("boom")), redirect_stdout(buf):
            code = ph.main(["prompt_helper.py", "scan", "--root", str(self.root), "--text", "고쳐 줘"])
        self.assertEqual(code, 3)
        self.assertIn("내부 오류", buf.getvalue())

    def test_main_returns_codes_without_a_subprocess(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(ph.main(["prompt_helper.py"]), 0)
            self.assertEqual(ph.main(["prompt_helper.py", "-h"]), 0)
            self.assertEqual(ph.main(["prompt_helper.py", "template"]), 0)
            self.assertEqual(ph.main(["prompt_helper.py", "scan", "--root", str(self.root), "--text", "고쳐 줘"]), 0)
        with mock.patch.object(sys.stderr, "write"):
            self.assertEqual(ph.main(["prompt_helper.py", "bogus"]), 2)


class LintCli(CliBase):
    def run_l(self, args, stdin=""):
        return self.call(pl.main, args, stdin)

    def test_help_forms_print_usage_and_exit_zero(self):
        for args in (["-h"], ["--help"]):
            with self.subTest(args=args):
                code, out, _ = self.run_l(args)
                self.assertEqual(code, 0)
                self.assertIn("사용법", out)
                self.assertIn("종료 코드", out)

    def test_clean_prompt_exits_zero(self):
        code, out, _ = self.run_l(["--root", str(self.root)], GOOD)
        self.assertEqual(code, 0)
        self.assertIn("판정: 통과", out)

    def test_prompt_with_a_warning_only_still_exits_zero(self):
        code, out, _ = self.run_l(["--root", str(self.root)], prompt({"목표": "가" * 201}))
        self.assertEqual(code, 0)
        self.assertIn("경고 1개", out)
        self.assertNotIn("✗", out)

    def test_prompt_with_an_error_exits_one(self):
        code, out, _ = self.run_l(["--root", str(self.root)], prompt({"대상": None}))
        self.assertEqual(code, 1)
        self.assertIn("✗", out)
        self.assertIn("고칠 것", out)

    def test_one_bad_prompt_among_several_exits_one(self):
        two = "프롬프트 1/2\n" + GOOD + "프롬프트 2/2\n" + prompt({"대상": None})
        code, out, _ = self.run_l(["--root", str(self.root)], two)
        self.assertEqual(code, 1)
        self.assertIn("[프롬프트 2/2]", out)

    def test_no_prompt_in_the_input_exits_two(self):
        for stdin in ("", "  \n", "그냥 한 줄 글입니다"):
            with self.subTest(stdin=stdin):
                code, out, _ = self.run_l(["--root", str(self.root)], stdin)
                self.assertEqual(code, 2)
                self.assertIn("점검할 프롬프트가 없습니다", out)

    def test_root_without_a_value_exits_two(self):
        code, _, err = self.run_l(["--root"], GOOD)
        self.assertEqual(code, 2)
        self.assertIn("--root", err)

    def test_root_that_is_not_a_folder_exits_two(self):
        for root in (str(self.root / "gradlew"), str(self.root / "nowhere")):
            with self.subTest(root=root):
                code, _, err = self.run_l(["--root", root], GOOD)
                self.assertEqual(code, 2)
                self.assertIn("폴더가 아닙니다", err)

    def test_json_output_parses_and_has_the_documented_keys(self):
        code, out, _ = self.run_l(["--json", "--root", str(self.root)], prompt({"대상": None}))
        self.assertEqual(code, 1)
        data = json.loads(out)
        self.assertEqual(set(data), {"root", "prompts", "answer_warnings"})
        self.assertEqual(data["root"], str(self.root))
        self.assertEqual(len(data["prompts"]), 1)
        one = data["prompts"][0]
        self.assertEqual(set(one), {"fields", "errors", "warnings", "lang"})
        self.assertEqual(one["lang"], "ko")
        self.assertTrue(has(one["errors"], "'대상:' 칸이 없습니다"))
        self.assertEqual(one["fields"]["목표"], BASE_FIELDS["목표"])
        self.assertEqual(data["answer_warnings"], [])

    def test_json_output_for_an_english_prompt_says_en(self):
        _, out, _ = self.run_l(["--json", "--root", str(self.root)], GOOD_EN)
        self.assertEqual(json.loads(out)["prompts"][0]["lang"], "en")

    def test_json_exit_code_matches_the_text_mode(self):
        for text, code in ((GOOD, 0), (prompt({"대상": None}), 1)):
            with self.subTest(code=code):
                self.assertEqual(self.run_l(["--json", "--root", str(self.root)], text)[0], code)
                self.assertEqual(self.run_l(["--root", str(self.root)], text)[0], code)

    def test_whole_answer_gets_answer_warnings_in_json(self):
        answer = "점검 결과입니다\n```\n" + GOOD + "```\n"
        code, out, _ = self.run_l(["--json", "--root", str(self.root)], answer)
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["prompts"][0]["errors"], [])
        self.assertTrue(has(data["answer_warnings"], "첫 줄"))
        self.assertTrue(has(data["answer_warnings"], "마지막 줄"))

    def test_question_mode_prints_warnings_and_exits_zero(self):
        code, out, _ = self.run_l(["--question"], "어떤 화면인가요? 언제부터인가요? 몇 번인가요?")
        self.assertEqual(code, 0)
        self.assertIn("질문 점검", out)
        self.assertIn("△", out)
        self.assertIn("질문이 3개", out)

    def test_question_mode_clean_question_has_no_warning_line(self):
        code, out, _ = self.run_l(["--question"], "어느 화면인가요? (예: 로그인 / 설정)")
        self.assertEqual(code, 0)
        self.assertNotIn("△", out)
        self.assertIn("점검 끝", out)

    def test_question_mode_english_asks_with_the_english_opening(self):
        _, out, _ = self.run_l(["--question"], "Which screen? (e.g. login / settings)")
        self.assertIn("Quick question first", out)

    def test_empty_question_exits_two(self):
        for stdin in ("", "\n  \n"):
            with self.subTest(stdin=stdin):
                code, _, err = self.run_l(["--question"], stdin)
                self.assertEqual(code, 2)
                self.assertIn("질문이 없습니다", err)

    def test_prompt_as_arguments_is_read_like_stdin(self):
        code, out, _ = self.run_l(["--root", str(self.root), GOOD])
        self.assertEqual((code, "판정: 통과" in out), (0, True))

    def test_internal_error_exits_three(self):
        buf = io.StringIO()
        with mock.patch.object(pl, "lint", side_effect=RuntimeError("boom")), redirect_stdout(buf):
            code = pl.main(["prompt_lint.py", "--root", str(self.root), GOOD])
        self.assertEqual(code, 3)
        self.assertIn("내부 오류", buf.getvalue())

    def test_main_codes_without_a_subprocess(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(pl.main(["prompt_lint.py", "-h"]), 0)
            self.assertEqual(pl.main(["prompt_lint.py", "--root", str(self.root), GOOD]), 0)
            self.assertEqual(pl.main(["prompt_lint.py", "--root", str(self.root), prompt({"대상": None})]), 1)
            self.assertEqual(pl.main(["prompt_lint.py", "--root", str(self.root), "아무 글"]), 2)
            self.assertEqual(pl.main(["prompt_lint.py", "--question", "어느 화면인가요? (예: 로그인 / 설정)"]), 0)
        with mock.patch.object(sys.stderr, "write"):
            self.assertEqual(pl.main(["prompt_lint.py", "--root"]), 2)
            self.assertEqual(pl.main(["prompt_lint.py", "--root", str(self.root / "gradlew"), GOOD]), 2)


class RealProcessSmoke(CliBase):
    """진짜 프로세스로 한 번씩 — 파이프로 받은 입력, 종료 코드, 작업 폴더"""

    def test_helper_exit_codes_and_streams(self):
        self.assertEqual(self.run_cli(HELPER, [])[0], 0)
        self.assertIn("사용법", self.run_cli(HELPER, ["--help"])[1])
        code, out, err = self.run_cli(HELPER, ["bogus"])
        self.assertEqual((code, out), (2, ""))
        self.assertIn("bogus", err)
        self.assertEqual(self.run_cli(HELPER, ["scan", "--root", str(self.root)], "")[0], 2)
        code, out, _ = self.run_cli(HELPER, ["scan", "--root", str(self.root)], "이거 고쳐 줘\n")
        self.assertEqual((code, json.loads(out)["pointers"]), (0, ["이거"]))

    def test_lint_exit_codes_zero_one_two(self):
        self.assertEqual(self.run_cli(LINT, ["--root", str(self.root)], GOOD)[0], 0)
        self.assertEqual(self.run_cli(LINT, ["--root", str(self.root)], prompt({"대상": None}))[0], 1)
        self.assertEqual(self.run_cli(LINT, ["--root", str(self.root)], "")[0], 2)
        self.assertIn("사용법", self.run_cli(LINT, ["-h"])[1])

    def test_lint_json_through_a_pipe(self):
        code, out, _ = self.run_cli(LINT, ["--json", "--root", str(self.root)], GOOD)
        self.assertEqual((code, json.loads(out)["prompts"][0]["errors"]), (0, []))

    def test_invalid_utf8_on_stdin_does_not_crash(self):
        for script, args in ((HELPER, ["scan"]), (LINT, [])):
            with self.subTest(script=Path(script).name):
                p = subprocess.run([sys.executable, "-B", script] + args + ["--root", str(self.root)],
                                   input=b"\xff\xfe \xed\xa0 \xea\xb3\xa0 \xeb\xaa\xa9\xed\x91\x9c: x",
                                   capture_output=True, timeout=60, env=self.env, cwd=self.home)
                self.assertIn(p.returncode, (0, 1, 2))      # 3이면 내부 오류로 점검하지 못한 것이다
                self.assertNotIn(b"Traceback", p.stderr + p.stdout)

    def test_root_defaults_to_the_git_top_level_of_the_working_folder(self):
        d, root = make_repo({"sub/a.txt": ""})
        self.addCleanup(d.cleanup)
        subprocess.run(["git", "init", "-q"], cwd=root, check=True, env=self.env)
        for script, args in ((HELPER, ["scan", "--text", "고쳐 줘"]), (LINT, ["--json", GOOD])):
            with self.subTest(script=Path(script).name):
                code, out, _ = self.run_cli(script, args, cwd=str(root / "sub"))
                self.assertIn(code, (0, 1))
                self.assertIn(str(root), out)


class GitPathspec(unittest.TestCase):
    """스킬 자신의 폴더는 주소를 찾는 범위에서 뺀다"""

    def test_pathspec_excludes_the_skill_folder_when_the_root_contains_it(self):
        repo_root = SKILL_DIR.parent.parent
        self.assertEqual(pl._git_pathspec(repo_root), ["--", ".", ":(exclude)skills/prompt-builder"])
        self.assertEqual(pl._git_pathspec(SKILL_DIR.parent), ["--", ".", ":(exclude)prompt-builder"])

    def test_pathspec_does_not_exclude_when_the_root_is_the_skill_folder_or_elsewhere(self):
        self.assertEqual(pl._git_pathspec(SKILL_DIR), ["--", "."])
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.assertEqual(pl._git_pathspec(Path(d.name)), ["--", "."])

    def test_address_mentioned_only_inside_the_skill_folder_is_still_unknown_when_run_from_there(self):
        home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, home, True)
        env = clean_env(home)
        d, root = make_repo({"app.py": "", "docs/readme.txt": "nothing here\n"})
        self.addCleanup(d.cleanup)
        skill = root / "skills" / "prompt-builder"
        skill.mkdir(parents=True)
        for name in ("prompt_lint.py", "prompt_helper.py"):
            shutil.copy(SKILL_DIR / name, skill / name)
        (skill / "NOTES.md").write_text("예: POST /orders 로 주문을 만든다\n", encoding="utf-8")
        subprocess.run(["git", "init", "-q"], cwd=root, check=True, env=env)
        subprocess.run(["git", "add", "-A"], cwd=root, check=True, env=env)
        text = prompt({"목표": "POST /orders 로 주문을 만드는 버그를 고친다", "대상": "app.py"})

        def run():
            p = subprocess.run([sys.executable, "-B", str(skill / "prompt_lint.py"), "--json"], input=text.encode("utf-8"),
                               capture_output=True, timeout=60, env=env, cwd=str(skill))
            return json.loads(p.stdout.decode("utf-8"))["prompts"][0]["warnings"]

        self.assertTrue(has(run(), "'POST /orders'"))                    # 스킬 폴더 안의 글자는 주소로 치지 않는다
        (root / "docs" / "api.md").write_text("POST /orders creates an order\n", encoding="utf-8")
        subprocess.run(["git", "add", "-A"], cwd=root, check=True, env=env)
        self.assertFalse(has(run(), "'POST /orders'"))                   # 저장소 다른 곳에 있으면 알려진 주소


class ApiAddressLookup(unittest.TestCase):
    """_in_repo / _unknown_apis — 진짜 git 저장소로 (HOME은 임시 폴더)"""

    def setUp(self):
        self.home = tempfile.mkdtemp()
        patcher = mock.patch.dict(os.environ, clean_env(self.home))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(shutil.rmtree, self.home, True)

    def repo(self, files):
        d, root = make_repo(files)
        self.addCleanup(d.cleanup)
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        subprocess.run(["git", "add", "-A"], cwd=root, check=True)
        return root

    def unknown(self, root, text, request=""):
        pl._RUN_CACHE.clear()
        return pl._unknown_apis(text, root, request)

    def test_address_written_in_a_tracked_file_is_known(self):
        root = self.repo({"docs/api.md": "POST /orders creates one\n"})
        self.assertEqual(self.unknown(root, "POST /orders 를 부른다"), [])
        self.assertEqual(self.unknown(root, "POST /orders 와 GET /carts 를 부른다"), ["GET /carts"])

    def test_file_based_route_makes_the_address_known(self):
        for f in ("pages/orders.tsx", "app/orders/route.ts", "app/orders/page.tsx", "routes/orders.ts",
                  "src/pages/orders.tsx", "src/app/orders/route.ts", "src/routes/orders.ts"):
            with self.subTest(file=f):
                self.assertEqual(self.unknown(self.repo({f: "export {}\n"}), "POST /orders 를 부른다"), [])

    def test_file_in_another_folder_does_not_make_a_plain_address_known(self):
        self.assertEqual(self.unknown(self.repo({"lib/orders.ts": "export {}\n"}), "POST /orders 를 부른다"), ["POST /orders"])

    def test_address_in_the_users_request_is_not_checked(self):
        root = self.repo({"a.txt": "x\n"})
        self.assertEqual(self.unknown(root, "POST /orders 를 부른다", request="POST /orders 로 보내 줘"), [])

    def test_value_slots_split_the_address_into_fixed_parts(self):
        root = self.repo({"docs/api.md": "DELETE /orders/{id}/cancel\n"})
        self.assertEqual(self.unknown(root, "DELETE /orders/{id}/cancel 을 부른다"), [])
        self.assertEqual(self.unknown(root, "DELETE /orders/{id}/refund 을 부른다"), ["DELETE /orders/{id}/refund"])

    def test_not_a_git_repository_skips_the_check(self):
        d, root = make_repo({"a.txt": "x\n"})
        self.addCleanup(d.cleanup)
        shutil.rmtree(root / ".git")
        self.assertEqual(self.unknown(root, "POST /nothing 를 부른다"), [])

    def test_unknown_address_is_a_warning_in_a_whole_prompt(self):
        root = self.repo({**EXAMPLE_REPO})
        r = pl.lint(prompt({"목표": "POST /invented 로 보내는 버그를 고친다"}), root)["prompts"][0]
        self.assertTrue(has(r["warnings"], "'POST /invented'"))
        self.assertEqual(r["errors"], [])


# ─────────────────────────────────────────────────────────────
# H. 통과류 줄, 속도 기준, 개발 도구 확인, 그 밖의 경계
# ─────────────────────────────────────────────────────────────

PASS_LINES = [
    "테스트가 통과한다", "테스트 코드가 통과한다", "테스트 스위트가 통과한다", "테스트 케이스가 통과한다", "테스트 전체가 통과한다",
    "테스트 전부가 통과한다", "테스트는 통과한다", "테스트도 통과한다", "테스트를 통과한다", "테스트에 통과한다", "테스트까지 통과한다",
    "테스트가 모두 통과한다", "테스트가 다시 통과한다", "테스트가 계속 통과한다", "테스트가 정상적으로 통과한다",
    "빌드가 성공한다", "린트가 통과한다", "검증 명령이 통과한다", "타입 검사가 통과한다", "CI가 초록이다",
    "`pnpm test`가 통과한다", "pytest가 통과한다", "tests/test_a.py가 통과한다", "pytest (전체)가 통과한다",
    "검증 명령을 통과한다", "린트를 통과한다",
    "tests pass", "The tests pass", "tests passing", "tests succeed", "tests succeeded", "the build succeeds",
    "the build stays green", "tests stay green", "lint turns green", "the build is green", "the tests are green",
    "tests all pass", "tests still pass", "tests both pass", "tests now pass", "tests again pass", "tests successfully pass",
    "lint cleanly passes", "`npm test` passes", "pytest passes",
]
NOT_PASS_LINES = ["테스트를 통과하고 로그인이 된다", "테스트를 통과한 뒤 화면이 열린다", "결제가 통과된다", "tests pass and then the page opens",
                  "tests pass, then login works", "화면이 초록색이다"]


class PassLines(unittest.TestCase):
    def test_each_pass_alternative_is_a_pass_line(self):
        for line in PASS_LINES:
            with self.subTest(line=line):
                self.assertTrue(pl.PASS_RE.search(line), line)

    def test_lines_that_continue_or_name_a_screen_result_are_not_pass_lines(self):
        for line in NOT_PASS_LINES:
            with self.subTest(line=line):
                self.assertFalse(pl.PASS_RE.search(line), line)

    def test_a_pass_line_needs_no_check_mark_but_alone_is_a_warning(self):
        errors, warnings, _ = pl.check_criteria("  - 테스트 스위트가 통과한다")
        self.assertEqual(errors, [])
        self.assertTrue(has(warnings, "검증 명령 통과뿐"))

    def test_a_line_that_is_not_a_pass_line_needs_a_check_mark(self):
        errors, _, _ = pl.check_criteria("  - 화면이 초록색이다")
        self.assertEqual(len(errors), 1)


SPEED_BODIES = ["검색이 더 빨리 뜬다", "목록이 빨라진다", "목록이 빠르게 열린다", "목록이 느리지 않다", "목록이 오래 걸리지 않고 열린다",
                "the list opens faster", "the list opens quicker", "the list opens quickly", "the list is no longer slow"]
DEV_TOOL_HOWS = ["사람이 직접 개발자 도구를 연다", "사람이 직접 네트워크 탭을 본다", "사람이 직접 devtools를 연다",
                 "사람이 직접 network tab을 본다", "사람이 직접 curl로 호출한다", "사람이 직접 코드를 열어 본다",
                 "사람이 직접 코드를 열어 본다", "사람이 직접 소스를 열어 본다", "사람이 직접 소스 파일을 본다",
                 "사람이 직접 파일을 열어 코드를 본다", "사람이 직접 파일을 열어 함수를 본다", "사람이 직접 파일을 열어 선언을 본다",
                 "사람이 직접 파일을 열어 변수를 본다", "manual — open the code", "manual — open the source", "manual — read the code",
                 "manually read the code"]


class CheckMethodWarnings(unittest.TestCase):
    def test_each_speed_word_with_only_a_human_comparison_warns(self):
        for body in SPEED_BODIES:
            with self.subTest(body=body):
                out = pl.check_check_methods([(body, "사람이 직접 눌러 본다")])
                self.assertEqual(len(out), 1)
                self.assertIn("속도 기준", out[0])

    def test_a_tested_check_anywhere_silences_the_speed_warning(self):
        out = pl.check_check_methods([("목록이 더 빨리 뜬다", "사람이 직접 눌러 본다"), ("원인이 고쳐진다", "기존 테스트 tests/a.py")])
        self.assertEqual(out, [])

    def test_a_speed_word_in_a_line_without_a_check_is_not_judged(self):
        self.assertEqual(pl.check_check_methods([("목록이 더 빨리 뜬다", None)]), [])

    def test_each_dev_tool_way_of_checking_by_hand_is_a_warning(self):
        for how in DEV_TOOL_HOWS:
            with self.subTest(how=how):
                errors, warnings, _ = pl.check_criteria(f"  - 문구가 보인다 — 확인: {how}")
                self.assertEqual(errors, [])
                self.assertTrue(has(warnings, "개발 도구"), warnings)

    def test_checking_by_hand_on_the_screen_is_fine(self):
        for how in ("사람이 직접 화면에서 눌러 본다", "manual — tap the button on the screen"):
            with self.subTest(how=how):
                self.assertEqual(pl.check_criteria(f"  - 문구가 보인다 — 확인: {how}")[:2], ([], []))

    def test_dev_tools_in_a_non_manual_check_are_left_alone(self):
        self.assertEqual(pl.check_criteria("  - 응답이 온다 — 확인: curl 로 부른다")[1], [])


class SmallBoundaries(unittest.TestCase):
    def test_single_prompt_result_has_no_numbered_head_but_several_do(self):
        d, root = make_repo(EXAMPLE_REPO)
        self.addCleanup(d.cleanup)
        one = pl.to_text(pl.lint(GOOD, root))
        two = pl.to_text(pl.lint("프롬프트 1/2\n" + GOOD + "프롬프트 2/2\n" + GOOD, root))
        self.assertNotIn("[프롬프트", one)
        self.assertIn("[프롬프트 1/2]", two)
        self.assertIn("[프롬프트 2/2]", two)

    def test_existing_two_character_name_is_found_one_character_is_not(self):
        d, root = make_repo({"a/b.txt": "", "c.d": ""})
        self.addCleanup(d.cleanup)
        self.assertEqual(ph.existing_candidates("a/ 를 고쳐 줘", root), ["a/"])
        self.assertEqual(ph.existing_candidates("c.d 를 고쳐 줘", root), ["c.d"])
        self.assertEqual(ph.existing_candidates("/ . 를 고쳐 줘", root), [])

    def test_git_search_uses_the_documented_timeout_and_gives_up_quietly(self):
        d, root = make_repo({"a.txt": ""})
        self.addCleanup(d.cleanup)
        with mock.patch.object(pl.subprocess, "run", side_effect=subprocess.TimeoutExpired("git", 5)) as run:
            self.assertIsNone(pl._git_out(["grep", "x"], root))
            self.assertEqual(pl._unknown_apis("POST /orders", root), [])
        self.assertEqual(run.call_args.kwargs["timeout"], 5)
        self.assertEqual(pl.GIT_GREP_TIMEOUT, 5)

    def test_git_failure_codes_other_than_zero_and_one_give_up(self):
        d, root = make_repo({"a.txt": ""})
        self.addCleanup(d.cleanup)
        for code, expect in ((0, ["x"]), (1, ["x"]), (2, None), (128, None)):
            with self.subTest(code=code):
                fake = subprocess.CompletedProcess([], code, stdout=b"x\n", stderr=b"")
                with mock.patch.object(pl.subprocess, "run", return_value=fake):
                    self.assertEqual(pl._git_out(["grep", "x"], root), expect)


# ─────────────────────────────────────────────────────────────
# I. 두 번째 변이 표본에서 살아남은 곳
# ─────────────────────────────────────────────────────────────

TASK_VERB_SAMPLES = [
    "화면 만들어", "화면 만든다", "화면 추가", "화면 수정", "화면 고치자", "화면 고쳐", "화면 고쳤다", "화면 구현", "화면 작성",
    "화면 변경", "화면 바꾸자", "화면 바꿔", "화면 바꿨다", "화면 개선", "화면 리팩터", "화면 리팩토링", "화면 삭제", "화면 제거",
    "화면 옮기자", "화면 옮겨", "화면 이전", "화면 마이그레이션", "화면 적용", "화면 연동", "화면 붙여", "화면 넣어", "화면 막아",
    "화면 검토", "화면 리뷰", "화면 분석", "화면 조사", "화면 정리", "화면 해결", "화면 처리", "화면 생성", "화면 올려",
    "화면 배포", "화면 좀 봐 줘", "화면 좀 봐 주세요", "화면 띄우자", "화면 띄워", "화면 반영",
]
TASK_VERBS_EN = ["fix", "add", "implement", "update", "refactor", "write", "create", "remove", "migrate", "review", "change",
                 "make", "build", "improve", "move", "rename", "delete", "clean up", "optimize", "optimise", "speed up",
                 "support", "show", "hide", "handle", "look at", "look into", "investigate", "debug", "check", "set up",
                 "hook up", "wire up", "integrate", "replace", "redo", "tweak", "push", "deploy", "commit", "merge",
                 "release", "publish"]


class TaskVerbs(unittest.TestCase):
    def test_each_korean_verb_stem_alone_makes_the_request_a_task(self):
        self.assertEqual(len(TASK_VERB_SAMPLES) + 1, len(ph.TASK_VERBS))
        for pattern, sentence in zip(ph.TASK_VERBS, TASK_VERB_SAMPLES):
            with self.subTest(sentence=sentence):
                self.assertTrue(re.search(pattern, sentence, ph.FLAGS))
                others = [q for q in ph.TASK_VERBS if q != pattern and re.search(q, sentence, ph.FLAGS)]
                self.assertEqual(others, [], "다른 항목이 같이 걸리면 이 항목이 빠져도 모른다")
                self.assertTrue(ph.analyze_request(sentence)["is_task"])

    def test_each_english_verb_makes_the_request_a_task(self):
        for verb in TASK_VERBS_EN:
            with self.subTest(verb=verb):
                self.assertTrue(ph.analyze_request(f"{verb} the settings page")["is_task"])

    def test_a_bare_noun_phrase_is_not_a_task(self):
        for text in ("로그인 화면", "the settings page", "오늘 점심 뭐 먹지"):
            with self.subTest(text=text):
                self.assertFalse(ph.analyze_request(text)["is_task"])

    def test_ko_predicate_returns_a_real_boolean(self):
        self.assertIs(ph._ko_predicate(["fix", "it"]), False)
        self.assertIs(ph._ko_predicate(["앱이", "꺼져"]), True)
        self.assertIs(ph._ko_predicate([]), False)


class SecondSampleSurvivors(Repo):
    def test_english_constraint_with_too_little_english_is_flagged_at_exactly_two_words(self):
        table = [("의존성 금지 (no new)", False), ("의존성 금지 (no deps)", False), ("의존성 금지 (deps)", True),
                 ("의존성 금지", True), ("AGENTS.md — 의존성 금지", True), ("AGENTS.md — 의존성 금지 (no new deps)", False),
                 ("do not add dependencies 금지", False)]
        for item, flagged in table:
            with self.subTest(item=item):
                self.assertEqual(bool(pl.check_en_constraints(item, "en")), flagged)
        self.assertEqual(pl.check_en_constraints("의존성 금지", "ko"), [])

    def test_a_value_slot_makes_only_the_later_fixed_parts_tail_parts(self):
        d, root = make_repo({"docs/api.md": "POST /orders/:id/cancel\n"})
        self.addCleanup(d.cleanup)
        subprocess.run(["git", "init", "-q"], cwd=root, check=True, env=clean_env(tempfile.gettempdir()))
        subprocess.run(["git", "add", "-A"], cwd=root, check=True, env=clean_env(tempfile.gettempdir()))
        with mock.patch.dict(os.environ, clean_env(tempfile.gettempdir())):
            pl._RUN_CACHE.clear()
            self.assertEqual(pl._unknown_apis("POST /orders/:id/cancel", root), [])
            self.assertEqual(pl._unknown_apis("POST /cancel", root), ["POST /cancel"])      # 맨 앞 구간은 뒤 구간이 아니다

    def test_each_http_method_is_checked_for_unknown_addresses(self):
        d, root = make_repo({"a.txt": "x\n"})
        self.addCleanup(d.cleanup)
        env = clean_env(tempfile.gettempdir())
        subprocess.run(["git", "init", "-q"], cwd=root, check=True, env=env)
        subprocess.run(["git", "add", "-A"], cwd=root, check=True, env=env)
        with mock.patch.dict(os.environ, env):
            for method in ("GET", "POST", "PUT", "PATCH", "DELETE"):
                with self.subTest(method=method):
                    pl._RUN_CACHE.clear()
                    self.assertEqual(pl._unknown_apis(f"{method} /nothing 를 부른다", root), [f"{method} /nothing"])
            pl._RUN_CACHE.clear()
            self.assertEqual(pl._unknown_apis("HEAD /nothing 를 부른다", root), [])

    def test_pass_lines_that_continue_after_the_pass_are_not_pass_lines(self):
        for line in ("테스트를 통과한 뒤 화면이 열린다", "테스트를 통과한 다음 화면이 열린다", "테스트를 통과한 후 화면이 열린다",
                     "테스트를 통과하고 화면이 열린다", "테스트를 통과하며 화면이 열린다", "테스트를 통과하면 화면이 열린다",
                     "테스트를 통과하면서 화면이 열린다", "테스트를 통과해서 화면이 열린다", "테스트를 통과하여 화면이 열린다",
                     "빌드가 성공한 뒤 화면이 열린다", "빌드가 성공한 다음 화면이 열린다", "빌드가 성공한 후 화면이 열린다",
                     "빌드가 성공하고 화면이 열린다", "빌드가 성공하면 화면이 열린다", "빌드가 성공해서 화면이 열린다"):
            with self.subTest(line=line):
                self.assertFalse(pl.PASS_RE.search(line), line)

    def test_english_pass_followed_by_more_is_not_a_pass_line(self):
        for line in ("tests pass and the page opens", "tests pass, then the page opens", "tests pass then the page opens",
                     "tests pass before deploy", "tests pass after deploy", "tests pass while the page opens"):
            with self.subTest(line=line):
                self.assertFalse(pl.PASS_RE.search(line), line)

    def test_every_directory_word_is_stripped_to_one_name(self):
        for text in ("src folder", "src Folder", "src directory", "src Directory", "src dir", "src 폴더", "src 디렉터리", "src 디렉토리",
                     "src 폴더 전체", "src 디렉터리 아래", "src folder 전체"):
            with self.subTest(text=text):
                self.assertEqual(pl._single_name(text), "src")
        self.assertIsNone(pl._single_name("src and tests"))

    def test_check_mark_words(self):
        for mark in ("check:", "Check:", "checked:", "check by:", "checked by:", "Check With:", "check with：", "확인:", "확인 방법:", "확인방법:"):
            with self.subTest(mark=mark):
                self.assertEqual(pl._split_check(f"문구가 보인다 — {mark} 기존 테스트"), ("문구가 보인다", "기존 테스트"))

    def test_check_mark_must_follow_a_separator(self):
        for item in ("비밀번호 확인: 입력란이 비어 있다", "Health check: ok", "background check: ok"):
            with self.subTest(item=item):
                self.assertEqual(pl._split_check(item), (item, None))

    def test_a_field_that_is_only_a_template_placeholder_is_one_error_not_two(self):
        errors = self.errors({"목표": "(무엇을 하는지 한 문장)"})
        self.assertEqual(len([e for e in errors if "목표" in e]), 1)

    def test_extra_parenthesised_text_in_the_rules_field_is_not_a_leftover_placeholder(self):
        text = prompt() + "  - (검증 명령)\n"
        r = pl.lint_one(text, self.root)
        self.assertFalse(has(r["errors"], "자리표시자"), r["errors"])


REQUIRED_FIELDS = ["요청 원문", "상황", "목표", "대상", "완료 기준", "검증", "제약", "가정", "작업 규칙"]


class RequiredFields(Repo):
    def test_required_field_list_is_the_one_these_tests_expect(self):
        self.assertEqual(pl.REQUIRED, REQUIRED_FIELDS)
        self.assertEqual(pl.OPTIONAL, ["참고"])

    def test_a_missing_required_field_is_an_error_and_a_missing_optional_one_is_not(self):
        for name in REQUIRED_FIELDS:
            with self.subTest(name=name):
                r = self.lint({name: None})
                self.assertTrue(has(r["errors"], f"'{name}:' 칸이 없습니다"), r["errors"])
        self.assertEqual(self.errors({"참고": None}), [])

    def test_an_empty_required_field_is_an_error(self):
        for name in ("요청 원문", "상황", "목표", "대상", "검증", "제약", "가정"):
            with self.subTest(name=name):
                self.assertTrue(has(self.errors({name: ""}), f"'{name}:' 칸이"), name)


class QuantityIsNotUnobservable(unittest.TestCase):
    def test_quantity_words_before_isang_do_not_make_it_the_no_problem_phrase(self):
        for body in ("재고가 10 이상 없다", "재고가 10이상 없다", "두 개 이상 없다", "세 번 이상 없다", "두 명 이상 없다",
                     "두 회 이상 없다", "세 건 이상 없다", "두 곳 이상 없다"):
            with self.subTest(body=body):
                self.assertEqual(pl.check_criteria(f"  - {body} — 확인: 기존 테스트 tests/a.py")[0], [], body)

    def test_the_bare_phrase_is_still_an_error(self):
        self.assertEqual(len(pl.check_criteria("  - 이상 없다 — 확인: 기존 테스트 tests/a.py")[0]), 1)


NOTHING_BREAKS_LINES = [
    "테스트가 깨지지 않는다", "테스트가 실패하지 않는다", "린트가 에러 없이 끝난다", "빌드가 오류 없이 완료된다", "빌드가 오류 없이 실행된다",
    "검증 명령은 에러 없이 돌아간다", "테스트가 에러 없이 끝납니다", "테스트에 에러가 없다", "빌드에 오류는 없다", "테스트에 에러가 하나도 없다",
    "빌드에 오류가 없어야 한다", "린트에 오류 없음",
    "no tests fail", "no existing tests break", "no other checks fail", "tests do not fail", "tests don't break",
    "tests will not fail", "tests continue to pass", "tests keep passing", "tests keeps on passing", "tsc --noEmit passes",
]
NOTHING_BREAKS_NOT = [
    "테스트가 깨지지 않고 화면이 열린다", "테스트가 실패하지 않으면 화면이 열린다", "테스트가 깨지지 않은 뒤 화면이 열린다",
    "no tests fail and the page opens", "no tests fail, then deploy", "no tests fail while the page opens",
    "no tests fail before deploy", "no tests fail after deploy", "tests do not fail before deploy", "tests keep passing after deploy",
]


class NothingBreaksLines(unittest.TestCase):
    def test_each_form_of_nothing_breaks_is_a_pass_line(self):
        for line in NOTHING_BREAKS_LINES:
            with self.subTest(line=line):
                self.assertTrue(pl.PASS_RE.search(line), line)

    def test_the_same_forms_followed_by_something_else_are_not(self):
        for line in NOTHING_BREAKS_NOT:
            with self.subTest(line=line):
                self.assertFalse(pl.PASS_RE.search(line), line)

    def test_such_a_line_needs_no_check_mark(self):
        for line in ("테스트가 깨지지 않는다", "no existing tests break"):
            with self.subTest(line=line):
                self.assertEqual(pl.check_criteria("  - " + line)[0], [])


class PredicatePosition(unittest.TestCase):
    def test_a_weak_ending_in_the_middle_of_an_english_line_is_not_a_predicate(self):
        table = [
            ("Error 404 꺼요 happens when I log in again", "en"),         # 한글 낱말 하나, 줄 끝이 아니다
            ("Why does 꺼요 happen when I log in", "en"),
            ("Why does 앱이 꺼요 happen when I log in", "en"),            # 영어 낱말 바로 뒤의 한글 묶음
            ("앱이 꺼요 when I log in again today", "ko"),                # 줄 처음의 두 낱말 묶음
            ("The login page crashes 꺼요", "ko"),                       # 줄 끝
        ]
        for text, lang in table:
            with self.subTest(text=text):
                self.assertEqual(ph.request_lang(text), lang)

    def test_fence_lines_are_dropped_from_split_prompts(self):
        for text in ("```\n목표: a\n대상: b\n```", "~~~\n목표: a\n대상: b\n~~~", "  ```text\n목표: a\n대상: b\n  ```"):
            with self.subTest(text=text):
                self.assertEqual(pl.split_prompts(text), ["목표: a\n대상: b"])


class LastSurvivors(Repo):
    def test_adding_a_test_in_any_wording_needs_a_test_path_in_the_target(self):
        checks = ["테스트를 추가한다", "테스트 추가", "테스트를 작성한다", "테스트를 하나 작성한다", "테스트를 만들어 둔다", "테스트 하나 추가",
                  "add a test", "add tests", "add new tests", "write a new test", "write tests", "write a test"]
        for how in checks:
            with self.subTest(how=how):
                mark = "check:" if re.match(r"[a-z]", how) else "확인:"
                crit = f"검색이 빈 문자열에도 죽지 않는다 — {mark} {how}"
                r = self.lint({"완료 기준": crit, "대상": "notes/search.py"})
                self.assertTrue(has(r["warnings"], "테스트를 추가"), r["warnings"])
                self.assertEqual(r["errors"], [])

    def test_a_check_that_does_not_add_a_test_is_left_alone(self):
        for how in ("기존 테스트 tests/test_search.py", "사람이 직접 눌러 본다"):
            with self.subTest(how=how):
                r = self.lint({"완료 기준": f"검색이 빈 문자열에도 죽지 않는다 — 확인: {how}", "대상": "notes/search.py"})
                self.assertFalse(has(r["warnings"], "테스트를 추가"))

    def test_inside_is_a_real_boolean_for_paths_in_and_out_of_the_repo(self):
        self.assertIs(ph._inside(self.root, self.root / "notes" / "search.py"), True)
        self.assertIs(ph._inside(self.root, self.root / ".." / "elsewhere"), False)
        self.assertIs(ph._inside(self.root, Path("/")), False)

    def test_a_command_that_is_a_package_script_body_gets_exactly_one_warning(self):
        d, root = make_repo({"package.json": pkg(test="vitest run")})
        self.addCleanup(d.cleanup)
        warnings = pl.check_verify("vitest run", "", root)[1]
        self.assertEqual(len(warnings), 1)
        self.assertIn("npm test", warnings[0])


if __name__ == "__main__":
    unittest.main()
