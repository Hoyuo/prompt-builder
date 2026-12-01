#!/usr/bin/env python3
"""prompt-builder 결과물 점검기 (lint)

에이전트가 만든 실행용 프롬프트를 사용자에게 보여 주기 전에 점검한다.
결과물은 "요청 원문:", "목표:"처럼 칸이 정해져 있으므로 칸 단위로 확인한다(형식은 SKILL.md 4단계).

원칙: ✗(오류)는 고칠 방법이 분명한 것만 낸다. 애매한 것은 △(경고)로 낸다.
     에이전트가 ✗를 없애려고 멀쩡한 내용을 망가뜨리거나 (확인 필요)를 남발하지 않게 하려는 것이다.

  ✗ 오류
    - 필수 칸(요청 원문·상황·목표·대상·완료 기준·검증·제약·가정·작업 규칙)이 없거나 비었거나
      템플릿 자리표시자가 남음 (참고 칸 포함, 실제 내용 옆에 남은 것도)
    - 제약에 SKILL.md의 자리표시자("(요청에 있던 문장 그대로)" 등)가 그대로 남음
    - 대상에 경로가 하나도 없음, 또는 저장소에 없는 경로에 (확인 필요)·(새 파일) 표시가 없음
    - 완료 기준 줄에 '— 확인: …'이 없거나 비었음 ("검증 명령이 통과한다"류 줄은 예외)
    - 완료 기준 줄에 SKILL.md 형식의 자리표시자("(사용자가 보게 될 결과)" 등)가 남음
    - 완료 기준(확인 앞부분)에 확인할 수 없는 표현("잘 동작", "정상적으로", "문제없이", "이상 없이", "올바르게")
    - 작업 규칙이 SKILL.md 형식의 여섯 문장과 다름 (빠지거나 바뀐 줄. 줄을 더한 것은 괜찮음)
  △ 경고
    - 검증 명령이 저장소에서 찾은 후보에 없음 (출처를 붙이면 사라짐)
    - 완료 기준의 약한 표현("제대로", "완벽", "적절", "안정적" 등), 완료 기준이 명령 통과뿐임
    - 상황에 코드 표기(백틱, 경로, 파일 이름, camelCase, snake_case, 호출 표기)
    - 제약의 '요청 —' 항목이 요청 원문에서 찾을 수 없는 말
    - 모호한 표현, 제약에 출처 없음, 위험 작업 표현(키워드 기준, 작업 규칙 칸 제외), 목표가 김, 칸 이름 변형

사용법 (프롬프트는 stdin heredoc으로)
  python3 prompt_lint.py [--root 저장소경로] [--json] <<'PROMPT_BUILDER_EOF'
  목표: ...
  PROMPT_BUILDER_EOF

여러 프롬프트("프롬프트 1/3" 등)를 한 번에 넣으면 머리줄이나 "요청 원문:"마다 나눠 각각 점검한다.
종료 코드: 0 오류 없음(경고만 있을 수 있음), 1 오류 있음, 2 입력 오류,
          3 점검하지 못함(점검기 내부 오류, 또는 SKILL.md와 버전이 다름 — SKILL.md 4단계 '내보내기 전 점검'의 목록으로 직접 확인).
          버전은 prompt_helper.SKILL_VERSION을 환경 변수 PROMPT_BUILDER_SKILL_VERSION과 견준다 (값이 없으면 보지 않는다).
          이 파일의 SKILL_VERSION이 같은 폴더 prompt_helper.py의 것과 달라도 3으로 끝낸다

사용자에게 보낼 질문을 점검하려면 --question (stdin에 질문 글. 저장소는 보지 않고 △만 낸다)
  △ 질문이 3개 이상, 코드 표기, 개발 용어, 보기가 없음
"""

import json
import os
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import prompt_helper as ph  # noqa: E402

# ─────────────────────────────────────────────────────────────
# 조정 가능한 설정
# ─────────────────────────────────────────────────────────────

# SKILL.md·prompt_helper.py와 짝 버전. 같은 폴더의 prompt_helper.SKILL_VERSION과 다르면 점검하지 않고 3으로 끝낸다.
# SKILL.md는 0열에 "SKILL_VERSION = 버전" 줄이 그대로 든 설치본만 고르므로 이 줄의 모양을 바꾸지 않는다
SKILL_VERSION = 2

REQUIRED = ["요청 원문", "상황", "목표", "대상", "완료 기준", "검증", "제약", "가정", "작업 규칙"]
OPTIONAL = ["참고"]

# 칸 이름 변형 → 표준 이름. 모델은 "완료기준", "검증 방법"처럼 조금씩 바꿔 쓴다
LABEL_VARIANTS = {
    "요청 원문": r"요청\s*원문|원\s*요청|요청(?:\s*내용)?",
    "상황": r"상황|배경|이해한\s*내용",
    "목표": r"목표",
    "대상": r"대상(?:\s*파일)?",
    "완료 기준": r"완료\s*기준|완료\s*조건",
    "검증": r"검증(?:\s*방법|\s*명령)?",
    "제약": r"제약(?:\s*(?:사항|조건))?",
    "가정": r"가정(?:\s*사항)?",
    "참고": r"참고(?:\s*자료)?",
    "작업 규칙": r"작업\s*규칙|실행\s*규칙",
}
# 영어 형식의 칸 이름 (SKILL.md '영어 요청일 때'). 표준 이름 → 그 변형
LABELS_EN = {
    "요청 원문": "Original request", "상황": "Situation", "목표": "Goal", "대상": "Targets",
    "완료 기준": "Done when", "검증": "Verify", "제약": "Constraints", "가정": "Assumptions",
    "참고": "References", "작업 규칙": "Work rules",
}
LABEL_VARIANTS_EN = {
    "요청 원문": r"original\s+request|original\s+ask",
    "상황": r"situation|context|background",
    "목표": r"goal|objective",
    "대상": r"targets?|target\s+files?|files\s+to\s+change",
    "완료 기준": r"done\s+when|done\s+criteria|acceptance\s+criteria|definition\s+of\s+done",
    "검증": r"verify|verification|verify\s+command|validation",
    "제약": r"constraints?",
    "가정": r"assumptions?",
    "참고": r"references?",
    "작업 규칙": r"work(ing)?\s+rules|rules\s+of\s+work",
}
# 영어 변형을 더한 표 (영어 프롬프트에서만 쓴다 — 한국어 프롬프트 안의 "Request: POST /api/login" 같은 줄이 칸이 되지 않게)
LABEL_VARIANTS_ALL = {_k: LABEL_VARIANTS[_k] + "|(?i:" + _v + ")" for _k, _v in LABEL_VARIANTS_EN.items()}

UNVERIFIED_MARK = re.compile(r"\(\s*(확인\s*필요|(?i:needs?\s+check(ing)?|unverified|to\s+be\s+confirmed))\s*\)")
NEW_FILE_MARK = re.compile(r"\(\s*(새\s*(파일|폴더)|새로\s*만듦|새로\s*만들|신규(\s*(파일|폴더))?|(?i:new(\s+(file|folder))?))\s*\)"
                           r"|[—\-]\s*(새\s*(파일|폴더)|(?i:new\s+(file|folder)))(?![A-Za-z가-힣])")   # "— 새 파일을 만들지 않는다"는 표시가 아니다
SOURCE_RE = re.compile(r"(?:출처|(?i:source))\s*[:：]\s*`?([^\s)`,]+)`?")
# 머리줄은 들여쓰지 않은 줄이고, "프롬프트 n/m" 뒤에는 꾸밈(콜론·대시·괄호)만 올 수 있다 (뒤에 문장이 이어지면 본문)
PROMPT_HEADER_RE = re.compile(
    r"^(?:#+\s*\**\s*\[?|\**\s*\[)(?:프롬프트|[Pp]rompt)\s*\d+\s*/\s*\d+\s*\]?\**.*$"      # '## 프롬프트 1/2', '[Prompt 1/2] 제목'
    r"|^\**\s*(?:프롬프트|[Pp]rompt)\s*\d+\s*/\s*\d+\s*\]?\**(\s*[:：—\-.(\[].*)?\s*$")
NONE_MARK = re.compile(r"^\s*\(?\s*(없음|해당\s*없음|요청[^)]{0,300}없음)[^)]{0,300}\)?\s*$"
                       r"|^\s*(?i:none|n/a|not\s+applicable)\s*\.?\s*$|^\s*\(\s*(?i:none)(?![A-Za-z])[^)]{0,300}\)\s*$")   # 길이를 묶어 되짚기가 길어지지 않게
SOURCE_MARK = re.compile(r"(\.md|\.ya?ml|\.json|README|AGENTS|CONTRIBUTING|요청|사용자|문서|CI|설정)\s*[—:\-]"
                         r"|(?<![A-Za-z\-])(?i:request|user|docs?|config)\s*[—:]"
                         r"|(출처|(?i:source))\s*[:：]|\(\s*(요청(\s*원문)?|(?i:request))\s*\)")

# 완료 기준 — ✗: 확인할 방법이 없는 것이 분명한 표현
UNOBSERVABLE_STRONG = [
    r"잘\s*(동작|작동|된다|됨|돌아)", r"(?<!비)정상\s*(적으로|동작|작동)",
    r"문제\s*(없이|없음|없다|없는)(?!\s*(이|가|으로|로)?\s*(출력|표시|나온|나와|뜬|뜨))",
    r"이상\s*(없이|없음|없다)", r"올바르게\s*(동작|작동|처리|된다)",
    # 영어
    ph.L + r"(works?|working)\s+(correctly|properly|fine|as\s+expected|as\s+intended)" + ph.R,
    ph.L + r"without\s+(any\s+)?(problems|issues)" + ph.R + r"(?!\s+(message|shown|displayed|label|banner))",
]
# 완료 기준 — △: 맥락에 따라 괜찮을 수도 있는 표현
UNOBSERVABLE_WEAK = [
    r"제대로", r"깔끔", r"완벽", r"적절", r"원활", r"안정적", r"효율적", r"향상",
    r"개선\s*(된다|됨)", r"좋아(진다|짐)", r"버그가\s*(수정|해결)\s*(된다|됨)",
    # 영어
    ph.L + r"(properly|correctly|cleanly?|perfect(ly)?|appropriate(ly)?|smooth(ly)?|stabl[ey]|efficient(ly)?|"
           r"improved?|better|normally|without\s+(any\s+)?errors|(bug|issue)\s+is\s+(fixed|resolved))" + ph.R,
]

# 대상 칸에서 경로로 인정하는 확장자 (그 밖의 "a.b"는 코드 식별자로 본다)
FILE_EXTS = ph.FILE_EXTS

# 실행 위치만 바꾸는 옵션 (명령 비교에서 무시)
LOCATION_OPTS = {"--filter", "-F", "-C", "--dir", "--prefix", "--cwd", "--workspace", "-w"}
JS_RUNNERS = {"npm", "pnpm", "yarn", "bun"}

MAX_GOAL_LEN = 200
MAX_TARGETS = 3

# SKILL.md 4단계 '제약' 설명의 자리표시자. 제약에 글자 그대로 남아 있으면 ✗ (예시 문구를 그대로 베낀 것)
CONSTRAINT_PLACEHOLDERS = ("(그 문서에 적힌 규칙)", "(요청에 있던 문장 그대로)",
                           "(the rule written in that doc)", "(the exact sentence from the request)")

# SKILL.md 4단계 형식·설명의 완료 기준 자리표시자. 완료 기준 줄에 들어 있으면 ✗
CRITERIA_PLACEHOLDERS = ("(사용자가 보게 될 결과)", "(이 기준을 무엇으로 확인하는지)", "(결과 2)", "(확인 방법)",
                         "(테스트 파일 경로)", "(검증 명령)", "(어디에서 무엇을 해 보면 되는지)",
                         "(what the user will see)", "(how this criterion is checked)", "(result 2)", "(how to check)",
                         "(test file path)", "(verify command)", "(where to do what)")

# 완료 기준 줄의 확인 방법 표시 ("… — 확인: 기존 테스트 tests/test_a.py"). 둘레의 강조 표시(**확인:**, *확인*:)는 표시에 넣는다.
# 낱말(글자·숫자·한글) 바로 뒤(사이에 띄어쓰기만 있어도)에 오면 표시가 아니다 ("비밀번호 확인:", "Health check:"는 화면 이름).
# 그 밖의 구분 기호(— / | · [ => ~ 탭 등) 뒤나 항목 첫머리면 표시다
CHECK_MARK_RE = re.compile(r"[*_]*(?:확인\s*(방법)?|(?<![A-Za-z])(?i:check(ed)?(\s+(by|with))?))[*_]*\s*[:：][*_]*")
CHECK_MARK_AFTER_WORD_RE = re.compile(r"[^\W_][ \u00a0]*$")
# "명령이 통과한다"류 — 다른 것을 망가뜨리지 않았다는 줄. 확인 표시가 없어도 되지만 이것만으로는 부족하다
QUANTITY_ABOVE_RE = re.compile(r"(\d|[개번명회건곳])\s*이상")   # "두 개 이상 없다"의 이상은 수량이다
# 통과류 줄: 통과하는 것이 검증 명령·테스트·빌드·린트·타입 검사 자체여야 한다 ("결제가 통과된다"는 화면 결과).
# 그 낱말이나 명령(백틱, ./·/가 든 경로, 알려진 도구) 바로 뒤에 조사 하나와 짧은 부사 하나까지만 올 수 있다.
# "통과하고 …", "통과한 뒤 …"처럼 뒤에 다른 서술이 이어지면 아니다 (뒤의 괄호 설명은 괜찮다)
_PASS_KEY = (r"(검증\s*명령|테스트|빌드|린트|타입\s*검사|" + ph.L + r"(CI|typecheck|type-check|lint|tests?|builds?|"
             r"test\s+suite|checks|verify\s+command|command)" + ph.R + r")")
