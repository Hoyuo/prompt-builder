"""보강 테스트 — 검토에서 찾은 거짓 ✗, 거짓 통과, 언어 판정, 견고성·속도 결함을 고정한다.

A 거짓 ✗(불릿 칸 이름, 공백·기호 든 경로, 여러 줄 요청 원문, 네 겹 울타리), B 거짓 통과(자리표시자, 통과류 줄,
확인 표시, 출처, 대소문자, 새 파일 표시), C 요청 언어, D 견고성·속도, E 작은 것

실행: python3 -m unittest discover -s tests
"""

import io
import os
import subprocess
import sys
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.dont_write_bytecode = True

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_prompt_lint import ENV, EXAMPLE_REPO, GOOD, SKILL_DIR, make_repo  # noqa: E402
from test_english import GOOD_EN  # noqa: E402

import prompt_helper as ph  # noqa: E402
import prompt_lint as pl  # noqa: E402

TARGET = "대상: app/src/main/java/com/example/auth/LoginViewModel.kt"
TARGET_EN = "Targets: app/src/main/java/com/example/auth/LoginViewModel.kt"
KO_LINE = ("  - 잘못된 비밀번호로 로그인해도 앱이 종료되지 않는다 — 확인: 기존 테스트 "
           "app/src/test/java/com/example/auth/LoginViewModelTest.kt")
EN_LINE = ("  - Entering a wrong password keeps the app open — check: existing test "
           "app/src/test/java/com/example/auth/LoginViewModelTest.kt")
ASSUME = "가정: 재현 테스트 추가 여부는 요청에 없음 (확인 필요)"
REQUEST = "요청 원문: 비밀번호 틀리면 앱이 꺼져"


class Base(unittest.TestCase):
    files = {}

    def setUp(self):
        self.d, self.root = make_repo({**EXAMPLE_REPO, **self.files})

    def tearDown(self):
        self.d.cleanup()

    def lint(self, text):
        return pl.lint(text, self.root)

    def one(self, text):
        r = self.lint(text)
        self.assertEqual(len(r["prompts"]), 1, [p["fields"].keys() for p in r["prompts"]])
        return r["prompts"][0]

    def errors(self, text):
        return self.one(text)["errors"]

    def warnings(self, text):
        return self.one(text)["warnings"]


# ─────────────────────────────────────────────────────────────
# A. 거짓 ✗
# ─────────────────────────────────────────────────────────────

class A1BulletLabels(Base):
    def test_bullet_that_looks_like_label_is_content(self):
        cases = [
            GOOD.replace(ASSUME, "가정:\n- 목표: 로그인 화면만 본다"),
            GOOD.replace(ASSUME, "가정:\n- 대상: 로그인 화면만 본다\n- 검증: 사람이 직접 본다"),
            GOOD_EN.replace("Assumptions: none", "Assumptions:\n- Goal: only the login screen"),
            GOOD_EN.replace(EN_LINE, "  - Entering a wrong password keeps the app open — check: manual — try it\n"
                                     "- Validation: the error text is visible — check: manual"),
        ]
        for p in cases:
            with self.subTest(p=p[:60]):
                r = self.one(p)
                self.assertEqual(r["errors"], [])

    def test_whole_bulleted_prompt_still_parses(self):
        bulleted = "\n".join(("- " + l) if l and not l.startswith(" ") else l for l in GOOD.splitlines())
        r = self.one(bulleted)
        self.assertEqual(r["errors"], [])
        self.assertIn("목표", r["fields"])


class A2PathsWithOddCharacters(Base):
    files = {"My App/main.swift": "", "C++/main.cpp": "", "src/café/x.ts": "", "src/~utils/x.ts": "",
             "src/components/My Button.tsx": ""}

    def test_existing_paths_are_whole_items(self):
        for t in ["My App/main.swift", "C++/main.cpp", "src/café/x.ts", "src/~utils/x.ts",
                  "`src/components/My Button.tsx`", "My App/main.swift (로그인 화면)", "C++/main.cpp (확인 필요)"]:
            with self.subTest(t=t):
                self.assertEqual(self.errors(GOOD.replace(TARGET, "대상: " + t)), [])

    def test_new_file_with_space(self):
        self.assertEqual(self.errors(GOOD.replace(TARGET, "대상: src/components/New Button.tsx (새 파일)")), [])

    def test_missing_odd_path_still_error(self):
        self.assertTrue(self.errors(GOOD.replace(TARGET, "대상: Other App/main.swift")))

    def test_fragment_drop_only_at_cut_characters(self):
        # 있는 경로의 글자 중간에서 맞는 다른 이름(a.ts ⊂ notes/data.ts)은 조각이 아니다
        self.assertEqual(pl._path_candidates("notes/search.py 와 search.py", self.root), ["notes/search.py", "search.py"])
        self.assertTrue(pl._cut_from("App/main.swift", "My App/main.swift"))
        self.assertFalse(pl._cut_from("a.ts", "src/data.ts"))