_PASS_CMD = (r"(`[^`\n]+`|[A-Za-z0-9_\-.]*[./][A-Za-z0-9_\-./:]*[A-Za-z0-9_]|" + ph.L + r"(pytest|jest|vitest|tsc|eslint|"
             r"mypy|ruff|clippy|gradlew|mvn|flutter\s+(test|analyze)|dart\s+(test|analyze)|go\s+(test|vet)|"
             r"cargo\s+(test|clippy|build))" + ph.R + r")")
_PASS_ADV_KO = (r"(모두|전부|다|모두\s*다|다시|계속|여전히|그대로|무사히|함께|역시|문제\s*없이|에러\s*없이|오류\s*없이|잘|정상적으로|"
                r"하나도|전혀|초록색으로|녹색으로)")
# 주어: 낱말·명령 (+ 명령 옵션 "tsc --noEmit", 복수 "들", "코드"·"스위트" 등, 괄호 설명)
_PASS_SUBJ = (r"(" + _PASS_KEY + "|" + _PASS_CMD + r"(\s+--?[A-Za-z][A-Za-z0-9_\-=.]*)*)\s*(들)?"
              r"(\s*(코드|스위트|케이스|전체|전부))?(\s*\([^)\n]*\))?")
# 깨지지 않는다류: 뒤에 다른 서술이 이어지면("깨지지 않고 …", "실패하지 않으면 …") 아니다
_PASS_NOT_KO = r"(?!고|으면|으며|으면서|아서|아야|은\s*(뒤|다음|후))"
# 통과류 줄은 통과·성공·부정 표현으로 끝나야 한다. 뒤에는 그 말의 끝(한다, 함, 했다, 해야 함, 할 것, 하는지 확인한다 …),
# 괄호 설명, 대시 뒤 메모, 문장 부호만 올 수 있다.
# "통과했다고 화면에 뜬다", "성공했다는 알림", "The tests pass message appears"는 화면 결과다
# 끝의 괄호 설명, 대시 뒤 메모("— 새 테스트 포함"), 영어 ", including …"은 괜찮다. 메모에 확인 표시가 있으면 보통 기준 줄이다
_PASS_NOTE = (r"(\s*([—–]|\s-\s|,\s*(including|incl\.)(?![A-Za-z]))"
              r"(?![^\n]*(확인\s*(방법)?|(?<![A-Za-z])(?i:check(ed)?))\s*[*_]*\s*[:：])[^\n]*)?")
_PASS_END = r"\s*(\([^)\n]*\))?" + _PASS_NOTE + r"\s*[.!。…~]*\s*$"
_PASS_END_KO = (r"([가-힣]*는지\s*확인[가-힣]*"          # "통과하는지 확인한다"
                r"|[가-힣]*(?<![고는며면서라지데을를이가의에])(\s+(한다|합니다|함|해요|된다|됩니다|것|것이다|것입니다|것임))?)"
                + _PASS_END)
_PASS_END_EN = (r"(\s+(again|now|locally|cleanly|successfully|on\s+CI|without\s+(any\s+)?errors?|with\s+no\s+errors?))*"
                + _PASS_END)
PASS_RE = re.compile(
    _PASS_SUBJ + r"\s*(이|가|은|는|도|을|를|에|까지)?\s*(" + _PASS_ADV_KO + r"\s*){0,3}"
    r"(통과(?!하고|하며|하면|하면서|해서|하여|한\s*(뒤|다음|후))|성공(?!하고|하면|해서|한\s*(뒤|다음|후))|초록|녹색|그린"
    r"|(깨지지|실패하지)\s*않" + _PASS_NOT_KO + r"|((에러|오류)\s*없이|성공적으로)\s*(끝나|끝난|끝납|돈다|돌아|실행된|완료)"
    r"|(에러|오류)(가|는)?\s*(하나도\s*)?없(다|음|습니다|어야))" + _PASS_END_KO +
    r"|" + _PASS_SUBJ + r"\s+((all|still|both|now|again|successfully|cleanly|should|must|will|shall|needs?\s+to|continues?\s+to|keeps?(\s+on)?)\s+){0,3}"
    r"(pass(es|ing)?|succeed(s|ed)?|(is|are|stays?|turns?)\s+green|(do|does|will)\s*(not|n't)\s+(fail|break))(?![A-Za-z])"
    + _PASS_END_EN +
    r"|(?<![A-Za-z])no\s+((existing|other|current)\s+)?" + _PASS_KEY + r"\s+(fail|break)s?(?![A-Za-z])" + _PASS_END_EN, re.I)
# 확인에 "테스트를 추가"라고 썼으면 대상에 테스트 파일이 있어야 한다 (어디에 넣을지 정해 두게)
TEST_ADD_RE = re.compile(r"확인\s*(방법)?\s*[:：][^\n]*테스트를?\s*(하나\s*)?(추가|작성|만들)"
                         r"|(?i:check)\s*[:：][^\n]*(?i:(add|adding|write|writing)\s+(a\s+|new\s+)*tests?)(?![A-Za-z])")
# "사람이 직접" 확인 (영어 형식은 "manual —")
MANUAL_RE = re.compile(r"사람이\s*직접|(?i:manual(ly)?|by\s+hand)(?![A-Za-z])")
TEST_DIRS = {"test", "tests", "spec", "specs", "__tests__", "e2e", "cypress"}
TEST_NAME_RE = re.compile(r"^test_|\.(test|spec|cy)\.|[_\-]test\.|(Test|Tests|Spec)\.[A-Za-z0-9]+$")


def _has_test_path(target):
    """대상에 테스트 파일이 있는지: 폴더 구간이 test류이거나 파일 이름이 테스트 꼴"""
    for tok in re.findall(r"[^\s,()`]+", target):
        parts = LINE_TAIL_RE.sub("", tok).split("/")
        if any(d.lower() in TEST_DIRS for d in parts[:-1]) or TEST_NAME_RE.search(parts[-1]):
            return True
    return False
# "사람이 직접" 확인은 사용자가 화면에서 할 수 있는 일이어야 한다 — 개발 도구를 쓰게 하면 △
DEV_TOOL_RE = re.compile(r"개발자\s*도구|네트워크\s*탭|devtools|network\s*tab|curl|(코드|소스)(을|를)?\s*열어|소스\s*파일|"
                         r"파일을\s*열어[^\n]*(코드|함수|선언|변수)|open\s+the\s+(code|source)|read\s+the\s+code|"
                         r"(코드|소스)(을|를)?\s*(보|본|봄|봅|읽|확인|살펴)|(고친|바뀐|수정한|변경한)\s*(코드|소스)|"
                         r"(look\s+at|review|inspect|check)\s+(the\s+)?(code|diff|source)", re.I)

# 상황 칸에 사용자가 말하지 않은 예(날짜·금액)를 지어 넣은 것. "1개"·"2번" 같은 작은 수는 조건 설명이라 보지 않는다
_MONTHS = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
SPECIFIC_RE = re.compile(
    r"(?<![A-Za-z0-9.,])\d[\d,]*(?:\.\d+)?\s*(?:월|일|년|원|달러|시(?!간)|분(?![기량명야리석류위모노배할])|초|%|퍼센트)"
    r"|\$\s?\d[\d,]*(?:\.\d+)?"
    r"|(?<![A-Za-z])" + _MONTHS + r"\.?\s+\d{1,4}(?:st|nd|rd|th)?(?!\d)")


def _specifics(text):
    """날짜·금액 꼴 낱말을 {정규화한 꼴: 적힌 그대로} (공백·천 단위 쉼표 없이, 영문은 소문자)"""
    return {re.sub(r"[\s,]", "", m.group(0)).lower(): m.group(0).strip() for m in SPECIFIC_RE.finditer(text)}

# 상황 칸의 코드 표기 (상황은 사용자가 쓰는 말로 쓴다). 따옴표 안 화면 문구는 빼고 본다.
# 한글도 \w에 들므로 영문·숫자로만 본다 ("대문자/소문자", "검색(" 같은 말이 걸리지 않게)
SITUATION_CODE_PATTERNS = [
    r"(?<![A-Za-z0-9_\-./])[A-Za-z0-9_\-]+/[A-Za-z0-9_\-./]+",                       # 경로
    r"(?<![A-Za-z0-9_\-./])[A-Za-z0-9_\-]+\.(?:" + "|".join(sorted(ph.FILE_EXTS)) + r")(?![A-Za-z0-9_])",  # 파일 이름
    r"(?<![A-Za-z0-9_])[a-z]+[A-Z][A-Za-z0-9]*",                                     # camelCase
    r"(?<![A-Za-z0-9_])[a-z]+_[a-z0-9_]+",                                           # snake_case
    r"(?<![A-Za-z0-9_])[A-Za-z_][A-Za-z0-9_]*\(",                                    # 호출 표기
]

# 제약의 '요청 —' 항목: 낱말의 앞 2글자가 요청 원문에 있는 비율이 이보다 낮으면 △
REQUEST_WORD_MIN_RATIO = 1 / 3

# 가정이 이보다 많으면 △ — 사용자가 원하는 결과를 대신 정한 것이 많다는 신호
MAX_ASSUMPTIONS = 3

# 목표·완료 기준·가정·상황의 API 주소. 저장소 추적 파일 어디에도 없으면 △ (지어낸 주소 방지)
API_RE = re.compile(r"(GET|POST|PUT|PATCH|DELETE)\s+(/[A-Za-z0-9_\-/{}:.]+)")   # 영문만 — 뒤에 붙은 조사는 뺀다
GIT_GREP_TIMEOUT = 5
MAX_API_CHECKS = 20              # 한 프롬프트에서 점검하는 주소 수 (git은 주소 수와 관계없이 grep 한 번, ls-files 한 번)
ROUTE_DIRS = ("pages/", "app/", "routes/", "src/pages/", "src/app/", "src/routes/")   # 파일 경로가 주소가 되는 폴더

# 상황 칸의 개발 용어 (상황은 화면에서 보이는 일로 쓴다). 영문은 낱말 경계, 한글은 부분 일치
TECH_TERMS = [
    ph.L + r"API" + ph.R, r"호출", r"함수", r"컴포넌트", r"렌더링", r"엔드포인트", r"쿼리", r"파라미터",
    r"병렬", r"순차", r"리팩터링", r"리팩토링", r"변수", r"예외", r"타입", r"콜백", r"비동기",
    # 영어
] + [ph.L + w + ph.R for w in (                 # 영어 — 낱말마다 따로 잡아 모두 알린다
    r"functions?", r"components?", r"render(s|ed|ing)?", r"endpoints?", r"quer(y|ies)", r"param(eter)?s?",
    r"callbacks?", r"async(hronous)?", r"variables?", r"exceptions?", r"refactor(ing)?", r"props?", r"hooks?",
    r"router", r"routing", r"handlers?", r"state\s+variables?")]
# null·undefined는 화면에 그대로 보이는 증상일 수 있어("the title shows undefined") 개발 용어로 치지 않는다

# 요청에 없는 서버 연결 — 사용자가 말하지 않은 서버·백엔드·API를 상황·목표·완료 기준·가정이 끌어들이면 △
SERVER_TERM_RE = re.compile(r"서버|백엔드|" + ph.L + r"(API|servers?|backend|back-end)" + ph.R, re.I)

# 사용자에게 보낼 질문의 개발 용어 (--question). 상황 칸의 개발 용어에 질문에서 자주 나오는 말을 더한다
QUESTION_TERMS = TECH_TERMS + [r"프런트엔드", r"프론트엔드", r"백엔드", r"호스팅", r"의존성", r"스키마", r"플랫폼",
] + [ph.L + w + ph.R for w in (r"front-?end", r"back-?end", r"hosting", r"dependenc(y|ies)", r"schema",
                                    r"platform", r"database", r"DB")]
# 사용자가 모를 기술 서비스·도구 이름 (질문의 보기나 답에 나오면 △). 사용자는 "어디에 올리는지"를 이 이름으로 고를 수 없다
SERVICE_TERMS = [ph.L + w + ph.R for w in (
    r"Vercel", r"Netlify", r"AWS", r"S3", r"CloudFront", r"GCP", r"Azure", r"Firebase", r"Heroku", r"Cloudflare",
    r"Supabase", r"GitHub\s+Pages", r"Docker", r"Kubernetes", r"k8s", r"nginx", r"PostgreSQL", r"Postgres", r"MySQL",
    r"Redis", r"MongoDB", r"HTML", r"CSS", r"JS", r"JSON", r"SSR", r"SPA", r"CDN", r"CI/CD")] + [
    r"정적\s*파일", r"서버리스", r"빌드(?!하면|해도)"]
QUESTION_TERMS = QUESTION_TERMS + SERVICE_TERMS
MAX_QUESTIONS = 2
QUESTION_LAST_OK = ("→ 점검 끝. 답은 첫 줄에 '{ask}'를 쓰고 그다음에 이 질문과 보기만 쓰세요. "
                    "그 앞뒤에 저장소를 살펴본 이야기나 묻는 이유를 쓰지 않습니다")
QUESTION_LAST_WARN = ("→ △를 읽고 맞으면 질문을 고치세요(다시 점검하지 않습니다). 답은 첫 줄에 '{ask}'를 쓰고 "
                      "그다음에 질문과 보기만 쓰세요. 그 앞뒤에 저장소를 살펴본 이야기, 묻는 이유, 점검 결과나 고친 이야기를 쓰지 않습니다")
# 답의 첫 줄 문구 (SKILL.md 3·5단계, 영어는 '영어 요청일 때')
PHRASES = {"ko": {"ask": "먼저 여쭤볼게요", "understood": "이렇게 이해했습니다", "unverified": "확인하지 못한 것"},
           "en": {"ask": "Quick question first", "understood": "Here's what I understood", "unverified": "Couldn't verify"}}

# 항목 전체가 이름 하나인지 볼 때 떼는 꼬리 ("src 폴더", "tests 디렉터리 전체")
DIR_SUFFIX_RE = re.compile(r"\s*(폴더|디렉터리|디렉토리|(?i:folder|directory|dir))(\s*(전체|아래))?\s*$")
SINGLE_NAME_RE = re.compile(r"[\w.\-]+(?:/[\w.\-]+)*/?")

# ─────────────────────────────────────────────────────────────
# 파싱
# ─────────────────────────────────────────────────────────────

_NAMES = list(LABEL_VARIANTS.keys())


def _label_re(table):
    alt = "|".join(f"(?P<g{i}>{table[n]})" for i, n in enumerate(_NAMES))
    # 들여쓰지 않은 줄만 칸으로 본다 ("  - 대상: ..."처럼 가정 안의 불릿은 칸이 아님)
    return re.compile(r"^(?:[-*]\s*|#{1,4}\s*)?\**(?:" + alt + r")\**\s*(?:[:：]\s*\**|$)\s*(?P<val>.*)$")


LABEL_RES = {"ko": _label_re(LABEL_VARIANTS), "en": _label_re(LABEL_VARIANTS_ALL)}
LABEL_RE = LABEL_RES["ko"]
CANONICAL_RE = re.compile(r"^(?:[-*]\s*)?(요청 원문|상황|목표|대상|완료 기준|검증|제약|가정|참고|작업 규칙|"
                          + "|".join(LABELS_EN.values()) + r")\s*[:：]")
CANONICAL_EN_RE = re.compile(r"^(?:[-*]\s*)?\**(" + "|".join(LABELS_EN.values()) + r")\**\s*[:：]")
CANONICAL_KO_RE = re.compile(r"^(?:[-*]\s*)?\**(요청 원문|상황|목표|대상|완료 기준|검증|제약|가정|참고|작업 규칙)\**\s*[:：]")


def _label(line, lang="ko"):
    """(칸 이름, 값, 원문, 불릿 여부) 또는 None. 영어 칸 이름 변형은 lang이 'en'일 때만 인식한다"""
    m = LABEL_RES[lang].match(line)
    if not m:
        return None
    for i, name in enumerate(_NAMES):
        if m.group(f"g{i}"):
            return name, m.group("val").strip().strip("*").strip(), line.strip(), bool(re.match(r"[-*]\s", line))
    return None


# 이만큼 칸이 모인 뒤에 나온 '요청 원문'(또는 다시 나온 '목표')만 새 프롬프트의 시작으로 본다
# (본문 중간의 '## 목표' 같은 줄이 프롬프트를 쪼개지 않게)
SPLIT_MIN_FIELDS = 4


def _line_labels(lines, lang):
    """줄마다 _label 결과(칸이 아니면 None). 두 규칙으로 칸이 아닌 줄을 거른다.
    - 첫 칸 줄이 불릿이 아니면, 불릿 줄("가정:" 아래 "- 목표: 로그인 화면만 본다")은 같은 칸 이름이 불릿 없이
      나오는 한 칸이 아니다(프롬프트를 나누는 곳도 아니다 — split_prompts). 프롬프트 전체를 불릿으로 쓴 경우는 불릿 줄이 칸이다
    - 요청 원문은 사용자의 말이다. 요청 원문 뒤, 상황·목표가 나오기 전에 나온 칸 이름이 같은 프롬프트 뒤쪽에 제자리로
      다시 나오면 그 줄은 요청 원문의 일부다 ("요청 원문: 앱이 꺼져\\n대상: 로그인 화면이야").
      제자리란 형식의 순서로 더 뒤인 칸을 지나지 않고 닿는 곳이다. 가정 아래에 다시 나온 "대상: …"처럼 순서에
      맞지 않는 줄은 그 칸에 이어진 글이므로, 이때는 앞에 나온 것이 칸이다(칸 순서만 바뀐 프롬프트)
    같은 프롬프트의 끝은 머리줄('프롬프트 2/3')이나 다음 '요청 원문' 줄이다"""
    labs = [_label(l, lang) for l in lines]
    if _plain_style(labs):
        plain = {x[0] for x in labs if x and not x[3]}
        labs = [None if x and x[3] and x[0] in plain else x for x in labs]
    order = {n: k for k, n in enumerate(_NAMES)}   # _NAMES는 형식의 칸 순서다
    later, ahead = set(), [None] * len(labs)       # 뒤에서부터: 같은 프롬프트 안에서 이 줄 뒤에 제자리로 나오는 칸 이름
    for i in range(len(labs) - 1, -1, -1):
        ahead[i] = later
        if PROMPT_HEADER_RE.match(lines[i]):
            later = set()
        elif labs[i]:
            name = labs[i][0]
            later = set() if name == "요청 원문" else {n for n in later if order[n] >= order[name]} | {name}
    in_request = False
    for i, x in enumerate(labs):
        if PROMPT_HEADER_RE.match(lines[i]):
            in_request = False
        elif not x:
            continue
        elif x[0] == "요청 원문":
            in_request = True
        elif x[0] in ("상황", "목표"):           # 요청 원문이 끝나는 곳 (다음 프롬프트가 요청 원문을 빠뜨렸을 수도 있어 늘 칸이다)
            in_request = False
        elif in_request and x[0] in ahead[i]:
            labs[i] = None
    return labs


def _plain_style(labs):
    """첫 칸 줄이 불릿이 아닌지 (불릿 줄은 칸 안의 목록이다)"""
    first = next((x for x in labs if x), None)
    return bool(first) and not first[3]


def _is_fence_line(line):
    s = line.strip()
    return s.startswith("```") or s.startswith("~~~")


def split_prompts(text, lang=None):
    """프롬프트를 나눈다. '프롬프트 1/3' 머리줄은 무조건 나누는 곳이고, 그 밖에는 형식의 첫 칸인
    '요청 원문'이 칸 SPLIT_MIN_FIELDS개가 모인 뒤 다시 나오면 나눈다. 모델이 '요청 원문'을 빠뜨린
    경우를 위해, 이미 나온 '목표'부터 칸이 SPLIT_MIN_FIELDS개 이상 모인 뒤 '목표'가 다시 나와도 나눈다.
    코드 블록 표시(```, ~~~)는 무시. 줄마다 칸 이름은 한 번만 보고, 모인 칸은 집합으로 이어 센다"""
    lines = [l for l in (text or "").splitlines() if not _is_fence_line(l)]
    lang = lang or prompt_lang(text or "")
    labs = _line_labels(lines, lang)
    plain = _plain_style(labs)
    blocks = []
    cur, names, goal_names, labeled = [], set(), None, False

    def close():
        if labeled:
            blocks.append(cur)
    for line, lab in zip(lines, labs):
        if PROMPT_HEADER_RE.match(line):          # "프롬프트 2/3 — 화면" 머리줄은 무조건 나누는 곳
            close()
            cur, names, goal_names, labeled = [], set(), None, False
            continue
        if lab and lab[0] in ("요청 원문", "목표") and not (plain and lab[3]):
            if lab[0] == "목표":
                seen = goal_names or set()
            else:
                seen = names if "요청 원문" in names else set()   # 칸 순서가 바뀐 것이지 새 프롬프트가 아니다
            if len(seen) >= SPLIT_MIN_FIELDS:
                close()
                cur, names, goal_names, labeled = [], set(), None, False
        cur.append(line)
        if lab:
            labeled = True
            names.add(lab[0])
            if lab[0] == "목표" and goal_names is None:
                goal_names = set()
            if goal_names is not None:
                goal_names.add(lab[0])
    close()
    return ["\n".join(b) for b in blocks]


def parse(prompt, lang=None):
    """({칸 이름: 값}, [표준과 다르게 쓴 칸 이름 원문])

    이미 나온 칸 이름이 다시 나오면 앞 칸에 이어지는 내용으로 본다(가정 안의 "- 검증: ..." 등).
    """
    fields, variants, current = {}, [], None
    lang = lang or prompt_lang(prompt)
    lines = prompt.splitlines()
    for line, lab in zip(lines, _line_labels(lines, lang)):
        if lab:
            name, val, raw, bulleted = lab
            if name in fields:
                lab = None                      # 이미 나온 칸 이름 → 앞 칸에 이어지는 내용
        if lab:
            current = name
            fields[current] = val
            if not CANONICAL_RE.match(raw.replace("**", "")):
                variants.append((current, raw))
        elif current and line.strip():
            fields[current] = (fields[current] + "\n" + line.strip()).strip()
    return fields, variants


def prompt_lang(prompt):
    """프롬프트의 형식 언어. 표준 칸 이름(Goal:, 목표: …)을 세어 영어가 더 많으면 'en'.
    표준 이름이 하나도 없으면 영어 변형(Acceptance criteria: 등)이 한국어 칸보다 많을 때 'en'"""
    lines = [l.strip() for l in (prompt or "").splitlines()]
    en = sum(1 for l in lines if CANONICAL_EN_RE.match(l))
    ko = sum(1 for l in lines if CANONICAL_KO_RE.match(l))
    if en or ko:
        return "en" if en > ko else "ko"
    en_var = sum(1 for l in lines if re.match(r"^(?:[-*]\s*|#{1,4}\s*)?\**[A-Za-z]", l) and _label(l, "en"))
    ko_var = sum(1 for l in lines if _label(l, "ko"))
    return "en" if en_var > ko_var else "ko"


def text_lang(text):
    """글의 언어: 한글이 한 글자라도 있으면 'ko' (질문 점검용)"""
    return "ko" if re.search(r"[가-힣]", text or "") else "en"


def _disp(name, lang):
    """칸 이름을 프롬프트 언어로"""
    return LABELS_EN[name] if lang == "en" else name


def _items(value):
    """쉼표·줄·목록 항목으로 나눈다"""
    out = []
    for line in value.splitlines():
        line = re.sub(r"^\s*[-*•]\s*|^\s*\d+[.)]\s*", "", line).strip()
        # 괄호·따옴표 안의 쉼표에서는 나누지 않는다 ("Code review, PR review")
        masked = re.sub(r"\"[^\"]*\"|(?<![A-Za-z])'(?:[^'\n]|(?<=[A-Za-z])'(?=[A-Za-z]))*'(?![A-Za-z])|“[^”]*”|\([^)]*\)", lambda m: m.group(0).replace(",", "\0"), line)
        out += [p.replace("\0", ",").strip() for p in masked.split(",") if p.strip()]
    return out


# 작업 규칙 문장은 자리표시자가 아니므로 그 앞부분의 괄호만 쓴다
TEMPLATE_PLACEHOLDER_TEXTS = [m.group(0)
                              for t in (ph.TEMPLATE.split("작업 규칙:")[0], ph.TEMPLATE_EN.split("Work rules:")[0])
                              for m in re.finditer(r"\([^)\n]*\)", t)]
TEMPLATE_PLACEHOLDERS = [re.escape(p) for p in TEMPLATE_PLACEHOLDER_TEXTS]


def _is_placeholder(value):
    v = value.strip()
    return any(re.fullmatch(p, v) for p in TEMPLATE_PLACEHOLDERS)


# 따옴표로 묶인 말. 영어 낱말 안의 아포스트로피(don't, user's)는 따옴표가 아니다
QUOTE_RE = r"(?<![A-Za-z])'(?:[^'\n]|(?<=[A-Za-z])'(?=[A-Za-z]))*'(?![A-Za-z])|\"[^\"]*\"|`[^`]*`|‘[^’]*’|“[^”]*”|「[^」]*」"


def _strip_quotes(text):
    """인용한 화면 문구·코드는 표현 검사에서 뺀다"""
    return re.sub(QUOTE_RE, " ", text)


# ─────────────────────────────────────────────────────────────
# 대상
# ─────────────────────────────────────────────────────────────


EMPTY_CALL_RE = re.compile(r"[A-Za-z0-9_.\-]+\(\)")
# 이름(설명) 또는 (설명). 설명 안의 괄호는 한 겹까지
PAREN_RE = re.compile(r"(?P<name>[A-Za-z0-9_.\-/\[\]@$]*)\((?P<inner>(?:[^()]|\([^()]*\))*)\)")
LINE_TAIL_RE = re.compile(r":\d+(-\d+)?$|#L\d+(-L?\d+)?$")
GLOB_RE = re.compile(r"(?<![^\s`,()])[^\s`,()]*[*?][^\s`,()]*")


def _split_globs(item):
    """(glob 표기를 뺀 항목, glob 목록). src/**/*.ts, tests/test_*.py 같은 것"""
    globs = []

    def take(m):
        tok = m.group(0).rstrip(".")
        if re.fullmatch(r"[\w\-./*?\[\]]+", tok) and ("*" in tok or "." in tok or "/" in tok):
            globs.append(tok)
            return " "
        return m.group(0)
    return GLOB_RE.sub(take, ph.drop_long_words(item)), globs