class A3MultilineRequest(Base):
    def test_label_inside_request_is_request_text(self):
        p = GOOD.replace(REQUEST, REQUEST + "\n대상: 로그인 화면이야\n검증은 니가 알아서")
        r = self.one(p)
        self.assertEqual(r["errors"], [])
        self.assertEqual(r["fields"]["대상"], "app/src/main/java/com/example/auth/LoginViewModel.kt")
        self.assertIn("로그인 화면이야", r["fields"]["요청 원문"])

    def test_label_not_repeated_is_still_a_field(self):
        # 상황·목표 앞에 나와도 뒤에 다시 나오지 않으면 칸이다 (칸 순서만 바뀐 것)
        p = GOOD.replace(TARGET + "\n", "").replace(REQUEST, REQUEST + "\n" + TARGET)
        r = self.one(p)
        self.assertEqual(r["errors"], [])
        self.assertTrue(r["fields"]["대상"].startswith("app/"))

    def test_later_line_out_of_order_is_not_the_real_field(self):
        # 칸 순서가 바뀌어 대상이 요청 원문 바로 뒤에 왔고, 가정 아래에 "대상: …" 꼴의 글이 한 줄 더 있다.
        # 뒤의 줄은 형식의 순서(대상은 완료 기준보다 앞)에 맞지 않으므로 가정에 이어진 글이고, 앞의 것이 칸이다
        p = GOOD.replace(TARGET + "\n", "").replace(REQUEST, REQUEST + "\n" + TARGET)
        p = p.replace("\n참고:", "\n대상: 다른 화면은 보지 않음\n참고:")
        r = self.one(p)
        self.assertEqual(r["errors"], [])
        self.assertTrue(r["fields"]["대상"].startswith("app/"))
        self.assertIn("다른 화면은 보지 않음", r["fields"]["가정"])


class A4NestedFences(Base):
    def test_four_backtick_outer_fence(self):
        inner = GOOD.replace(REQUEST, REQUEST + " 로그:\n```\nFATAL EXCEPTION: main\n```")
        for fence in ("````", "~~~"):
            with self.subTest(fence=fence):
                text = ("이렇게 이해했습니다\n\n로그인 화면에서 비밀번호를 틀리면 앱이 꺼집니다.\n\n" + fence + "\n" + inner
                        + fence + "\n\n" + pl.CLOSING["ko"] + "\n")
                r = self.lint(text)
                self.assertEqual(len(r["prompts"]), 1)
                self.assertEqual(r["prompts"][0]["errors"], [])
                self.assertEqual(r["answer_warnings"], [])

    def test_unclosed_fence_in_plain_prompt(self):
        p = GOOD.replace(REQUEST, REQUEST + " 로그:\n```\nFATAL EXCEPTION: main")
        self.assertEqual(self.errors(p), [])

    def test_fence_blocks(self):
        text = "a\n````md\nx\n```\ny\n```\nz\n````\nb\n~~~\nq\n```\n~~~\n"
        self.assertEqual([b for b in pl.fenced_blocks(text)], ["x\n```\ny\n```\nz\n", "q\n```\n"])


# ─────────────────────────────────────────────────────────────
# B. 거짓 통과
# ─────────────────────────────────────────────────────────────

class B5PlaceholderNextToContent(Base):
    def test_placeholder_left_in_any_field(self):
        for old, new in [("검증: ./gradlew test", "검증: ./gradlew test (실제로 돌릴 명령)"),
                         ("버그를 고친다", "버그를 고친다 (무엇을 하는지 한 문장)"),
                         (ASSUME, ASSUME + " (요청에 없어서 정한 것 — 사용자 확인 필요)"),
                         ("다시 입력할 수 있어야 한다.", "다시 입력할 수 있어야 한다. (사용자가 쓰는 말로 — 지금 어디에서 무엇을 하면 어떻게 되는지, 어떻게 되면 되는지)"),
                         (TARGET, TARGET + " (실제로 존재하는 파일·모듈 경로)"),
                         ("참고: app/", "참고: (먼저 읽으면 좋은 코드·문서 위치) app/")]:
            with self.subTest(new=new[:40]):
                errs = self.errors(GOOD.replace(old, new))
                self.assertTrue(any("자리표시자" in e for e in errs), errs)

    def test_english_placeholder(self):
        errs = self.errors(GOOD_EN.replace("Verify: ./gradlew test", "Verify: ./gradlew test (the command to actually run)"))
        self.assertTrue(any("자리표시자" in e for e in errs), errs)

    def test_quoted_placeholder_text_is_ui_text(self):
        # 따옴표·백틱으로 인용한 화면 문구는 남은 자리표시자가 아니다 (완료 기준·제약·다른 칸 모두)
        for old, new in [(KO_LINE, "  - 화면에 '(결과 2)'라는 글자가 그대로 보인다. — 확인: 사람이 직접 — 화면을 연다"),
                         (KO_LINE, "  - 도움말에 `(확인 방법)` 문구가 보인다 — 확인: 사람이 직접 — 도움말을 연다"),
                         ("버그를 고친다", "버그를 고치고 '(무엇을 하는지 한 문장)' 문구를 지운다"),
                         ("제약: (요청·저장소 문서에 없음)", "제약: 요청 — 빈칸에 '(요청에 있던 문장 그대로)'를 보이지 않는다")]:
            with self.subTest(new=new[:40]):
                errs = self.errors(GOOD.replace(old, new))
                self.assertFalse(any("자리표시자" in e for e in errs), errs)
        errs = self.one(GOOD_EN.replace("Goal: Fix the app closing", "Goal: Remove '(how to check)' and fix the app closing"))["errors"]
        self.assertFalse(any("자리표시자" in e for e in errs), errs)

    def test_unquoted_placeholder_still_error(self):
        for old, new in [(KO_LINE, "  - 화면에 (결과 2) 글자가 보인다 — 확인: 사람이 직접 — 화면을 연다"),
                         ("제약: (요청·저장소 문서에 없음)", "제약: 요청 — (요청에 있던 문장 그대로)")]:
            with self.subTest(new=new[:40]):
                errs = self.errors(GOOD.replace(old, new))
                self.assertTrue(any("자리표시자" in e for e in errs), errs)