def _glob_regex(pattern):
    """glob → 정규식. **/는 폴더 0개 이상, *·?는 슬래시를 넘지 않는다"""
    out, i = "", 0
    pattern = pattern[2:] if pattern.startswith("./") else pattern
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out += "(?:.*/)?"
            i += 3
        elif pattern.startswith("**", i):
            out += ".*"
            i += 2
        elif pattern[i] == "*":
            out += "[^/]*"
            i += 1
        elif pattern[i] == "?":
            out += "[^/]"
            i += 1
        else:
            out += re.escape(pattern[i])
            i += 1
    return re.compile(out + r"\Z")


def _glob_hit(pattern, root):
    """저장소에서 glob에 맞는 파일·폴더가 하나라도 있는지(node_modules 등은 건너뜀). 첫 일치에서 멈춘다"""
    try:
        rx = _glob_regex(pattern)
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in ph.SKIP_DIRS]
            base = Path(dirpath).relative_to(root).as_posix()
            for name in filenames + dirnames:
                if rx.match(name if base == "." else f"{base}/{name}"):
                    return True
    except (OSError, ValueError, re.error):
        return False
    return False


def _inner_paths(inner, root):
    """괄호 안 설명에서 경로로 볼 것만: 파일 이름으로 끝나는 슬래시 경로이거나 저장소에 실제로 있는 이름"""
    keep = []
    for c in ph._candidates(inner, root) + (ph.existing_candidates(inner, root) if root else []):
        ext = c.rsplit(".", 1)[-1].lower() if "." in Path(c).name else ""
        try:
            there = bool(root) and (root / c).exists()
        except OSError:
            there = False
        if there or ("/" in c and (ext in FILE_EXTS or c.endswith("/"))):
            keep.append(c)
    return " ".join(keep)


def _strip_parens(text, root, inner_out=None):
    """괄호 설명과 호출 표기를 경로 후보에서 뺀다. 괄호 안에서도 경로 모양이거나 저장소에 있는 것은 남긴다
    (inner_out이 있으면 그렇게 남긴 것을 거기에 모은다).
    app/(shop)/cart처럼 구간 전체가 괄호인 라우트 그룹은 경로의 일부라 그대로 둔다"""
    text = EMPTY_CALL_RE.sub(lambda m: m.group(0) if "/" in m.group(0) else " ", text)   # res.json()

    def one(m):
        name, inner = m.group("name"), m.group("inner")
        if name.endswith("/") and text[m.end():m.end() + 1] == "/":
            return m.group(0)
        if name.endswith("]") and "/" not in name:
            name = ""                                 # [검색](notes/search.py) 같은 마크다운 링크
        elif name and "/" not in name:
            ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
            if not (ext in FILE_EXTS and re.search(r"\s|[가-힣]", inner)):
                return " "                            # login(), res.json(a,b)
        kept = _inner_paths(inner, root)
        if inner_out is not None:
            inner_out.extend(kept.split())
        return f" {name} {kept} "
    return PAREN_RE.sub(one, text)


def _path_candidates(item, root=None, inner_out=None):
    """대상 항목에서 경로만 고른다. 'LoginService.login()' 같은 코드 식별자는 뺀다.
    root가 주어지면 한글 경로·확장자 없는 파일(Dockerfile 등)도 저장소에 있으면 포함한다"""
    out = []
    item = ph.drop_long_words(item)
    clean = UNVERIFIED_MARK.sub(" ", NEW_FILE_MARK.sub(" ", item))
    clean = _strip_parens(clean, root, inner_out)              # 괄호 설명·호출 표기(process.env, res.json())는 경로가 아니다
    for c in ph._candidates(clean, root):
        ext = c.rsplit(".", 1)[-1].lower() if "." in Path(c).name else ""
        if "/" in c or ext in FILE_EXTS:
            out.append(c)
    out += [b for b in ph.bare_file_candidates(clean, root) if b not in out] if root else []
    if root:
        out += [h for h in ph.hangul_candidates(clean, root, include_missing=True) if h not in out]
        out += [e for e in ph.existing_candidates(clean, root) if e not in out]
        name = _single_name(item)
        if name and name not in out:
            try:
                here = (root / name).exists()
            except OSError:
                here = False
            # 항목 전체가 이름 하나일 때만: 있으면 경로, 없어도 점 파일(.env)이나 (새 파일) 표시가 있으면 경로
            if here or name.startswith(".") or NEW_FILE_MARK.search(item):
                out.append(name)
    out = [LINE_TAIL_RE.sub("", c) for c in out]     # notes/search.py:12, a.py#L3-L9
    out = list(dict.fromkeys(c for c in out if c))
    out = [c for c in out if not any(o != c and o.startswith(c) and c.endswith("/") for o in out)]
    if root:                                         # 있는 경로를 공백·+·~·비ASCII 글자에서 잘라 낸 조각은 뺀다
        there = [c for c in out if _exists(root / c)]
        out = [c for c in out if not any(o != c and _cut_from(c, o) for o in there)]
    return out


def _cut_from(frag, path):
    """frag가 path 안에서 경로 정규식이 끊기는 글자(공백, +, ~, é 등) 바로 옆에 있는지 — 그 글자에서 잘린 조각이다"""
    i = path.find(frag)
    while i != -1:
        edges = path[i - 1:i] + path[i + len(frag):i + len(frag) + 1]
        if any(not re.match(r"[A-Za-z0-9_\-./]", ch) for ch in edges):
            return True
        i = path.find(frag, i + 1)
    return False


def _exists(p):
    try:
        return p.exists()
    except (OSError, ValueError):
        return False


def _norm_rel(rel):
    """ph.real_case와 견줄 수 있게: NFC, './'와 빈 구간·끝 슬래시를 뺀 경로"""
    return unicodedata.normalize("NFC", "/".join(s for s in rel.split("/") if s not in ("", ".")))


def _whole_item(item, root):
    """(경로, 뗀 괄호 설명 목록) — 항목 전체가 경로 하나일 때. 아니면 (None, []).
    표시·띄어 쓴 꼬리 괄호 설명·백틱을 뗀 항목이 저장소에 있으면 그것이 경로다
    ("My App/main.swift", "C++/main.cpp" — 조각으로 나누지 않는다).
    (새 파일) 표시가 있으면 파일 이름으로 끝나는 항목 전체가 새 경로다"""
    rest, notes = UNVERIFIED_MARK.sub(" ", NEW_FILE_MARK.sub(" ", item)).strip(), []
    m = re.search(r"\s+\(([^()]*)\)$", rest)
    while m:
        notes.append(m.group(1))
        rest = rest[:m.start()].strip()
        m = re.search(r"\s+\(([^()]*)\)$", rest)
    rest = rest.replace("`", "").strip()
    if not rest or len(rest) > ph.MAX_PATH_LEN or _outside(rest):
        return None, []
    if _exists(root / rest) and ph._inside(root, root / rest):
        return rest, notes
    if (NEW_FILE_MARK.search(item) and "." in Path(rest).name and rest.rsplit(".", 1)[-1].lower() in FILE_EXTS
            and not re.search(r"\s[—–\-:]\s|[,;]", rest)):
        return rest, notes
    return None, []


def _target_paths(target, root):
    """대상 칸에서 저장소에 있는 경로 (검증 명령 후보를 찾을 하위 프로젝트를 정하려고)"""
    out = []
    for item in _items(target):
        whole = _whole_item(item, root)[0]
        if whole:
            out += [whole] if _exists(root / whole) else []
            continue
        out += [x for m in ph.check_paths(" ".join(_path_candidates(item, root)), root) for x in m["found"]]
    return out


def _single_name(item):
    """항목에서 표시·괄호 설명·백틱·'폴더' 꼬리를 떼고 남은 것이 이름 하나면 그 이름, 아니면 None"""
    rest = UNVERIFIED_MARK.sub(" ", NEW_FILE_MARK.sub(" ", item))
    # 띄어 쓴 괄호 설명만 뗀다. 붙여 쓴 괄호(.then())는 호출 표기라 이름 하나로 보지 않는다
    rest = re.sub(r"(^|\s)\([^)]*\)", " ", rest).replace("`", " ").strip()
    rest = DIR_SUFFIX_RE.sub("", rest).strip()
    if (not rest or len(rest) > ph.MAX_PATH_LEN or not SINGLE_NAME_RE.fullmatch(rest)
            or re.fullmatch(r"[\d.]+", rest)):
        return None
    return rest


def _outside(c):
    return c.startswith("/") or c.startswith("~") or ".." in Path(c).parts


def _count_once(cands, root):
    """같은 항목에서 폴더와 그 폴더 안의 파일이 함께 나오면 폴더는 세지 않는다"""
    def holds(d, o):
        try:
            return o != d and (o.startswith(d.rstrip("/") + "/") or (root / d / o).exists())
        except OSError:
            return False
    return [c for c in cands if not ((c.endswith("/") or (root / c).is_dir()) and any(holds(c, o) for o in cands))]


def check_target(target, root, lang="ko"):
    errors, warnings = [], []
    new_mark, unv_mark = ("(new file)", "(needs check)") if lang == "en" else ("(새 파일)", "(확인 필요)")
    items = _items(target)
    any_path = False
    listed = set()
    if ph.drop_long_words(target) != target:
        warnings.append("대상에 200자가 넘는 낱말이 있어 그 부분은 점검하지 않았습니다")
    for item in items:
        item, globs = _split_globs(item)
        for g in globs:
            if g.startswith("/") or ".." in Path(g).parts:
                continue
            any_path = True
            listed.add(g)
            if not _glob_hit(g, root):
                warnings.append(f"대상 '{g}'에 맞는 파일이 없습니다")
        inner = []
        whole, notes = _whole_item(item, root)
        if whole:                                # 괄호 설명 안의 경로는 전처럼 따로 확인한다
            inner = [c for n in notes for c in _inner_paths(n, root).split() if c != whole]
            cands = [whole] + inner
        else:
            cands = _path_candidates(item, root, inner)
        if not cands:
            continue
        any_path = True
        listed.update(_count_once(cands, root))
        for c in [c for c in cands if _outside(c)]:
            errors.append(f"대상 '{c}'은(는) 저장소 밖 경로입니다. 저장소 안 경로로 쓰세요")
        cands = [c for c in cands if not _outside(c)]
        if UNVERIFIED_MARK.search(item) or not cands:
            continue
        new_file = bool(NEW_FILE_MARK.search(item))
        rows = ph.check_paths(" ".join(c for c in cands if c != whole), root)    # 항목 전체인 경로는 다시 쪼개지 않는다
        known = {m["mention"] for m in rows}
        for c in cands:                          # check_paths가 모양으로 못 알아본 이름(tests, .env)은 직접 확인
            if c not in known:
                here = _exists(root / c)
                rows.append({"mention": c, "exists": here, "found": [c] if here else []})
        for m in rows:
            if m["exists"] and m["found"] == [m["mention"]]:
                real = ph.real_case(root, m["mention"])
                if real and _norm_rel(m["mention"]) != real.rstrip("/"):
                    errors.append(f"대상 '{m['mention']}'의 대소문자가 실제와 다릅니다. 실제 이름은 '{real}'입니다 — 그대로 고치세요")
                    continue
            if m["exists"] and "/" in m["mention"] and m["found"] != [m["mention"]]:
                if new_file:                    # 같은 이름이 다른 곳에 있어도 새로 만드는 파일이면 그대로 둔다
                    continue
                if len(m["found"]) == 1:
                    errors.append(f"대상 '{m['mention']}'은(는) 없습니다. 같은 이름의 파일은 '{m['found'][0]}'에 있습니다 — 경로를 고치세요")
                else:
                    warnings.append(f"대상 '{m['mention']}'은(는) 그 경로에 없습니다. 같은 이름: {', '.join(m['found'])}")
                continue
            if m["exists"]:
                if new_file and m["found"] == [m["mention"]]:
                    warnings.append(f"'{m['mention']}'은(는) 이미 있는 파일인데 {new_mark}이 붙어 있습니다")
                elif len(m["found"]) > 1 and m["found"] != [m["mention"]]:
                    warnings.append(f"대상 '{m['mention']}'에 해당하는 파일이 여럿입니다: {', '.join(m['found'])}")
                continue
            if new_file:
                parent = (root / m["mention"]).parent
                if not parent.is_dir():
                    warnings.append(f"새 파일 '{m['mention']}'의 폴더가 아직 없습니다: {parent.relative_to(root) if ph._inside(root, parent) else parent}")
                continue
            if m["mention"] in inner and any(r["exists"] and r["mention"] not in inner for r in rows):
                warnings.append(f"대상의 괄호 안 '{m['mention']}'은(는) 저장소에 없습니다. 고칠 파일이라면 괄호 밖에 쓰세요")
                continue
            if "/" not in m["mention"] and any(r["exists"] for r in rows):
                # 같은 항목에 있는 경로가 있으면 이름.확장자 하나는 코드 식별자일 수 있다 — ✗ 대신 △
                warnings.append(f"대상의 '{m['mention']}'은(는) 저장소에 없습니다. 파일 이름이라면 경로를 확인하세요")
                continue
            errors.append(f"대상 경로가 저장소에 없습니다: {m['mention']} — 경로를 고치거나, 새로 만들 파일이면 "
                          f"'{new_mark}', 확인 못 했으면 '{unv_mark}'를 그 경로 뒤에 붙이세요")
    if not any_path and not UNVERIFIED_MARK.search(target):
        errors.append(f"대상에 파일·폴더 경로가 없습니다. 경로를 쓰거나 {unv_mark}를 붙이세요")
    if len(listed) > MAX_TARGETS:
        warnings.append(f"대상이 {len(listed)}개입니다. 사용자가 짚은 범위가 맞는지 보세요. 요청이 고르지 않은 후보를 모두 넣은 것이라면 "
                        f"프롬프트를 보여 주지 않고 어느 것부터 할지 묻습니다(이미 두 차례 물었다면 가장 작은 것 하나만 남기고 "
                        f"나머지는 '넣지 않은 것'에 적습니다)")
    return errors, warnings