class B6PassLines(Base):
    def test_screen_result_mentioning_test_is_not_pass_line(self):
        for line in ["테스트 카드로 결제하면 결제 완료 화면이 뜨고 결제가 통과된다",
                     "빌드 번호가 화면에 보이고 심사를 통과한다",
                     "The test account can log in and the payment passes"]:
            with self.subTest(line=line):
                self.assertFalse(pl.PASS_RE.search(line), line)

    def test_real_pass_lines(self):
        for line in ["검증 명령이 통과한다", "./gradlew test가 통과한다", "모든 테스트가 통과한다", "테스트가 모두 통과한다",
                     "기존 테스트와 새 테스트가 통과한다", "검증 명령(./gradlew test)이 통과한다", "`pnpm test`가 통과한다",
                     "테스트가 문제없이 통과한다 (pytest)", "기존 테스트 전체(./gradlew test)가 통과한다", "테스트 코드가 통과한다",
                     "Existing tests in tests/test_search.py pass", "The full test suite (pytest) passes","pnpm lint와 pnpm typecheck가 통과한다", "CI가 통과한다",
                     "빌드가 성공한다", "CI가 초록색이다", "Tests pass", "All tests still pass", "The verify command passes",
                     "./gradlew test passes", "Build succeeds", "The test suite is green", "pytest passes"]:
            with self.subTest(line=line):
                self.assertTrue(pl.PASS_RE.search(line), line)

    def test_criterion_without_check_is_error(self):
        errs = self.errors(GOOD.replace(KO_LINE, "  - 테스트 카드로 결제하면 결제 완료 화면이 뜨고 결제가 통과된다"))
        self.assertTrue(any("확인 방법이 없습니다" in e for e in errs), errs)
        self.assertFalse(pl.PASS_RE.search("With the test card, checkout shows the success page and the payment passes"))

    def test_plural_adverbs_and_continue(self):
        for line in ["기존 테스트들이 통과한다", "테스트가 전부 다 통과한다", "테스트가 다 전부 통과한다", "테스트가 모두 다 통과한다",
                     "기존 테스트가 계속 통과한다", "기존 테스트가 여전히 그대로 통과한다",
                     "Existing tests continue to pass", "Existing tests keep passing", "Existing tests still all pass"]:
            with self.subTest(line=line):
                self.assertTrue(pl.PASS_RE.search(line), line)

    def test_negative_forms_are_pass_lines(self):
        for line in ["기존 테스트가 깨지지 않는다", "빌드가 깨지지 않는다", "테스트가 실패하지 않는다", "검증 명령이 오류 없이 끝난다",
                     "`npm run build`가 에러 없이 끝난다", "tsc --noEmit가 에러 없이 끝난다", "린트 에러가 없다",
                     "No existing tests break", "Existing tests do not fail"]:
            with self.subTest(line=line):
                self.assertTrue(pl.PASS_RE.search(line), line)
                self.assertFalse([e for e in self.errors(GOOD.replace("  - 검증 명령이 통과한다", "  - " + line))
                                  if "확인 방법이 없습니다" in e])

    def test_pass_phrase_followed_by_quote_or_noun_is_ui_criterion(self):
        # 통과류 줄은 통과·성공·부정 표현으로 끝나야 한다. 인용(다고·다는)이나 뒤 명사가 이어지면 화면 결과다
        for line in ["결제 테스트가 실패하지 않는다고 뜬다", "테스트가 실패하지 않는다고 화면에 나온다",
                     "빌드가 깨지지 않는다는 안내가 보인다", "빌드가 성공했다는 알림이 보인다", "기존 테스트가 깨지지 않는다고 보고한다",
                     "테스트가 에러 없이 끝난다고 알림이 뜬다", "테스트가 통과했다고 화면에 뜬다", "The tests pass message appears",
                     "Build succeeded banner is shown"]:
            with self.subTest(line=line):
                self.assertFalse(pl.PASS_RE.search(line), line)
                errs = self.errors(GOOD.replace("  - 검증 명령이 통과한다", "  - " + line))
                self.assertTrue(any("확인 방법이 없습니다" in e for e in errs), errs)
        for line in ["테스트가 통과함", "테스트 통과", "빌드가 성공했다", "테스트가 통과해야 한다", "테스트가 통과한다 (pytest).",
                     "pytest가 통과하는지 확인한다", "Tests pass.", "The build succeeds (./gradlew build)",
                     "`npm run build` passes without errors"]:
            with self.subTest(line=line):
                self.assertTrue(pl.PASS_RE.search(line), line)

    def test_obligation_dash_note_and_modal_forms_are_pass_lines(self):
        # HEAD가 예외로 두던 말투(해야 함, 할 것, 대시 뒤 메모, should/must/continues to)와 같은 뜻의 말투
        for line in ["테스트가 통과해야 함", "테스트가 통과할 것", "테스트가 통과해야 합니다", "테스트가 통과할 것이다",
                     "기존 테스트가 통과한다 — 새 테스트 포함", "기존 테스트가 통과한다 - 새 테스트 포함",
                     "Tests should pass", "All tests must pass", "The existing test suite continues to pass",
                     "The build should succeed", "CI must stay green", "Tests need to pass",
                     "기존 테스트가 하나도 깨지지 않는다", "CI가 초록색으로 통과한다", "검증 명령이 성공적으로 끝난다",
                     "Unit tests pass, including the new one"]:
            with self.subTest(line=line):
                self.assertTrue(pl.PASS_RE.search(line), line)
                errs = self.errors(GOOD.replace("  - 검증 명령이 통과한다", "  - " + line))
                self.assertFalse([e for e in errs if "확인 방법이 없습니다" in e], errs)

    def test_dash_note_with_check_marker_is_normal_line(self):
        body, how = pl._split_check("기존 테스트가 통과한다 — 확인: 기존 테스트 tests/test_a.py")
        self.assertEqual((body, how), ("기존 테스트가 통과한다", "기존 테스트 tests/test_a.py"))
        self.assertFalse(pl.PASS_RE.search("테스트가 통과한다 — 확인: 사람이 직접"))
        self.assertFalse(pl.PASS_RE.search("Tests pass, then the page opens"))

    def test_negative_forms_that_continue_are_not_pass_lines(self):
        for line in ["테스트가 깨지지 않고 화면이 열린다", "빌드가 실패하지 않으면 화면이 열린다", "결제가 실패하지 않는다",
                     "화면에 에러가 없다", "No errors break the page", "tests do not fail and the page opens"]:
            with self.subTest(line=line):
                self.assertFalse(pl.PASS_RE.search(line), line)


class B7CheckMarkPosition(Base):
    def test_ui_labels_are_not_check_marks(self):
        for line in ["  - 비밀번호 확인: 두 칸이 다르면 경고가 뜬다"]:
            errs = self.errors(GOOD.replace(KO_LINE, line))
            self.assertTrue(any("확인 방법이 없습니다" in e for e in errs), errs)
        for line in ["  - Password check: a warning shows when the two fields differ",
                     "  - Health check: the status page shows OK"]:
            with self.subTest(line=line):
                errs = self.one(GOOD_EN.replace(EN_LINE, line))["errors"]
                self.assertTrue(any("확인 방법이 없습니다" in e for e in errs), errs)

    def test_last_marker_after_separator_splits(self):
        body, how = pl._split_check("비밀번호 확인: 두 칸이 다르면 경고가 뜬다 — 확인: 사람이 직접 — 다르게 넣어 본다")
        self.assertEqual(body, "비밀번호 확인: 두 칸이 다르면 경고가 뜬다")
        self.assertEqual(how, "사람이 직접 — 다르게 넣어 본다")
        self.assertEqual(self.errors(GOOD.replace(KO_LINE, "  - 비밀번호 확인 칸이 보인다 (확인: 사람이 직접 — 가입 화면)")), [])

    def test_marker_after_word_message_offers_dash(self):
        # 낱말 바로 뒤의 '확인:'이 있으면 줄 끝에 표시를 하나 더 붙이라고 하지 않고, 그 앞에 '—'를 넣으라고 한다
        for line, mark in [("  - 저장 버튼이 보인다 확인: 사람이 직접 긴 글을 넣는다", "확인:"),
                           ("  - 저장 버튼이 보인다 **확인:** 사람이 직접", "확인:")]:
            with self.subTest(line=line):
                errs = [e for e in self.errors(GOOD.replace(KO_LINE, line)) if "확인 방법이 없습니다" in e]
                self.assertEqual(len(errs), 1, errs)
                self.assertIn(f"'{mark}' 앞에 '—'", errs[0])
                self.assertIn("화면 이름", errs[0])
        errs = [e for e in self.one(GOOD_EN.replace(EN_LINE, "  - The save button shows up check: manual"))["errors"]
                if "확인 방법이 없습니다" in e]
        self.assertEqual(len(errs), 1, errs)
        self.assertIn("'check:' 앞에 '—'", errs[0])
        errs = [e for e in self.errors(GOOD.replace(KO_LINE, "  - 저장 버튼이 보인다")) if "확인 방법이 없습니다" in e]
        self.assertNotIn("앞에 '—'", errs[0])

    def test_marker_after_any_separator(self):
        # 낱말 바로 뒤만 아니면 확인 표시다 (강조 표시 *, _ 는 걷어 내고 본다)
        body = "  - 잘못된 비밀번호에도 앱이 꺼지지 않는다"
        for sep in [" — **확인:** 사람이 직접", " / 확인: 사람이 직접", " ― 확인: 사람이 직접", " ‒ 확인: 사람이 직접",
                    " · 확인: 사람이 직접", " | 확인: 사람이 직접", " [확인: 사람이 직접]", " => 확인: 사람이 직접",
                    " ⇒ 확인: 사람이 직접", " ~ 확인: 사람이 직접", "\t확인: 사람이 직접", " ― 확인：사람이 직접",
                    " — *확인*: 사람이 직접", " — __확인__: 사람이 직접", ": 확인: 사람이 직접"]:
            with self.subTest(sep=sep):
                self.assertEqual(self.errors(GOOD.replace(KO_LINE, body + sep)), [])
                self.assertEqual(pl._split_check(body.strip(" -") + sep)[0], "잘못된 비밀번호에도 앱이 꺼지지 않는다")
        for sep in [" / check: manual — open the login screen", " — **check:** manual — open the login screen"]:
            with self.subTest(sep=sep):
                self.assertEqual(self.one(GOOD_EN.replace(EN_LINE, "  - Entering a wrong password keeps the app open" + sep))["errors"], [])