# ─────────────────────────────────────────────────────────────
# 검증
# ─────────────────────────────────────────────────────────────


def _norm_cmd(cmd):
    """명령 비교용 정규화: 위치 옵션 제거, 'npm run test' = 'npm test'"""
    toks = cmd.split()
    out, skip = [], False
    for i, t in enumerate(toks):
        if skip:
            skip = False
            continue
        if t in LOCATION_OPTS:
            skip = True
            continue
        if re.match(r"--(filter|dir|prefix|cwd|workspace)=", t):
            continue
        out.append(t)
    if len(out) >= 3 and out[0] in JS_RUNNERS and out[1] == "run":     # 'npm run'만 있으면 그대로 둔다
        out.pop(1)
    return " ".join(out)


def _script_commands(root, dirs):
    """package.json의 모든 scripts 키를 러너 형식으로 (루트·하위 프로젝트)"""
    cmds = []
    for d in dirs:
        pkg = d / "package.json"
        if not pkg.exists():
            continue
        try:
            data = json.loads(ph._read(pkg) or "{}")
        except ValueError:
            continue
        scripts = data.get("scripts") if isinstance(data, dict) else None
        if not isinstance(scripts, dict):
            continue
        runner = ph._pkg_runner(d).split()[0]
        cmds += [f"{runner} {k}" for k in scripts]
    return cmds


_project_dirs = ph.project_dirs          # detect_verify_commands와 같은 폴더를 본다


def _cut_korean(p):
    """명령 뒤에 붙은 한국어 설명을 뗀다. 옵션 값(pytest -k 로그인)이나 경로는 남긴다"""
    toks = p.split()
    out = []
    for i, t in enumerate(toks):
        # 한글로만 된 낱말(설명)에서 자른다. 영문이 섞인 낱말("아무거나Task")은 명령 인자로 본다
        if i > 0 and re.fullmatch(r"[가-힣\W_]+", t) and re.match(r"[가-힣]", t) \
                and not (toks[i - 1].startswith("-") and len(toks[i - 1].strip("-—")) > 0):
            break
        out.append(t)
    return " ".join(out)


def _command_parts(value, root):
    """검증 칸에서 [(명령, 출처 경로 또는 None)]을 뽑는다. 출처는 그 명령이 든 조각에만 적용한다"""
    # "(확인 필요) — 저장소에 tests/에는 …" 같은 설명은 명령이 아니다
    text = re.sub("(?:" + UNVERIFIED_MARK.pattern + r")\s*[—\-:：][^\n]*", " ", value)
    text = UNVERIFIED_MARK.sub(" ", text)
    text = re.sub(r"(^|\s)\d+[.)]\s", "\n", " " + text)         # "1) a 2) b"
    segments = re.split(r"[,\n;]|\s\+\s|&&|→|->", text)
    out = []
    for seg in segments:
        src_m = SOURCE_RE.search(seg)
        src = src_m.group(1) if src_m else None
        seg = SOURCE_RE.sub(" ", seg)
        ticks = re.findall(r"`([^`\n]+)`", seg)
        pieces = ticks if ticks else [seg]
        for p in pieces:
            p = re.sub(r"^\s*[-*•]\s*|^\s*\d+[.)]\s*", "", p).strip()
            p = re.sub(r"^[^A-Za-z./(]*[:：]\s*", "", p)              # "테스트 실행: pnpm test"
            p = re.sub(r"^(Run|run|실행)\s*[:：]\s*", "", p)
            p = re.sub(r"^\(([^)]*)에서\)\s*", "", p)                  # "(apps/web에서) pnpm test"
            p = re.sub(r"^(bash|sh|zsh)\s+(?=\S+\.sh\b)", "", p)     # "bash scripts/check.sh"
            p = re.sub(r"\s*\([^)]*\)\s*$", "", p)                     # 뒤에 붙은 괄호 설명
            p = _cut_korean(p).strip()
            p = re.sub(r"\s*[—\-:：]+$", "", p).strip()               # "pnpm test — 설명", "pnpm test: 설명"
            if not p or re.match(r"^cd\s+\S+$", p) or not re.match(r"[A-Za-z./]", p) \
                    or re.search(r"[가-힣]", p.split()[0]):
                continue
            if " " not in p and not p.startswith("./") and not p.endswith(".sh") and (
                    _is_file(root / p) or ("." in p and p.rsplit(".", 1)[-1].lower() in FILE_EXTS)):
                continue                                            # 명령이 아니라 파일 이름
            out.append((p, src))
    return out


def _is_file(p):
    """긴 이름(ENAMETOOLONG)·이상한 글자에도 죽지 않는 is_file"""
    try:
        return p.is_file()
    except (OSError, ValueError):
        return False


def _has_command(body, cmd):
    """명령이 글에 낱말 경계로 있는지 ('./gradlew li'는 './gradlew lint'에 없는 것이다). 따옴표·괄호는 경계로 본다"""
    return bool(cmd) and re.search(r"(?<![^\s\"'`(=])" + re.escape(cmd) + r"(?![^\s\"'`);,&|])", body) is not None


def _source_ok(src, cmd, root):
    """출처 파일이 그 경로에 그대로(대소문자까지) 있고 저장소 안이며, 그 안에 명령이 있는지.
    Makefile은 타깃 이름, package.json은 scripts 키로도 확인한다"""
    if not src:
        return False, ""
    src = re.sub(r":\d+(-\d+)?$", "", src)                     # "ci.yml:10"
    cmd = re.sub(r"\s*[—\-]+\s*$", "", cmd).strip()
    p = root / src
    if _outside(src) or not _is_file(p) or ph.real_case(root, src) != _norm_rel(src):
        name = Path(src).name
        found = [f for f in ph._walk_find(root, name) or ph._walk_find(root, name, ignore_case=True) if _is_file(root / f)]
        if found:
            return False, f"출처 '{src}'은(는) 그 경로에 없습니다. 같은 이름의 파일: {', '.join(found)} — 출처 경로를 고치세요"
        return False, f"출처 '{src}'이(가) 저장소에 없습니다"
    if not ph._inside(root, p):
        return False, f"출처 '{src}'은(는) 저장소 밖 파일을 가리킵니다"
    raw = ph._read(p)
    body = " ".join(raw.replace("\\\n", " ").split())          # 줄 이음(\) 정규화
    if _has_command(body, " ".join(cmd.split())) or _has_command(body, _norm_cmd(cmd)):
        return True, ""
    toks = _norm_cmd(cmd).split()
    if p.name == "Makefile" and len(toks) >= 2 and toks[0] == "make":
        if re.search(r"^" + re.escape(toks[1]) + r"\s*:", raw, re.M):
            return True, ""
    if p.name == "package.json" and len(toks) >= 2 and toks[0] in JS_RUNNERS:
        try:
            scripts = json.loads(raw or "{}").get("scripts") or {}
            if isinstance(scripts, dict) and toks[1] in scripts:
                return True, ""
        except (ValueError, AttributeError):
            pass
    return False, f"출처 '{src}'에 '{cmd}'가 없습니다"


def _script_bodies(dirs):
    """package.json scripts의 {본문: 러너 명령} (본문을 명령으로 옮겨 쓴 것을 알아보려고)"""
    out = {}
    for d in dirs:
        try:
            data = json.loads(ph._read(d / "package.json") or "{}")
        except (ValueError, OSError):
            continue
        scripts = data.get("scripts") if isinstance(data, dict) else None
        if isinstance(scripts, dict):
            runner = ph._pkg_runner(d).split()[0]
            for k, v in scripts.items():
                if isinstance(v, str) and v.strip():
                    out[" ".join(v.split())] = f"{runner} test" if k == "test" else f"{runner} run {k}"
    return out


def check_verify(verify, target, root, lang="ko"):
    warnings = []
    src_hint = "(source: 그 파일 경로)" if lang == "en" else "(출처: 그 파일 경로)"
    unv = "(needs check)" if lang == "en" else "(확인 필요)"
    verify = ph.drop_long_words(verify)          # 200자가 넘는 덩어리(지어낸 긴 출처 등)는 경로가 아니다
    parts = _command_parts(verify, root)
    if UNVERIFIED_MARK.search(verify) and not parts:
        return [], []
    targets = _target_paths(target, root)
    dirs = _project_dirs(root, targets)
    known = [c["cmd"] for c in ph.detect_verify_commands(root, targets)] + _script_commands(root, dirs)
    known_norm = sorted({_norm_cmd(k) for k in known}, key=len, reverse=True)
    if not parts:
        warnings.append(f"검증에 실행할 명령이 없습니다. 확인 방법이 없다면 {unv}와 함께 무엇으로 확인할지 쓰세요")
        return [], warnings
    hint = f" (찾은 후보: {', '.join(sorted(set(known)))})" if known else ""
    bodies = _script_bodies(dirs)
    for cmd, src in parts:
        if " ".join(cmd.split()) in bodies:          # package.json 스크립트 본문을 그대로 옮긴 것 ("vitest run")
            warnings.append(f"검증 명령 '{cmd}'은(는) package.json 스크립트의 내용입니다. 스크립트 이름 '{bodies[' '.join(cmd.split())]}'로 쓰세요"
                            f"(그 도구가 따로 설치돼 있지 않으면 내용 그대로는 돌지 않습니다)")
            continue
        n = _norm_cmd(cmd)
        exact = n in known_norm
        prefix = next((k for k in known_norm if n.startswith(k + " ")), None)
        first = n.split(" ")[0] if n else ""
        script = ("/" in first or first.startswith(".")) and _is_file(root / first) and ph._inside(root, root / first)
        src_ok, src_msg = _source_ok(src, cmd, root)
        if exact or src_ok or (script and len(n.split()) == 1):
            continue
        if script and not prefix:
            prefix = first                        # "./gradlew 아무거나" → 스크립트 뒤 인자를 지어 붙인 것
        if prefix and not src_msg:               # 붙인 출처가 틀렸으면 그것부터 알린다
            warnings.append(f"검증 명령 '{cmd}'은(는) 후보 '{prefix}' 뒤에 인자를 붙였습니다. "
                            f"SKILL.md 2단계대로 찾은 명령을 그대로 쓰거나, 인자가 저장소 문서에 있으면 출처를 붙이세요")
            continue
        why = src_msg or "저장소에서 찾은 후보에 없습니다"
        warnings.append(f"검증 명령 '{cmd}': {why}{hint}. 저장소 파일(CI 설정 등)에 있는 명령이면 "
                        f"그 명령 바로 뒤에 '{src_hint}'를 붙이세요(명령마다 따로)")
    return [], warnings


# ─────────────────────────────────────────────────────────────
# 완료 기준 · 작업 규칙 · 상황 · 제약
# ─────────────────────────────────────────────────────────────

BULLET_RE = re.compile(r"^\s*[-*•]\s*|^\s*\d+[.)]\s*")


def _criteria_items(criteria):
    """완료 기준을 줄(항목)로 나눈다. 목록 표시가 있으면, 표시 없는 줄은 앞 항목이 이어진 것으로 본다"""
    lines = [l.strip() for l in criteria.splitlines() if l.strip()]
    if not any(BULLET_RE.match(l) for l in lines):
        return lines
    if (not BULLET_RE.match(lines[0]) and not _check_mark(lines[0])
            and (re.search(r"[:：]$", lines[0]) or re.search(r"아래|다음|(?i:following|below)", lines[0]))):
        lines = lines[1:]                        # "아래 두 가지"처럼 목록을 소개하는 말은 기준이 아니다
    items = []
    for l in lines:
        if BULLET_RE.match(l) or not items:
            items.append(BULLET_RE.sub("", l).strip())
        else:
            items[-1] += " " + l
    return [i for i in items if i]


def _check_mark(item):
    """낱말 바로 뒤가 아닌 마지막 '확인:' 표시 (없으면 None)"""
    marks = [m for m in CHECK_MARK_RE.finditer(item) if not CHECK_MARK_AFTER_WORD_RE.search(item[:m.start()])]
    return marks[-1] if marks else None


def _split_check(item):
    """(확인 앞부분, 확인 방법 또는 None). 마지막 '확인:' 표시에서 나눈다"""
    m = _check_mark(item)
    if not m:
        return item, None
    body = re.sub(r"[\s—–‒―\-→⇒=>~|/·(\[:：]+$", "", item[:m.start()]).strip()
    return body, item[m.end():].strip()