class B8Source(Base):
    files = {".github/workflows/ci.yml": "steps:\n  - run: ./gradlew lint\n"}

    def verify_warnings(self, v):
        return [w for w in self.warnings(GOOD.replace("검증: ./gradlew test", "검증: " + v)) if w.startswith("검증")]

    def test_exact_source_ok(self):
        self.assertEqual(self.verify_warnings("./gradlew lint (출처: .github/workflows/ci.yml)"), [])

    def test_basename_elsewhere_names_real_path(self):
        w = self.verify_warnings("./gradlew lint (출처: nowhere/ci.yml)")
        self.assertTrue(w and ".github/workflows/ci.yml" in w[0], w)

    def test_command_on_token_boundary(self):
        self.assertTrue(self.verify_warnings("./gradlew li (출처: .github/workflows/ci.yml)"))

    def test_symlink_outside_repo(self):
        import tempfile
        with tempfile.TemporaryDirectory() as outside:
            Path(outside, "ci.yml").write_text("run: ./gradlew detekt\n", encoding="utf-8")
            os.symlink(str(Path(outside, "ci.yml")), str(self.root / "linked.yml"))
            self.assertTrue(self.verify_warnings("./gradlew detekt (출처: linked.yml)"))


class B9Case(Base):
    def test_wrong_case_is_error_with_real_spelling(self):
        errs = self.errors(GOOD.replace("LoginViewModel.kt", "LOGINVIEWMODEL.KT", 1))
        self.assertTrue(errs and any("LoginViewModel.kt" in e for e in errs), errs)

    def test_real_case_helper(self):
        self.assertEqual(ph.real_case(self.root, "app/src/main/java/com/example/auth/loginviewmodel.kt"),
                         "app/src/main/java/com/example/auth/LoginViewModel.kt")
        self.assertEqual(ph.real_case(self.root, "notes/search.py"), "notes/search.py")
        self.assertIsNone(ph.real_case(self.root, "notes/nope.py"))


class B10NewFileMarkDash(Base):
    def test_dash_followed_by_words_is_not_mark(self):
        self.assertIsNone(pl.NEW_FILE_MARK.search("notes/missing.py — 새 파일을 만들지 않는다"))
        self.assertIsNone(pl.NEW_FILE_MARK.search("notes/missing.py — new files are not allowed"))
        self.assertTrue(pl.NEW_FILE_MARK.search("notes/missing.py — 새 파일"))
        errs = self.errors(GOOD.replace(TARGET, "대상: notes/missing.py — 새 파일을 만들지 않는다"))
        self.assertTrue(any("notes/missing.py" in e for e in errs), errs)


# ─────────────────────────────────────────────────────────────
# C. 요청 언어
# ─────────────────────────────────────────────────────────────

class CRequestLanguage(unittest.TestCase):
    def test_english_with_korean_names(self):
        for t in ["The 마이페이지 button doesn't work", "the 이미지 upload is slow",
                  "Please fix the 메시지 list, it shows nothing", "the 검색어 field loses focus",
                  "the 보관함 tab crashes when I open it", "the 공지 banner overlaps the header",
                  "the 장바구니 page is broken", "Add a share button to the 메모 screen", "Open the 마이페이지"]:
            with self.subTest(t=t):
                self.assertEqual(ph.request_lang(t), "en")

    def test_korean_with_pasted_english(self):
        for t in ["TypeError: Cannot read properties of undefined (reading 'map') 에러 뜸",
                  "Uncaught TypeError: x is not a function 이거 왜그럼", "Build failed with exit code 1 빌드 안됨",
                  "npm ERR! code ERESOLVE 설치 안 됨", "TypeError: x is undefined 이거 뭐야", "login is broken 고쳐줘",
                  "이거 고쳐줘 TypeError: x is not a function", "Add to cart 버튼이 안 눌려",
                  "Something went wrong 이라고 나와", "고쳐줘 TypeError: x is not a function",
                  "PR 올려줘 drag and drop", "why is the build so slow? 빌드 느림", "login 하면 앱이 튕김"]:
            with self.subTest(t=t):
                self.assertEqual(ph.request_lang(t), "ko")

    def test_weak_run_inside_english_sentence_is_a_name(self):
        # 줄 끝이 아닌 약한 끝 묶음은 바로 앞이 영어 낱말이면 영어 문장 속 이름이다
        self.assertEqual(ph.request_lang("the page says 데이터 없음 even though there's data"), "en")
        self.assertEqual(ph.request_lang("이거 뭐야 TypeError: x is undefined"), "ko")


# ─────────────────────────────────────────────────────────────
# D. 견고성·속도
# ─────────────────────────────────────────────────────────────

class D11Crash(Base):
    def test_lint_guard_exit_3(self):
        orig = pl.lint
        pl.lint = lambda *a, **k: 1 / 0
        try:
            out = io.StringIO()
            with redirect_stdout(out):
                code = pl.main(["prompt_lint.py", "--root", str(self.root), GOOD])
        finally:
            pl.lint = orig
        self.assertEqual(code, 3)
        self.assertIn("SKILL.md", out.getvalue())
        self.assertEqual(len(out.getvalue().strip().splitlines()), 1)

    def test_helper_guard_exit_3(self):
        orig = ph.scan
        ph.scan = lambda *a, **k: 1 / 0
        try:
            out = io.StringIO()
            with redirect_stdout(out):
                code = ph.main(["prompt_helper.py", "scan", "--root", str(self.root), "로그인 고쳐 줘"])
        finally:
            ph.scan = orig
        self.assertEqual(code, 3)
        self.assertIn("SKILL.md", out.getvalue())

    def test_long_source_does_not_crash(self):
        text = "목표: 검색 고침\n대상: notes/search.py\n검증: pytest (출처: " + "a" * 300 + ")\n"
        p = subprocess.run([sys.executable, str(SKILL_DIR / "prompt_lint.py"), "--root", str(self.root)],
                           input=text, capture_output=True, text=True, env=ENV, timeout=60)
        self.assertIn(p.returncode, (0, 1), p.stdout + p.stderr)
        self.assertNotIn("Traceback", p.stderr)


class D12SplitSpeed(unittest.TestCase):
    def test_many_lines_linear(self):
        text = GOOD + "목표: x\n" * 3000
        t = time.time()
        blocks = pl.split_prompts(text)
        self.assertLess(time.time() - t, 1.0)
        self.assertEqual(len(blocks), 2)


class D13ApiBatch(Base):
    def test_git_called_at_most_twice(self):
        calls = []

        def fake(args, root):
            calls.append(args)
            return []
        orig = pl._git_out
        pl._git_out = fake
        try:
            apis = "\n".join(f"  - POST /api/thing{i} 요청이 간다 — 확인: 사람이 직접 — 본다" for i in range(30))
            r = self.one(GOOD.replace(KO_LINE, KO_LINE + "\n" + apis))
        finally:
            pl._git_out = orig
        self.assertLessEqual(len([c for c in calls if c[0] == "grep"]), 1)
        self.assertLessEqual(len([c for c in calls if c[0] == "ls-files"]), 1)
        grep = [c for c in calls if c[0] == "grep"][0]
        self.assertLessEqual(grep.count("-e"), 20)
        self.assertEqual(len([w for w in r["warnings"] if "찾을 수 없는 주소" in w]), 20)


# ─────────────────────────────────────────────────────────────
# E. 작은 것
# ─────────────────────────────────────────────────────────────

class E14DangerUiPhrases(unittest.TestCase):
    def test_ui_phrases(self):
        for t in ["add drag and drop to the list", "drag-and-drop 정렬 추가해 줘", "fix the drop-down menu",
                  "make the drop zone bigger", "drop shadow 좀 넣어 줘"]:
            with self.subTest(t=t):
                self.assertNotIn("drop", [x.lower() for x in ph.analyze_request(t)["danger"]])

    def test_real_drop(self):
        for t in ["drop table users", "users 테이블 drop해줘"]:
            with self.subTest(t=t):
                self.assertIn("drop", [x.lower() for x in ph.analyze_request(t)["danger"]])


class E15UnittestDetection(unittest.TestCase):
    def cmds(self, files):
        d, root = make_repo(files)
        with d:
            return [c["cmd"] for c in ph.detect_verify_commands(root)]

    def test_unittest_project(self):
        self.assertEqual(self.cmds({"tests/test_a.py": "import unittest\n"}), ["python3 -m unittest discover -s tests"])

    def test_pytest_without_config(self):
        self.assertEqual(self.cmds({"tests/test_a.py": "import pytest\n"}), ["pytest"])
        self.assertEqual(self.cmds({"tests/test_a.py": "def test_a():\n    pass\n", "tests/conftest.py": ""}), ["pytest"])

    def test_this_repo(self):
        root = Path(__file__).resolve().parent.parent
        self.assertIn("python3 -m unittest discover -s tests", [c["cmd"] for c in ph.detect_verify_commands(root)])


class E16Rules(unittest.TestCase):
    def test_curly_quotes_and_middle_dots(self):
        rules = [r.replace("'", "’").replace("·", "・") for r in ph.WORK_RULES]
        self.assertEqual(pl.check_rules("\n".join("  - " + r for r in rules)), [])
        rules = [r.replace("'확인'", "‘확인’").replace("·", "•") for r in ph.WORK_RULES]
        self.assertEqual(pl.check_rules("\n".join("  - " + r for r in rules)), [])

    def test_message_shows_full_missing_line(self):
        out = pl.check_rules("\n".join("  - " + r for r in ph.WORK_RULES[1:]))
        self.assertTrue(out and ph.WORK_RULES[0] in out[0], out)