def check_criteria(criteria, lang="ko"):
    """(오류, 경고, 확인 앞부분 목록)"""
    pairs = []
    mark = "— check: …" if lang == "en" else "— 확인: …"
    kinds = "existing test / add a test / manual" if lang == "en" else "기존 테스트 / 테스트 추가 / 사람이 직접"
    errors, warnings, bodies = [], [], []
    items = _criteria_items(criteria)
    pass_only = bool(items)
    for item in items:
        left = [x for x in CRITERIA_PLACEHOLDERS if x in _strip_quotes(item)]     # 인용한 화면 문구는 빼고 본다
        if left or _is_placeholder(item):
            errors.append(f"완료 기준에 템플릿 자리표시자 '{left[0] if left else item}'가 남아 있습니다. 실제 내용으로 바꾸세요")
            pass_only = False
            continue
        body, how = _split_check(item)
        bodies.append(body)
        pairs.append((body, how))
        is_pass = bool(PASS_RE.search(body))
        pass_only = pass_only and is_pass
        word_mark = CHECK_MARK_RE.search(item) if how is None else None     # 낱말 바로 뒤라 표시로 보지 않은 '확인:'
        if how is None and not is_pass and word_mark:
            m_txt = re.sub(r"[*_]", "", word_mark.group(0)).strip()
            errors.append(f"완료 기준 '{item}'에 확인 방법이 없습니다. '{m_txt}'이 낱말 바로 뒤에 있어 확인 표시로 보지 않았습니다. "
                          f"확인 방법이면 '{m_txt}' 앞에 '—'를 넣고, 화면 이름이면 줄 끝에 '{mark}'을 붙이세요({kinds})")
        elif how is None and not is_pass:
            errors.append(f"완료 기준 '{item}'에 확인 방법이 없습니다. 줄 끝에 '{mark}'을 붙여 무엇으로 확인할지 "
                          f"쓰세요({kinds})")
        elif how is not None and not how:
            errors.append(f"완료 기준 '{item}'의 '{'check:' if lang == 'en' else '확인:'}' 뒤가 비었습니다. 무엇으로 확인할지 쓰세요({kinds})")
        elif how and MANUAL_RE.match(how.strip()) and DEV_TOOL_RE.search(how):
            warnings.append(f"완료 기준 '{body}'의 확인 방법에 개발 도구({DEV_TOOL_RE.search(how).group(0)})가 있습니다. "
                            f"'{'manual' if lang == 'en' else '사람이 직접'}'은 사용자가 화면에서 할 수 있는 일로 쓰세요")
        plain = _strip_quotes(body)
        strong = ph._matches(UNOBSERVABLE_STRONG, QUANTITY_ABOVE_RE.sub(" ", plain))
        weak = ph._matches(UNOBSERVABLE_WEAK, plain)
        if strong and is_pass:                   # "통과한다"류 줄은 ✗로 고치게 하지 않는다
            warnings.append(f"완료 기준 '{body}'의 '{', '.join(strong)}'는 확인할 수 없는 표현입니다. 통과하는 명령 이름을 쓰세요")
        elif strong:
            errors.append(f"완료 기준 '{body}'은(는) 확인할 수 없는 표현({', '.join(strong)})입니다. "
                          f"눈으로 볼 결과(보이는 문구, 통과하는 명령, 돌려받는 값)로 바꾸세요")
        elif weak:
            warnings.append(f"완료 기준 '{body}'의 '{', '.join(weak)}'는 기준이 흐립니다. 가능하면 관찰할 결과로 바꾸세요")
    warnings += check_check_methods(pairs, lang)
    if pass_only:
        warnings.append("완료 기준이 검증 명령 통과뿐입니다. 다 된 뒤 사용자가 보게 될 결과를 한 줄 이상 쓰세요")
    return errors, warnings, bodies


# 버튼을 "누를 수 있게"만 하고 누른 뒤 무엇이 보이는지는 없는 완료 기준 (k2 "결제 버튼 회색임"에서 나온 실패)
CAN_PRESS_RE = re.compile(r"(누를\s*수\s*있|눌린다|눌러진다|클릭할\s*수\s*있|활성화)|(?i:clickable|can\s+be\s+(pressed|clicked|tapped)|is\s+enabled|becomes?\s+enabled)")
AFTER_PRESS_RE = re.compile(r"(누르면|눌렀을\s*때|누른\s*(뒤|다음|후)|클릭하면|탭하면)|(?i:(when|after|on)\s+(pressing|clicking|tapping|pressed|clicked|tapped)|"
                            r"pressing\s+(it|the)|clicking\s+(it|the)|tapping\s+(it|the))")


# 속도 기준 — "지금보다 빨리"를 사람이 견주어 보는 것뿐이면 끝이 없다 (e6, k3)
SPEED_RE = re.compile(r"빨리|빨라|빠르게|느리지\s*않|오래\s*걸리지\s*않|(?i:faster|quicker|quickly|no\s+longer\s+slow)")
# 확인이 typecheck·lint뿐이면 화면에서 보이는 동작은 확인하지 못한다 (e8: 런타임 에러를 typecheck로)
STATIC_ONLY_RE = re.compile(r"^\s*((pnpm|npm|yarn|bun)\s+(run\s+)?)?(typecheck|type-check|lint|tsc(\s+--noEmit)?|eslint\s*\S*|"
                            r"flutter\s+analyze|dart\s+analyze|cargo\s+clippy|go\s+vet\s*\S*|mypy|ruff)(\s*(실행|통과|passes))?\s*$", re.I)


def check_check_methods(items, lang="ko"):
    """완료 기준의 확인 방법 △: 속도를 사람 눈으로만 견줌, 동작을 정적 검사로만 확인"""
    out = []
    speed = [(b, h) for b, h in items if h and SPEED_RE.search(b)]
    tested = [h for _, h in items if h and not MANUAL_RE.match(h.strip())]
    if speed and all(MANUAL_RE.match(h.strip()) for _, h in speed) and not tested:
        out.append("속도 기준이 '지금보다 빨리'를 사람이 견주어 보는 것뿐입니다. 사용자가 몇 초인지 모르면 끝이 없습니다. "
                   "수치를 지어내지 말고 화면에서 견줄 수 있는 끝(예: 항목이 많아도 몇 개일 때와 비슷하게 뜬다)을 쓰고, "
                   "원인을 고쳤는지는 테스트로 확인할 기준을 따로 두세요")
    for b, h in items:
        if h and STATIC_ONLY_RE.match(h.split("(")[0]) and not PASS_RE.search(b):
            out.append(f"완료 기준 '{b}'의 확인이 '{h.strip()}'뿐입니다. 타입 검사·린트는 실행 중에 보이는 동작을 확인하지 못합니다. "
                       f"그 경우를 검사하는 테스트나 사람이 직접 해 보는 방법으로 쓰세요")
    return out


def check_en_constraints(constraint, lang):
    """영어 프롬프트의 제약에 번역 없는 한국어 문장이 있으면 △ (n1·n4·k6)"""
    if lang != "en":
        return []
    bad = [i for i in _items(constraint) if re.search(r"[가-힣]", i) and len(re.findall(r"[A-Za-z]{2,}", re.sub(r"\S*[./]\S*|(?<![A-Za-z])[A-Z]{2,}(?![a-z])", " ", i))) < 2]
    if not bad:
        return []
    return [f"영어 프롬프트의 제약에 번역 없는 한국어가 있습니다('{bad[0][:40]}'). 원문 뒤에 영어 뜻을 괄호로 붙이세요"
            f"(예: AGENTS.md — 새 의존성을 추가하지 않는다 (no new dependencies))"]


BUTTON_RE = re.compile(r"버튼|(?i:button)")      # 설정을 켜는 것("다크 모드가 활성화")은 버튼을 누르는 일이 아니다


def check_press_outcome(bodies, lang="ko"):
    """누를 수 있게 하는 기준만 있고 누른 뒤의 결과 기준이 없으면 △"""
    press = [b for b in bodies if CAN_PRESS_RE.search(b) and BUTTON_RE.search(b)]
    if press and not any(AFTER_PRESS_RE.search(b) for b in bodies):
        return ["완료 기준에 버튼을 누를 수 있게 하는 것만 있고, 누른 뒤 무엇이 보이는지가 없습니다. 다 고쳐도 눌리기만 하고 아무 일도 "
                "일어나지 않을 수 있습니다. 누른 뒤의 모습이 요청에 없으면 프롬프트를 보여 주지 말고 그것을 물으세요"]
    return []


def _norm_space(text):
    return " ".join(text.split())


# 작업 규칙 비교에서 같은 글자로 보는 것 (모델이 바꿔 쓰기 쉬운 따옴표·가운뎃점)
RULE_CHAR_MAP = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "・": "·", "•": "·", "‧": "·"})


def _norm_rule(text):
    return _norm_space(text.translate(RULE_CHAR_MAP))


def check_rules(rules, lang="ko"):
    """작업 규칙 칸에 SKILL.md 형식의 여섯 문장(한국어 또는 영어 한 벌)이 모두 그대로 있는지. 줄을 더한 것은 괜찮다"""
    have = {_norm_rule(BULLET_RE.sub("", l)) for l in rules.splitlines() if l.strip()}
    sets = {"ko": ph.WORK_RULES, "en": ph.WORK_RULES_EN}
    missing = {k: [r for r in v if _norm_rule(r) not in have] for k, v in sets.items()}
    if not missing["ko"] or not missing["en"]:
        return []
    miss = missing[lang]
    where = "SKILL.md '영어 요청일 때' 형식" if lang == "en" else "SKILL.md 형식"
    return [f"작업 규칙이 형식과 다릅니다(빠지거나 바뀐 줄 {len(miss)}개). 이 줄이 글자 그대로 없습니다: '{miss[0]}'. "
            f"{where}의 여섯 줄을 그대로 쓰세요"]


def _code_marks(text):
    """상황 칸에서 찾은 코드 표기 (따옴표 안 화면 문구는 뺀다)"""
    found = ["`"] if "`" in text else []
    plain = _strip_quotes(text)
    for pat in SITUATION_CODE_PATTERNS:
        for m in re.finditer(pat, plain):
            word = m.group(0)
            if word.lower() in ph.NOT_PATHS or word in found:
                continue
            found.append(word)
    return found[:3]


def _from_request(item, request):
    """'요청 — …' 제약이 요청 원문에 있는 말인지. '요청'으로 시작하지 않는 항목은 True"""
    m = re.match(r"\s*(요청|(?i:request))\s*[—\-:：]\s*", item)
    if not m:
        return True
    words = re.findall(r"[가-힣A-Za-z0-9]{2,}", item[m.end():])
    if not words:
        return True
    low = request.lower()
    # 한국어는 어미가 바뀌므로 앞 2글자로 본다. 영어는 앞 2글자면 거의 늘 맞으므로 앞 4글자로 본다
    hits = sum(1 for w in words if (w[:2] if re.search(r"[가-힣]", w) else w[:4]).lower() in low)
    return hits / len(words) >= REQUEST_WORD_MIN_RATIO


def _count_assumptions(value):
    """가정 항목 수: 불릿 줄 수(불릿이 없으면 줄 수, '없음'이면 0)"""
    if not value.strip() or NONE_MARK.match(value):
        return 0
    lines = [l for l in value.splitlines() if l.strip()]
    bullets = [l for l in lines if BULLET_RE.match(l)]
    return len(bullets) if bullets else len(lines)


def _git_pathspec(root):
    """스킬 자신의 폴더는 찾는 범위에서 뺀다 (그 안의 설명 글자가 주소로 걸리지 않게)"""
    spec = ["--", "."]
    try:
        rel = Path(__file__).resolve().parent.relative_to(Path(root).resolve())
    except ValueError:
        return spec
    if rel != Path("."):
        spec.append(f":(exclude){rel.as_posix()}")
    return spec