class E17Cleanups(unittest.TestCase):
    def test_project_dirs_shared(self):
        self.assertIs(pl._project_dirs, ph.project_dirs)

    def test_norm_cmd(self):
        self.assertEqual(pl._norm_cmd("bun test"), "bun test")
        self.assertEqual(pl._norm_cmd("pnpm --filter web run test"), "pnpm test")

    def test_comments(self):
        src = (SKILL_DIR / "prompt_helper.py").read_text(encoding="utf-8")
        self.assertNotIn("SKILL.md 4단계의 위험 작업 목록", src)
        src = (SKILL_DIR / "prompt_lint.py").read_text(encoding="utf-8")
        self.assertNotIn("SKILL.md 규칙 2의 자리표시자", src)
        self.assertNotIn('out[:1] == ["bun"]', src)

    def test_norm_cmd_keeps_run_without_script(self):
        self.assertEqual(pl._norm_cmd("npm run"), "npm run")
        self.assertEqual(pl._norm_cmd("pnpm --filter web run"), "pnpm run")
        self.assertEqual(pl._norm_cmd("yarn run build"), "yarn build")

    def test_bare_filenames_has_no_dead_entry(self):
        # gradlew는 BARE_FILENAMES에 넣고 곧바로 빼던 죽은 항목이었다
        self.assertNotIn("gradlew", ph.BARE_FILENAMES)
        self.assertEqual(set(ph._BARE_LOWER), {n.lower() for n in ph.BARE_FILENAMES})
        self.assertEqual(ph.bare_file_candidates("gradlew 고쳐 줘", Path(".")), [])

    def test_process_talk_with_bwatda(self):
        for line in ["점검해 봤어요", "점검해봤습니다", "점검해 봤는데 괜찮아요"]:
            with self.subTest(line=line):
                self.assertTrue(pl.PROCESS_RE.search(line), line)

    def test_test_add_forms(self):
        for line in ["— check: writing tests for the empty list", "— check: adding a test", "— check: write a new test",
                     "— check: add tests"]:
            with self.subTest(line=line):
                self.assertTrue(pl.TEST_ADD_RE.search(line), line)


class E18LongExtensions(Base):
    """FILE_EXTS의 긴 확장자(gradle, graphql, properties, svelte)도 백틱 없이 경로로 알아본다"""
    LONG = sorted(e for e in ph.FILE_EXTS if len(e) > 5)
    files = {f"app/build.{e}": "" for e in sorted(ph.FILE_EXTS)}

    def test_there_are_long_extensions(self):
        self.assertTrue(self.LONG)

    def test_helper_finds_bare_name_with_long_extension(self):
        for ext in sorted(ph.FILE_EXTS):
            for text in (f"build.{ext} 고쳐 줘", f"build.{ext}을 고쳐줘", f"fix build.{ext}"):
                with self.subTest(text=text):
                    got = [(m["mention"], m["exists"]) for m in ph.check_paths(text, self.root)]
                    self.assertIn((f"build.{ext}", True), got)

    def test_missing_name_with_long_extension_is_a_path(self):
        for ext in self.LONG:
            with self.subTest(ext=ext):
                self.assertEqual(ph.hangul_candidates(f"nofile.{ext}를 고쳐 줘", self.root, include_missing=True),
                                 [f"nofile.{ext}"])
                self.assertEqual([(m["mention"], m["exists"]) for m in ph.check_paths(f"nofile.{ext} 고쳐 줘", self.root)],
                                 [(f"nofile.{ext}", False)])

    def test_lint_target_agrees_with_helper(self):
        for ext in self.LONG:
            with self.subTest(ext=ext):
                errs = self.errors(GOOD.replace(TARGET, f"대상: build.{ext}"))
                self.assertFalse(any("경로가 없습니다" in e for e in errs), errs)
                errs = self.errors(GOOD.replace(TARGET, f"대상: nofile.{ext}"))
                self.assertFalse(any("경로가 없습니다" in e for e in errs), errs)
                self.assertTrue(any(f"nofile.{ext}" in e for e in errs), errs)

    def test_code_identifiers_stay_out(self):
        for name in ("response.headers", "user.properties2", "obj.method", "config.settings"):
            with self.subTest(name=name):
                self.assertEqual(ph.check_paths(f"{name} 고쳐 줘", self.root), [])
                self.assertEqual(ph.hangul_candidates(f"{name}를 고쳐 줘", self.root, include_missing=True), [])



class F19DecomposedHangulOnDisk(unittest.TestCase):
    """리눅스는 파일 이름을 바이트 그대로 견준다. 디스크에 풀어 쓴(NFD) 한글 이름이 있어도 조합형으로 쓴 경로를 찾아야 한다
    (CI의 ubuntu에서 test_nfd_hangul_file_name이 실패해서 넣음 — macOS는 두 꼴을 같은 이름으로 본다)"""

    def setUp(self):
        import unicodedata
        d, self.root = make_repo({unicodedata.normalize("NFD", "문서/설치.md"): "x", "notes/search.py": ""})
        self.addCleanup(d.cleanup)

    def test_disk_path_finds_the_composed_spelling(self):
        found = ph._disk_path(self.root, "문서/설치.md")
        self.assertIsNotNone(found)
        self.assertTrue(found.is_file())

    def test_disk_path_is_exact_about_case_and_missing_names(self):
        self.assertIsNone(ph._disk_path(self.root, "Notes/search.py"))
        self.assertIsNone(ph._disk_path(self.root, "문서/없음.md"))
        self.assertIsNone(ph._disk_path(self.root, "notes/../notes/search.py"))
        self.assertIsNone(ph._disk_path(self.root, ""))

    def test_check_paths_reports_the_mention_itself(self):
        rows = ph.check_paths("문서/설치.md 고쳐 줘", self.root)
        self.assertEqual([(m["mention"], m["exists"], m["found"]) for m in rows], [("문서/설치.md", True, ["문서/설치.md"])])


class G20InventedExampleInSituation(Base):
    """상황에 사용자가 말하지 않은 날짜·금액 예를 지어 넣으면 △ (평가에서 '3월에 주문한 것이 2월로 보인다'가 나옴)"""

    SIT = "상황: 로그인 화면에서 비밀번호를 틀리게 넣으면 앱이 꺼진다. 틀려도 앱이 꺼지지 않고 다시 입력할 수 있어야 한다."

    def made_up(self, text):
        return [w for w in self.warnings(text) if "없는 예입니다" in w or "not in" in w]

    def with_situation(self, sit, request=None):
        text = GOOD.replace(self.SIT, "상황: " + sit)
        if request is not None:
            text = text.replace("요청 원문: 비밀번호 틀리면 앱이 꺼져", "요청 원문: " + request)
        return text

    def test_months_warn_once_with_the_tokens(self):
        got = self.made_up(self.with_situation("3월에 주문한 것이 2월로 보인다", "날짜가 이상하게 보여"))
        self.assertEqual(len(got), 1, got)
        self.assertIn("'3월'", got[0])
        self.assertIn("'2월'", got[0])

    def test_amounts_warn_unless_the_request_has_them(self):
        sit = "목록에 12,000원이 1,200원으로 보인다"
        self.assertEqual(len(self.made_up(self.with_situation(sit, "금액이 이상하게 보여"))), 1)
        self.assertEqual(self.made_up(self.with_situation(sit, "금액이 이상하게 보여 / 12000원 넣었는데 1,200원으로 나와요")), [])

    def test_at_most_three_are_listed(self):
        got = self.made_up(self.with_situation("1월 2월 3월 4월 5월이 보인다", "날짜가 이상해"))
        self.assertEqual(len(got), 1)
        self.assertNotIn("'4월'", got[0])

    def test_small_counts_and_quoted_labels_do_not_warn(self):
        self.assertEqual(self.made_up(self.with_situation("물건이 1개일 때 2번 눌러도 3명에게 보인다", "이상해")), [])
        self.assertEqual(self.made_up(self.with_situation("화면에 '3월 정산'이라는 이름이 보인다", "이상해")), [])
        self.assertEqual(self.made_up(self.with_situation("작업에 2시간이 걸린다", "이상해")), [])

    def test_english_months_and_dollars_warn(self):
        sit = "On the login screen, entering a wrong password closes the app. It should stay open so the user can try again."
        for ex in ("an order from March 3 shows", "a $5 charge shows", "a total of 40% shows"):
            with self.subTest(ex=ex):
                got = [w for w in self.one(GOOD_EN.replace(sit, sit + " For example " + ex + "."))["warnings"] if "not in" in w or "없는 예" in w]
                self.assertEqual(len(got), 1, got)
                self.assertIn("Situation", got[0])

    def test_good_prompts_stay_clean(self):
        for text in (GOOD, GOOD_EN):
            r = self.one(text)
            self.assertEqual((r["errors"], r["warnings"]), ([], []))


class G21ManualCheckReadsCode(Base):
    """'사람이 직접' 확인에 코드 읽기를 쓰면 개발 도구와 같은 △"""

    def dev_warn(self, how, en=False):
        if en:
            r = self.one(GOOD_EN.replace(EN_LINE, f"  - Entering a wrong password keeps the app open — check: manual — {how}"))
        else:
            r = self.one(GOOD.replace(KO_LINE, f"  - 잘못된 비밀번호로 로그인해도 앱이 종료되지 않는다 — 확인: 사람이 직접 — {how}"))
        return [w for w in r["warnings"] if "개발 도구" in w]

    def test_code_reading_phrasings_warn(self):
        for how in ("고친 코드를 본다", "바뀐 코드를 확인한다", "코드를 읽는다", "코드를 살펴본다", "소스를 본다", "코드를 봄"):
            with self.subTest(how=how):
                self.assertEqual(len(self.dev_warn(how)), 1)

    def test_english_code_reading_warns(self):
        for how in ("look at the code", "review the diff", "inspect the source", "check the code"):
            with self.subTest(how=how):
                self.assertEqual(len(self.dev_warn(how, en=True)), 1)

    def test_screen_check_does_not_warn(self):
        self.assertEqual(self.dev_warn("긴 글을 넣고 메모 쓰기 화면을 열어 본다"), [])
        self.assertEqual(self.dev_warn("open the notes screen and type a long text", en=True), [])



class G22NoNarrationReminder(Base):
    """점검이 통과했을 때의 끝 안내: 답 앞에 붙이지 말아야 할 말의 예를 답의 언어로 든다
    (영어 답 앞에 "The lint passed. Let me review the situation field …"가 붙은 일이 있었다)"""

    def test_korean_prompt_gets_korean_examples(self):
        out = pl.to_text(pl.lint(GOOD, self.root))
        self.assertIn("'경고에 따라 …하겠습니다'", out)
        self.assertNotIn("The lint passed", out)
        self.assertIn("점검이 통과했다는 말", out)

    def test_english_prompt_gets_english_examples(self):
        out = pl.to_text(pl.lint(GOOD_EN, self.root))
        self.assertIn("'The lint passed'", out)
        self.assertIn("'Let me review …'", out)
        self.assertIn("첫 줄은 'Here's what I understood'", out)


if __name__ == "__main__":
    unittest.main()