def _git_out(args, root):
    """git 출력 줄. git이 없거나 저장소가 아니거나 시간이 넘으면 None, 못 찾았으면 빈 목록"""
    try:
        p = subprocess.run(["git", "-C", str(root)] + args, capture_output=True, timeout=GIT_GREP_TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        return None
    if p.returncode not in (0, 1):
        return None
    return p.stdout.decode("utf-8", "replace").splitlines()


VALUE_SLOT_END_RE = re.compile(r"/(:[A-Za-z0-9_]+|\{[^}]*\}|\$\{[^}]*\})$")


def _line_has_api(line, api, tail=False):
    """줄에 주소가 '주소로' 적혀 있는지: 뒤에 이어지는 이름이 없고, 폴더 경로의 일부가 아니어야 한다"""
    i = line.find(api)
    while i != -1:
        end = i + len(api)
        if not (end < len(line) and re.match(r"[A-Za-z0-9_\-]", line[end])):
            if i == 0 or not re.match(r"[A-Za-z0-9_.\-]", line[i - 1]):
                return True
            if tail and VALUE_SLOT_END_RE.search(line[:i]):    # '/:id/cancel'의 /cancel
                return True
            if "://" in line[:i].split()[-1]:
                return True
        i = line.find(api, i + 1)
    return False


def _api_in_paths(api, files):
    """파일 경로로 주소를 만드는 저장소(app/api/orders/route.ts, pages/api/orders.ts)인지"""
    segs = [x for x in api.split("/") if x]
    n = len(segs)
    for f in files:
        parts = f.split("/")
        if f.startswith(("app/", "src/app/")) and parts[-1].split(".")[0] not in ("route", "page"):
            continue                            # Android의 app/ 모듈 같은 폴더와 겹치지 않게
        if segs[0] != "api" and not f.startswith(ROUTE_DIRS):
            continue
        for j in range(len(parts) - n + 1):
            w = parts[j:j + n]
            if w[:-1] == segs[:-1] and segs[-1] in (w[-1], w[-1].rsplit(".", 1)[0]):
                return True
    return False


_RUN_CACHE = {}          # lint() 한 번 동안만 쓰는 값 (lint()가 시작할 때 비운다)


def _in_repo(checks, root):
    """{(주소, 뒤 구간 여부): 저장소 추적 파일에 주소로 있으면 True, 없으면 False}. git으로 알 수 없으면 None.
    git grep은 모든 주소를 한 번에(-e a -e b …), git ls-files는 grep으로 못 찾은 것이 있을 때 한 번만 부른다"""
    if not checks:
        return {}
    spec = _git_pathspec(root)
    apis = list(dict.fromkeys(api for api, _ in checks))
    lines = _git_out(["grep", "-F", "-h", "-I", "--no-color"] + [x for a in apis for x in ("-e", a)] + spec, root)
    if lines is None:
        return None
    found = {(api, tail): any(api in l and _line_has_api(l, api, tail) for l in lines) for api, tail in checks}
    if not all(found.values()):
        key = ("ls-files", str(root))
        if key not in _RUN_CACHE:                        # 나눈 프롬프트가 여럿이어도 한 번의 점검에서 한 번만
            _RUN_CACHE[key] = _git_out(["ls-files"] + spec, root)
        files = _RUN_CACHE[key]
        if files is None:
            return None
        for key in [k for k, v in found.items() if not v]:
            found[key] = _api_in_paths(key[0], files)
    return found


def _api_groups(path):
    """주소를 값 자리({id}, :id)로 나눈 고정 구간들. '/orders/{id}/cancel' → ['/orders', '/cancel'].
    값 자리로 시작하는 주소는 점검하지 않는다(빈 목록)"""
    groups, cur = [], []
    for seg in [x for x in path.split("/") if x]:
        m = re.search(r"[{:]", seg)
        if not m:
            cur.append(seg)
            continue
        if m.start() and not groups:
            cur.append(seg[:m.start()])
        if cur:
            groups.append("/" + "/".join(cur))
        elif not groups:
            return []
        cur = []
    if cur:
        groups.append("/" + "/".join(cur))
    return groups


def _unknown_apis(text, root, request=""):
    """저장소에서 찾을 수 없는 'POST /orders' 모양의 주소. git이 없거나 저장소가 아니면 빈 목록.
    요청 원문에 있는 주소는 사용자가 말한 것이라 점검하지 않는다"""
    wanted = {}                                          # 주소 표기 → [(고정 구간, 뒤 구간 여부)]
    for m in API_RE.finditer(text):
        path = m.group(2).rstrip(".:-")                                  # 문장 끝의 마침표 등은 뗀다
        label = f"{m.group(1)} {path}"
        if label in wanted or path in request:
            continue
        if len(wanted) >= MAX_API_CHECKS:
            break
        # 값이 들어가는 칸은 떼고, 앞뒤 고정 구간이 각각 주소로 있어야 한다
        wanted[label] = [(api, n > 0) for n, api in enumerate(_api_groups(path))]
    found = _in_repo({c for checks in wanted.values() for c in checks}, root)
    if found is None:
        return []                              # 이 점검은 건너뛴다
    return [label for label, checks in wanted.items() if not all(found[c] for c in checks)]


# ─────────────────────────────────────────────────────────────
# 전체 점검
# ─────────────────────────────────────────────────────────────


def lint_one(prompt, root):
    errors, warnings = [], []
    lang = prompt_lang(prompt)
    f, variants = parse(prompt, lang)

    for name, raw in variants:
        warnings.append(f"칸 이름 '{raw.split(':')[0].strip()}'을(를) 표준 이름 '{_disp(name, lang)}:'으로 쓰세요")

    for name in REQUIRED:
        if name not in f:
            errors.append(f"'{_disp(name, lang)}:' 칸이 없습니다")
        elif not f[name].strip() or _is_placeholder(f[name]):
            none = "none" if lang == "en" else "없음"
            errors.append(f"'{_disp(name, lang)}:' 칸이 비었거나 템플릿 자리표시자가 남아 있습니다"
                          + (f" (쓸 것이 없으면 '{none}'이라고 쓰세요)" if name in ("제약", "가정") else ""))
    for name in REQUIRED + OPTIONAL:              # 실제 내용 옆에 남은 자리표시자 ("./gradlew test (실제로 돌릴 명령)")
        value = f.get(name, "")
        if name == "작업 규칙" or not value.strip() or _is_placeholder(value):
            continue
        plain = _strip_quotes(value)                 # 인용한 화면 문구('(결과 2)'라는 글자)는 자리표시자가 아니다
        left = [p for p in TEMPLATE_PLACEHOLDER_TEXTS if p in plain
                and not (name == "완료 기준" and p in CRITERIA_PLACEHOLDERS)]     # 완료 기준 점검이 따로 낸다
        if left:
            errors.append(f"'{_disp(name, lang)}:' 칸에 템플릿 자리표시자 '{left[0]}'가 남아 있습니다. 실제 내용으로 바꾸세요")

    goal = f.get("목표", "")
    if len(goal) > MAX_GOAL_LEN:
        warnings.append(f"목표가 깁니다({len(goal)}자). 한두 문장으로 줄이세요")

    target = f.get("대상", "")
    if target and not _is_placeholder(target):
        e, w = check_target(target, root, lang)
        errors += e
        warnings += w

    verify = f.get("검증", "")
    if verify and not _is_placeholder(verify):
        e, w = check_verify(verify, target, root, lang)
        errors += e
        warnings += w

    criteria = f.get("완료 기준", "")
    bodies = []
    if criteria and not _is_placeholder(criteria):
        e, w, bodies = check_criteria(criteria, lang)
        errors += e
        warnings += w
        warnings += check_press_outcome(bodies, lang)
        if TEST_ADD_RE.search(criteria) and target and not _has_test_path(target):
            warnings.append("완료 기준의 확인에 '테스트를 추가'가 있는데 대상에 테스트 파일이 없습니다. "
                            f"테스트를 넣을 파일 경로를 대상에 적으세요(없는 파일이면 뒤에 '{'(new file)' if lang == 'en' else '(새 파일)'}')")

    vague = ph._matches(ph.VAGUE_PATTERNS + (ph.VAGUE_PATTERNS_EN if lang == "en" else []),
                        _strip_quotes(goal + "\n" + "\n".join(bodies)))
    if vague:
        warnings.append(f"모호한 표현이 남아 있습니다: {', '.join(vague)}")

    rules = f.get("작업 규칙", "")
    if rules.strip():
        errors += check_rules(rules, lang)

    n_assume = _count_assumptions(f.get("가정", ""))
    if n_assume > MAX_ASSUMPTIONS:
        warnings.append(f"가정이 {n_assume}개입니다. 일하는 방법(고칠 파일, 테스트 추가)은 가정에서 빼세요. 그래도 사용자가 "
                        f"원하는 결과를 대신 정한 것이 넷 이상이면 프롬프트를 보여 주기 전에 가장 중요한 것 하나를 물으세요")

    for api in _unknown_apis("\n".join(f.get(k, "") for k in ("목표", "완료 기준", "가정", "상황")), root,
                             f.get("요청 원문", "")):
        warnings.append(f"'{api}'은(는) 저장소에서 찾을 수 없는 주소입니다. 직접 찾아보고, 없으면 지어낸 주소이니 프롬프트에서 빼세요. "
                        f"사용자에게는 주소가 아니라 화면에서 무엇이 보이면 다 된 것인지를 묻습니다")

    situation = f.get("상황", "")
    if situation and not _is_placeholder(situation):
        code = _code_marks(situation)
        if code:
            warnings.append(f"상황에 코드 표기({', '.join(code)})가 있습니다. 상황은 사용자가 쓰는 말로 쓰고 "
                            f"파일·함수 이름은 목표·대상·참고에 쓰세요")
        terms = [t for t in ph._matches(TECH_TERMS + SERVICE_TERMS, _strip_quotes(situation))
                 if t.lower() not in f.get("요청 원문", "").lower()]
        if terms:
            warnings.append(f"상황에 개발 용어({', '.join(terms)})가 있습니다. 화면에서 보이는 일로 바꾸세요")

        if f.get("요청 원문", "").strip():
            asked = _specifics(f["요청 원문"])
            made_up = [raw for key, raw in _specifics(_strip_quotes(situation)).items() if key not in asked]
            if made_up:
                shown = ", ".join(repr(x) for x in made_up[:3])
                warnings.append(f"{_disp('상황', lang)}의 {shown}은(는) {_disp('요청 원문', lang)}에 없는 예입니다. 사용자가 말한 것이 아니면 "
                                f"{_disp('상황', lang)}에서 빼고, 확인에 쓸 예는 {_disp('완료 기준', lang)}에 쓰면서 "
                                f"{_disp('가정', lang)}에도 적으세요")

    in_request = {m.group(0).lower() for m in SERVER_TERM_RE.finditer(f.get("요청 원문", ""))}
    seen_terms, seen_fields = [], []
    for name, value in (("상황", f.get("상황", "")), ("목표", goal), ("완료 기준", "\n".join(bodies)),
                        ("가정", f.get("가정", ""))):
        for m in SERVER_TERM_RE.finditer(_strip_quotes(value)):
            term = m.group(0)
            if name == "상황" and term.lower() == "api":
                continue                         # 상황의 API는 위의 개발 용어 △가 이미 낸다
            if term.lower() in in_request:
                continue
            if term.upper() == "API":
                term = "API"
            if term not in seen_terms:
                seen_terms.append(term)
            if name not in seen_fields:
                seen_fields.append(name)
    if seen_terms:
        warnings.append(f"요청 원문에 없는 {', '.join(repr(t) for t in seen_terms)}이(가) {'·'.join(seen_fields)}에 있습니다. "
                        f"저장소에 이미 있는 것을 가리키면 그대로 두고, 사용자가 말하지 않은 서버 연결을 새로 만들기로 정한 것이면 "
                        f"빼고 화면에서 보이는 결과만 쓰세요")

    constraint = f.get("제약", "")
    if constraint and not _is_placeholder(constraint) and not NONE_MARK.match(constraint):
        warnings += check_en_constraints(constraint, lang)
        for item in _items(constraint):
            left = [x for x in CONSTRAINT_PLACEHOLDERS if x in _strip_quotes(item)]
            if left:
                errors += [f"제약에 자리표시자 '{x}'가 남아 있습니다. 실제 문장으로 바꾸고, 쓸 것이 없으면 그 항목을 지우세요"
                           for x in left]
                continue
            if not NONE_MARK.match(item) and not SOURCE_MARK.search(item):
                warnings.append(f"제약 '{item}'에 출처가 없습니다. 출처(예: AGENTS.md —)를 붙이거나, 요청에 없던 것이면 가정으로 옮기세요")
                continue
            if f.get("요청 원문") and not _from_request(item, f["요청 원문"]):
                warnings.append(f"제약 '{item}'은(는) 요청 원문에서 찾을 수 없습니다. 사용자가 한 말이 아니면 가정으로 옮기세요")

    warnings += check_cues(f)

    # 무엇을 할지 말하는 칸만 본다. 작업 규칙의 고정 문장("커밋·push…"), 저장소 규칙을 옮긴 제약("커밋 메시지는 한국어로"),
    # 파일 이름이 든 대상·참고("삭제 버튼"), 가정은 위험 작업 요청이 아니다 (평가 163회에서 이 △ 11번이 거의 이런 소음이었다)
    danger = ph.danger_words("\n".join(f.get(k, "") for k in ("요청 원문", "목표", "완료 기준", "상황")))
    if danger:
        warnings.append(f"위험 작업 표현이 있습니다({', '.join(danger)}). 키워드 기준이므로, 그 작업을 실제로 "
                        f"실행하는 프롬프트일 때만 사용자에게 작업 이름을 들어 승인받으세요")

    return {"fields": f, "errors": errors, "warnings": warnings, "lang": lang}


# 답(프롬프트 밖의 말)의 마지막 줄 (SKILL.md 5단계, 영어는 '영어 요청일 때')
CLOSING = {"ko": "맞으면 이 프롬프트를 그대로 쓰시면 됩니다. 제가 잘못 이해한 곳이 있으면 말씀해 주세요.",
           "en": "If this looks right, use the prompt as is. Tell me if I misunderstood anything."}
# 사용자에게 점검 과정을 이야기하는 말 (규칙 4)
PROCESS_RE = re.compile(r"(?<![A-Za-z])(lint|linter|prompt_lint|prompt_helper)(?![A-Za-z])|린트|보조\s*스크립트|"
                        r"점검\s*(을|도|결과|했|해\s*(보|봤)|통과)|\d\s*단계(?!\s*인증)|the\s+checker|ran\s+the\s+check", re.I)
# 코드 블록 울타리 (CommonMark): 세 개 이상의 ` 또는 ~. 같은 글자로, 연 길이 이상이어야 닫힌다
FENCE_OPEN_RE = re.compile(r"^ {0,3}(`{3,}(?=[^`]*$)|~{3,})")
ANSWER_BLOCK_MIN_FIELDS = 3      # 서로 다른 칸이 이만큼 있는 코드 블록만 프롬프트로 본다 (사용자 로그 블록의 "Target: ES2020" 등은 아니다)


def _fences(text):
    """[(연 줄 번호, 닫은 줄 번호)] — 닫힌 블록만"""
    lines = (text or "").split("\n")
    out, i = [], 0
    while i < len(lines):
        m = FENCE_OPEN_RE.match(lines[i])
        if not m:
            i += 1
            continue
        fence = m.group(1)
        close = re.compile(r"^ {0,3}" + re.escape(fence[0]) + "{" + str(len(fence)) + r",}\s*$")
        j = i + 1
        while j < len(lines) and not close.match(lines[j]):
            j += 1
        if j == len(lines):              # 닫히지 않은 울타리는 블록으로 보지 않는다 (요청 원문에 붙여 넣은 로그의 ``` 등)
            i += 1
            continue
        out.append((i, j))
        i = j + 1
    return lines, out


def fenced_blocks(text):
    """코드 블록 안의 글 목록"""
    lines, spans = _fences(text)
    return ["".join(l + "\n" for l in lines[a + 1:b]) for a, b in spans]


def split_answer(text):
    """(프롬프트 글, 프롬프트 밖의 답 글 또는 None). 코드 블록 안에 칸이 있으면 그 블록만 프롬프트로 본다.
    코드 블록이 없거나 칸이 든 블록이 없으면 글 전체가 프롬프트다(답 점검 없음)"""
    blocks = []
    for b in fenced_blocks(text):
        lang = prompt_lang(b)
        if len({x[0] for x in (_label(l, lang) for l in b.splitlines()) if x}) >= ANSWER_BLOCK_MIN_FIELDS:
            blocks.append(b)
    if not blocks:
        return text, None
    lines, spans = _fences(text)
    inside = {k for a, b in spans for k in range(a, min(b, len(lines) - 1) + 1)}
    outside = "\n".join("" if k in inside else l for k, l in enumerate(lines))
    return "\n".join(blocks), (outside if outside.strip() else None)


def check_answer(outside, lang, request=""):
    """프롬프트 밖의 답(사용자가 읽는 말) △: 첫 줄·마지막 줄 문구, 코드 표기, 개발 용어, 점검 과정 이야기"""
    warnings = []
    def norm(x):
        x = x.replace("’", "'").replace("‘", "'")
        return _norm_space(x.strip().strip("*").strip().strip('"“”').strip("*").strip())
    outside = "\n".join(l for l in outside.splitlines() if not PROMPT_HEADER_RE.match(l.strip().strip("*").strip()))
    lines = [norm(l) for l in outside.splitlines() if l.strip()]
    if not lines:
        return warnings
    first = PHRASES[lang]["understood"]
    if not lines[0].startswith(first):
        warnings.append(f"답의 첫 줄이 '{first}'가 아닙니다('{lines[0][:30]}'). 그 앞에 점검 결과나 진행 이야기를 쓰지 마세요")
    if lines[-1] != _norm_space(CLOSING[lang]):
        warnings.append(f"답의 마지막 줄을 '{CLOSING[lang]}'로 쓰세요")
    # 사용자가 붙여 넣은 말(에러 문구 등)을 백틱으로 인용한 것은 사용자의 말이므로 뺀다
    plain = re.sub(r"`([^`\n]+)`", lambda m: " " if m.group(1).strip() in request else m.group(0), outside)
    ticks = [t for t in re.findall(r"`([^`\n]+)`", plain)][:3]
    # 1/2 같은 번호, and/or 같은 영어 낱말 사이 슬래시는 코드 표기가 아니다
    code = ticks + [c for c in _code_marks(plain) if c != "`" and not re.fullmatch(r"\d+/\d+|[A-Za-z]+/[A-Za-z]+", c)]
    code = list(dict.fromkeys(code))[:3]
    if code:
        warnings.append(f"답(프롬프트 밖)에 코드 표기({', '.join(code)})가 있습니다. 사용자에게 보이는 말은 화면에서 보이는 일로 쓰고 "
                        f"코드 이름은 프롬프트 안에만 쓰세요")
    low = request.lower()
    terms = [t for t in ph._matches(QUESTION_TERMS, _strip_quotes(plain)) if t.lower() not in low]   # 사용자가 쓴 말은 뺀다
    terms += [m.group(0) for m in SERVER_TERM_RE.finditer(_strip_quotes(plain))
              if m.group(0).lower() not in low and m.group(0) not in terms][:2]
    if terms:
        warnings.append(f"답(프롬프트 밖)에 개발 용어({', '.join(terms)})가 있습니다. 사용자가 맞다, 아니다를 답할 수 있게 평소 말로 바꾸세요")
    proc = PROCESS_RE.search(plain)
    if proc and proc.group(0).lower() not in low:
        warnings.append(f"답에 점검 과정 이야기('{proc.group(0)}')가 있습니다. 사용자에게는 점검 이야기를 하지 않습니다")
    return warnings


def check_cues(fields):
    """요청 원문에 가리키는 말·끝이 없는 표현·새로 만드는 요청이 있는데 되묻지 않은 프롬프트 △.
    되물어 받은 답은 요청 원문에 ' / '로 이어 붙으므로, ' / '가 없으면 묻지 않은 것이다"""
    req = fields.get("요청 원문", "")
    if not req or " / " in req:
        return []
    a = ph.analyze_request(req)
    out = []
    if a["new_feature"]:
        out.append(f"요청이 새로 만드는 요청({', '.join(a['new_feature'])})인데 되묻지 않았습니다. 다 된 모습(무엇이 보이면 끝인지)이 "
                   f"요청에 없으면 프롬프트를 보여 주지 말고 먼저 물으세요")
    cues = a["pointers"] + a["open_ended"]
    if cues and _count_assumptions(fields.get("가정", "")) == 0:
        out.append(f"요청에 '{', '.join(cues)}'가 있는데 되묻지도 않았고 가정도 없습니다. 요청의 다른 말과 저장소로 정했다면 "
                   f"무엇으로 봤는지 가정에 적고, 정할 수 없으면 먼저 물으세요")
    return out


def check_question(text):
    """사용자에게 보낼 질문의 △ 목록: 질문이 많음, 코드 표기, 개발 용어, 보기 없음"""
    warnings = []
    n = len(re.findall(r"[?？][?？!！]*", text))
    if n > MAX_QUESTIONS:
        warnings.append(f"질문이 {n}개입니다. 한 번에 하나, 많아야 둘만 물으세요")
    code = _code_marks(text)
    if code:
        warnings.append(f"질문에 코드 표기({', '.join(code)})가 있습니다. 사용자는 파일·함수 이름을 모릅니다. "
                        f"화면에서 보이는 말로 바꾸세요")
    terms = ph._matches(QUESTION_TERMS, _strip_quotes(text))
    if terms:
        warnings.append(f"질문에 개발 용어({', '.join(terms)})가 있습니다. 사용자가 답할 수 있게 화면에서 보이는 말로 바꾸세요")
    has_choices = (re.search(r"\(\s*(예\s*[:：]|(?i:e\.\s*g\.?|eg|for\s+example|ex\.?)(?![A-Za-z]))", text)
                   or any(BULLET_RE.match(l) for l in text.splitlines())
                   or re.search(r"\S\s+/\s+\S", text))
    if not has_choices:
        warnings.append("보기가 없습니다. 저장소에서 찾은 화면·기능이나 예를 보기로 주세요")
    return warnings


def question_to_text(warnings, lang="ko"):
    last = (QUESTION_LAST_WARN if warnings else QUESTION_LAST_OK).format(ask=PHRASES[lang]["ask"])
    return "\n".join(["질문 점검"] + [f"  △ {w}" for w in warnings] + [last])


def lint(text, root):
    """프롬프트만 넣어도 되고, 보여 줄 답 전체(프롬프트는 코드 블록 안)를 넣으면 프롬프트 밖의 말도 점검한다"""
    root = Path(root).resolve()
    _RUN_CACHE.clear()
    prompt_text, outside = split_answer(text)
    prompts = [lint_one(p, root) for p in split_prompts(prompt_text)]
    answer = check_answer(outside, prompts[0]["lang"], prompts[0]["fields"].get("요청 원문", "")) if outside and prompts else []
    return {"root": str(root), "prompts": prompts, "answer_warnings": answer}


def to_text(result):
    out = [f"저장소 루트: {result['root']}"]
    n = len(result["prompts"])
    total_err = 0
    for i, r in enumerate(result["prompts"], 1):
        head = f"[프롬프트 {i}/{n}] " if n > 1 else ""
        total_err += len(r["errors"])
        state = "통과" if not r["errors"] else f"고칠 것 {len(r['errors'])}개"
        if r["warnings"]:
            state += f", 경고 {len(r['warnings'])}개"
        out.append(f"{head}판정: {state}")
        out += [f"  ✗ {e}" for e in r["errors"]]
        out += [f"  △ {w}" for w in r["warnings"]]
    if result.get("answer_warnings"):
        out.append("답(프롬프트 밖의 말)")
        out += [f"  △ {w}" for w in result["answer_warnings"]]
    words = PHRASES[result["prompts"][0].get("lang", "ko")] if result["prompts"] else PHRASES["ko"]
    if total_err:
        out.append("→ ✗를 고친 뒤 다시 점검하세요. 점검은 모두 3번까지만 합니다. "
                   f"3번째에도 ✗가 남으면 다시 돌리지 말고, 무엇을 확인하지 못했는지를 답의 '{words['unverified']}'에 평소 말로 쓰세요")
    else:
        out.append(f"→ 점검 끝. 보내기 전에 상황 칸을 한 번 더 읽으세요. 사용자가 말하지 않았는데 코드를 읽고 짐작한 증상"
                   f"(화면이 멈춘다, 많을수록 느리다 등)이 사실처럼 들어 있으면 가정으로 옮깁니다")
        # 영어 답에서는 영어로 된 군말이 나온다 ("The lint passed. Let me review the situation field …" — 2026-12-01 평가)
        said = ("'The lint passed', 'Let me review …', 'I moved … to assumptions'" if words is PHRASES["en"]
                else "'경고에 따라 …하겠습니다', '…를 뺐습니다'")
        out.append(f"→ 고칠 것이 있으면 말없이 고친 답을 바로 쓰세요. 다음 글의 첫 줄은 '{words['understood']}'입니다. "
                   f"그 앞에 {said} 같은 말을 한 줄도 쓰지 않습니다. 점검이 통과했다는 말, 상황을 다시 읽고 옮겼다는 말도 쓰지 않습니다")
    if any(w.startswith("검증") for r in result["prompts"] for w in r["warnings"]):
        out.append(f"→ '검증'으로 시작하는 △를 고치지 못했으면 무엇을 확인하지 못했는지를 답의 '{words['unverified']}'에 평소 말로 쓰세요")
    return "\n".join(out)


def main(argv):
    try:
        return _main(argv)
    except Exception as e:                     # 예상 못 한 오류가 '✗ 있음'(1)으로 읽히지 않게 3으로 끝낸다
        print(f"점검을 실행하지 못했습니다(내부 오류: {type(e).__name__}). "
              f"SKILL.md 4단계 '내보내기 전 점검'의 '점검기가 없으면' 목록으로 직접 확인하세요")
        return 3


def _main(argv):
    args = list(argv[1:])
    if args and args[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    for stream in (sys.stdout, sys.stderr):    # 로캘이 UTF-8이 아니어도 한글 출력에서 죽지 않게
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    # 같은 폴더의 prompt_helper.py와 버전이 다르면 먼저 알린다 (환경 변수 확인은 helper의 버전을 쓰므로 이 경우 틀린 말을 한다)
    if SKILL_VERSION != getattr(ph, "SKILL_VERSION", None):
        helper = os.path.join(os.path.dirname(os.path.abspath(__file__)), "prompt_helper.py")
        mismatch = (f"{os.path.abspath(__file__)}은(는) 버전 {SKILL_VERSION}인데 {helper}는 버전 "
                    f"{getattr(ph, 'SKILL_VERSION', '(없음)')}입니다 — 두 스크립트가 서로 다른 설치본에서 왔습니다. 이 점검은 건너뛰고 "
                    f"SKILL.md의 직접 점검 목록으로 확인하세요. SKILL.md와 스크립트를 같은 버전으로 다시 설치하면 고쳐집니다")
    else:
        mismatch = ph.version_mismatch(__file__)
    if mismatch:
        print(mismatch)
        return 3
    as_json = "--json" in args
    question = "--question" in args
    args = [a for a in args if a not in ("--json", "--question")]
    explicit_root = None
    if "--root" in args:
        i = args.index("--root")
        if i + 1 >= len(args):
            sys.stderr.write("[prompt_lint] --root 뒤에 경로가 없습니다\n")
            return 2
        explicit_root = args[i + 1]
        del args[i:i + 2]

    text = " ".join(args) if args else ("" if sys.stdin.isatty() else ph.read_stdin())
    if question:                                   # 사용자에게 보낼 질문 점검 — 저장소는 보지 않는다
        if not text.strip():
            sys.stderr.write("[prompt_lint] 점검할 질문이 없습니다\n")
            return 2
        print(question_to_text(check_question(text), text_lang(text)))
        return 0
    if not split_prompts(split_answer(text)[0]):
        print("점검할 프롬프트가 없습니다 — '요청 원문: ...', '목표: ...'처럼 '칸 이름:' 형식으로 다시 쓰고 점검하세요")
        return 2
    root = ph.find_root(explicit_root)
    if not root.is_dir():
        sys.stderr.write(f"[prompt_lint] 저장소 루트가 폴더가 아닙니다: {root}\n")
        return 2

    result = lint(text, root)
    print(json.dumps(result, ensure_ascii=False, indent=2) if as_json else to_text(result))
    return 1 if any(r["errors"] for r in result["prompts"]) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
