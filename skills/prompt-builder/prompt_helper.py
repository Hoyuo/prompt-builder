#!/usr/bin/env python3
"""prompt-builder 스킬 보조 스크립트

대충 쓴 요청("이거 버그났어", "뭐가 안 보여")과 저장소를 살펴, 에이전트가 실행용 프롬프트를
만들 때 쓸 단서를 뽑는다. 산출물은 단서이고, 판단(물을지, 무엇으로 채울지)은 SKILL.md가 한다.
  - 요청에 빠진 항목(대상·완료 기준·검증·제약) — 키워드 기반이라 참고용
  - 가리키는 말("이거", "뭐가") — 무엇을 가리키는지 요청에 없는 말. 요청의 다른 말로 알 수 없으면 묻고, 저장소에서 찾은 문제가 그것이라고 짐작하지 않는다
  - 끝이 없는 표현("예쁘게", "느려") — 어디까지 하면 끝인지 없는 말. 범위와 끝낼 조건을 먼저 좁힌다
  - 새로 만드는 요청("붙여줘", "추가해줘") — 없던 것을 만들라는 말. 다 된 모습은 사용자만 알아서, 요청에 없으면 묻는다
  - 모호한 표현, 위험 작업, 작업 크기 — 키워드 기반이라 참고용 (빠뜨릴 수 있음)
  - 요청에 나온 경로가 저장소에 있는지 — 파일 시스템으로 확인
  - 저장소 설정 파일에서 찾은 검증 명령 후보 — 설정 파일 존재로 추정

표준 라이브러리만 사용한다 (Python 3.8 이상).

사용법 (요청은 stdin heredoc으로 넘긴다 — 따옴표·백틱이 섞여도 안전하도록)
  python3 prompt_helper.py scan [--root 저장소경로] [--text] <<'PROMPT_BUILDER_EOF'
  로그인 버그 고쳐 줘
  PROMPT_BUILDER_EOF

  python3 prompt_helper.py scan --text "로그인 버그 고쳐 줘"   # 짧은 요청은 인자로도 가능
  python3 prompt_helper.py template [--en]    # --en: 영어 요청용 형식

종료 코드: 0 정상, 2 입력 오류(빈 요청, 없는 루트 등),
          3 단서를 뽑지 못함(스크립트 내부 오류, 또는 SKILL.md와 버전이 다름 — SKILL.md 1단계 표의 항목을 직접 점검)

환경 변수 PROMPT_BUILDER_SKILL_VERSION이 있으면 SKILL_VERSION과 견준다. SKILL.md의 명령이 이 값을 넘기므로,
다른 설치본의 스크립트와 짝이 맞지 않으면 한 줄로 알리고 3으로 끝낸다. prompt_lint.py도 같은 값을 쓴다.
"""

import json
import os
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

# ─────────────────────────────────────────────────────────────
# 조정 가능한 설정 — 팀 상황에 맞게 이 부분만 고치면 된다
# ─────────────────────────────────────────────────────────────

# SKILL.md와 두 스크립트의 짝 버전. SKILL.md의 명령이 넘기는 PROMPT_BUILDER_SKILL_VERSION과 같아야 한다
# (SKILL.md가 스크립트에 기대는 출력·동작을 바꾸면 함께 올린다). SKILL.md는 0열에 "SKILL_VERSION = 버전" 줄이
# 그대로 든 설치본만 고르므로 이 줄의 모양을 바꾸지 않는다. prompt_lint.py에도 같은 줄이 있다
SKILL_VERSION = 2

# 영문 키워드 경계. 파이썬 \b는 한글도 글자로 보기 때문에 "push해줘"에서 경계를 못 찾는다.
# 그래서 영문·숫자·밑줄만 경계 판단에 쓴다.
L = r"(?<![A-Za-z0-9_])"
R = r"(?![A-Za-z0-9_])"

# 작업 지시로 보는 동사 어간 (활용형은 어간으로 잡는다: 고치/고쳐/고쳤)
TASK_VERBS = [
    r"만들", r"만든", r"추가", r"수정", r"고치", r"고쳐", r"고쳤", r"구현", r"작성",
    r"변경", r"바꾸", r"바꿔", r"바꿨", r"개선", r"리팩터", r"리팩토링", r"삭제", r"제거",
    r"옮기", r"옮겨", r"이전", r"마이그레이션", r"적용", r"연동", r"붙여", r"넣어", r"막아",
    r"검토", r"리뷰", r"분석", r"조사", r"정리", r"해결", r"처리", r"생성", r"올려", r"배포",
    r"봐\s*줘", r"봐\s*주", r"띄우", r"띄워", r"반영",
    L + r"(fix|add|implement|update|refactor|write|create|remove|migrate|review|change|make|build|improve|"
        r"move|rename|delete|clean\s+up|optimi[sz]e|speed\s+up|support|show|hide|handle|look\s+(at|into)|"
        r"investigate|debug|check|set\s+up|hook\s+up|wire\s+up|integrate|replace|redo|tweak|push|deploy|commit|"
        r"merge|release|publish)" + R,
]

FIELDS = {
    "대상": {
        "설명": "어떤 파일·폴더·모듈·화면을 다루는지",
        "패턴": [
            r"[A-Za-z0-9_\-./]+\.(py|ts|tsx|js|jsx|kt|kts|java|dart|swift|go|rs|md|json|ya?ml|sql|gradle|xml|html|css)" + R,
            r"[A-Za-z0-9_\-]+/[A-Za-z0-9_\-./]+", r"`[^`]+`",
            r"대상\s*[:：]", r"범위\s*[:：]", r"파일", r"폴더", r"디렉터리", r"모듈",
            r"클래스", r"함수", r"메서드", r"화면", r"페이지", r"컴포넌트", r"엔드포인트", L + r"API" + R,
            r"\d+\s*장", r"\d+\.\d+\s*절",
            L + r"(files?|folders?|director(y|ies)|modules?|class(es)?|functions?|methods?|screens?|pages?|"
                r"components?|endpoints?|targets?)" + R,
        ],
    },
    "완료 기준": {
        "설명": "무엇이 되면 끝인지 (눈으로 확인할 수 있는 결과)",
        "패턴": [
            r"완료\s*기준", r"완료\s*조건", r"성공\s*기준", r"기대\s*결과", r"결과물", r"산출물",
            r"되면\s*(완료|끝)", r"하면\s*(완료|끝)", r"끝나면", r"통과하면", r"돼야", r"되어야",
            r"보여야", r"나와야", r"acceptance", r"done\s*when",
            L + r"(definition\s+of\s+done|expected\s+(result|behavio(u)?r|output)|should\s+(show|display|appear|"
                r"return|see|be\s+(shown|visible|able))|so\s+that)" + R,
        ],
    },
    "검증": {
        "설명": "끝났는지 무엇으로 확인하는지 (명령어·테스트)",
        "패턴": [
            r"테스트(?!\s*(화면|페이지|계정|데이터|서버|용))", L + r"test" + R, r"빌드", L + r"build" + R,
            r"analyze", r"lint", r"pytest", r"npm\s+run", r"gradlew",
            r"(flutter|dart)\s+(analyze|test|run|format|fix|build)" + R, r"검증", r"확인\s*방법",
            r"실행해\s*보", r"돌려\s*보", L + r"CI" + R,
            L + r"(tests?|verify|verif(y|ied|ication)|run\s+the\s+tests|typecheck)" + R,
        ],
    },
    "제약": {
        "설명": "건드리면 안 되는 것, 지켜야 할 규칙",
        "패턴": [
            r"제약", r"하지\s*마", r"하지\s*말", r"금지", r"건드리지", r"바꾸지", r"유지(?!보수)",
            r"만\s*수정", r"제외", r"말고", r"없이", L + r"don'?t" + R,
            L + r"(do\s+not\s+(change|touch|edit|modify|remove|add)|don'?t\s+(change|touch|edit|modify|remove|add)|"
                r"must\s+not|never\s+(change|touch|edit|modify)|only\s+(change|touch|edit)|except|avoid|leave\s+\S+(\s+\S+)?\s+(alone|as\s+is)|"
                r"keep\s+\S+(\s+\S+)?\s+(as\s+is|unchanged|the\s+same|intact))" + R,
        ],
    },
}

VAGUE_PATTERNS = [
    r"알아서", r"적당히", r"대충", r"잘\s*좀", r"좋게", r"깔끔하게", r"등등", r"이것저것",
    r"전부\s*다", r"다\s*해\s*줘", r"웬만하면", r"느낌", r"그거", r"저번(에|처럼)", r"지난번",
]

# ── 영어 요청용 (요청의 대부분이 영어일 때만 쓴다 — 한국어 요청에 섞인 "Add to cart", "Something went wrong" 같은
#    화면 문구에 걸리지 않게) ──
VAGUE_PATTERNS_EN = [
    L + r"(whatever|somehow|nicely|as\s+you\s+see\s+fit|you\s+decide|up\s+to\s+you|"
        r"and\s+so\s+on|etc|kind\s+of|sort\s+of|the\s+usual|like\s+(last\s+time|before)|everything)" + R,
]

# 가리키는 말 — 무엇을 가리키는지 요청에 없는 말 (요청의 다른 말로 알 수 없으면 묻고, 저장소에서 찾은 문제가 그것이라고 짐작하지 않는다)
POINTER_PATTERNS = ["(?<![가-힣])" + p for p in [     # 앞 글자가 한글이면 낱말 안이다 ("빈 칸이거나")
    r"이거", r"이것", r"그거", r"그것", r"저거", r"저것", r"여기", r"거기", r"저기",
    r"뭐가", r"뭔가", r"아까", r"저번(에|처럼)", r"지난번",
]]

_EN_AUX = (r"(is|isn'?t|was|wasn'?t|are|aren'?t|does|doesn'?t|did|didn'?t|won'?t|can'?t|keeps|seems|looks|broke|"
           r"stopped|thing|stuff|one)")
_SENT = r"(^|[.!?]\s+)"          # 문장 첫머리
POINTER_PATTERNS_EN = [
    # this/these/those는 뒤에 이름이 오면("this page") 가리키는 대상이 있으므로 문장 끝이나 동사 앞에서만 잡는다.
    # that은 이름 뒤에서 관계사로 많이 쓰이므로("notes that are pinned") 문장 첫머리와 동사 뒤에서만 잡는다
    L + r"(this|these|those)" + R + r"(?=\s*($|[.,!?;:)]|" + _EN_AUX + R + r"))",
    _SENT + r"that" + R + r"(?=\s*($|[.,!?;:)]|" + _EN_AUX + R + r"))",
    L + r"(fix|check|look\s+at|change|update|handle|redo|debug|solve|sort\s+out)\s+(that|this)(?=\s*($|[.,!?;:)]))",
    # it은 고치라는 동사 바로 뒤나 문장 첫머리에서만 ("make it faster"처럼 앞말을 받는 it은 요청 안에서 풀린다)
    L + r"(fix|check|look\s+at|change|update|handle|redo|debug|solve|sort\s+out)\s+it" + R,
    r"(^|[.!?]\s+)it" + R + r"(?!['’]s\s+(a|an|the)\s)",
    L + r"(something|somewhere|the\s+thing|stuff|here|earlier|last\s+time|like\s+before|the\s+other\s+day)" + R,
]

# 끝이 없는 표현 — 어디까지 하면 끝인지 없는 말 (범위와 끝낼 조건을 먼저 좁힌다)
OPEN_ENDED_PATTERNS = [
    r"예쁘게", r"이쁘게", r"깔끔하게", r"보기\s*좋게", r"좋게", r"편하게", r"빠르게",
    r"느려", r"느린", r"느림", r"느리", r"개선", r"최적화", r"정리", r"다듬", r"손봐",
    r"리팩터", r"리팩토링", r"알아서", r"적당히", r"잘\s*좀", r"답답",
]
OPEN_ENDED_PATTERNS_EN = [
    L + r"(nicer|prettier|pretty|cleaner|clean\s+up|tidy(\s+up)?|polish|better|easier|faster|quicker|smoother|"
        r"slow|slower|laggy|sluggish|improve|optimi[sz]e|refactor|modernize|look\s+good|user[\s\-]friendly|"
        r"whatever|as\s+you\s+see\s+fit|up\s+to\s+you)" + R,
]

# 새로 만드는 요청 — 없던 것을 만들라는 말. 다 된 모습은 사용자만 안다 (요청에 없으면 묻는다)
_ASK = r"\s*(줘|주세요|주라|주면|줬으면|달라|줄래|주실|주시)"
# "해" 뒤에 도·서·놓·봤 등이 오면 요청이 아니다 ("연결해도", "구현해 놓은", "추가해서", "추가해 봤는데")
NEW_FEATURE_PATTERNS = [
    r"(추가|구현|연동|연결|도입|생성)\s*(해(?!\s*(도|서|놓|놨|봤|본|보니|볼|둔|뒀|주신|야\s*하는데))|좀|부탁|바람|하고\s*싶|필요(?!\s*없)|$)",
    r"(만들어|붙여|넣어|달아)(?=\s*($|[.!?~]))",
    r"(만들어|붙여|넣어|달아|짜)" + _ASK,
]
# 그 문장에 고장을 말하는 낱말이 있으면 첫머리 동사는 이름이다 ("Build fails on CI", "Add button doesn't work")
_NOT_BROKEN = r"(?![^.!?\n]*" + L + r"(fail\w*|crash\w*|doesn'?t|does\s+not|isn'?t|is\s+not|won'?t|broke\w*|errors?|stopped|not\s+working|disappear\w*))"
NEW_FEATURE_PATTERNS_EN = [
    # 요청 꼴일 때만 ("I added X but..."처럼 과거형 버그 설명은 아니다). make는 "make a/an/new"만 (make it faster는 끝이 없는 표현)
    r"(" + _SENT + _NOT_BROKEN + r"|" + L + r"(please|pls|can\s+you|could\s+you|would\s+you|i\s+(want|need|'d\s+like)\s+(you\s+)?to|"
        r"we\s+(want|need)\s+to|let'?s|need\s+to|want\s+to)\s+)"
        r"(add|build|create|implement|integrate|introduce|support|set\s+up|hook\s+up|wire\s+up|make\s+(a|an|new))" + R,
    L + r"(i|we)\s+(want|need|'d\s+like)\s+(a|an|some)(\s+new)?(?=\s+[a-z])",
]

# 위험 작업 — 되돌리기 어렵거나 저장소 밖에 영향을 주는 것.
# SKILL.md 5단계 6번의 위험 작업 목록과 맞춰 둔다 (테스트로 확인).
DANGER_PATTERNS = [
    L + r"push" + R, r"푸시", L + r"force" + R, r"강제", r"reset\s+--hard", r"rm\s+-rf",
    L + r"drop" + R, L + r"truncate" + R, r"삭제", L + r"delete" + R,
    r"배포", L + r"deploy", L + r"prod(uction)?" + R, r"프로덕션", r"운영\s*(서버|DB|환경|에|으로|반영)",
    r"머지", L + r"merge" + R, r"커밋", L + r"commit" + R, L + r"PR" + R, r"풀\s*리퀘스트",
    r"릴리스", r"릴리즈", L + r"release" + R, L + r"publish" + R, r"마이그레이션", L + r"migrat",
    L + r"(ship\s+(it|to)|go\s+live|wipe|erase)" + R,
]
# 위험 작업 낱말이 든 화면 요소 이름 — 위험 작업을 찾기 전에 뺀다 ("drag and drop", "drop-down", "drop shadow")
DANGER_UI_PHRASES = re.compile(L + r"(drag[\s\-]*(and|&|n)[\s\-]*drop|drop[\s\-]*(down|zone|shadow|target)s?)" + R, re.I)

# 한 프롬프트에 담기 많은 작업 기준 — 넘으면 프롬프트를 나누라고 알린다
MAX_NUMBERED_ITEMS = 5
MAX_LENGTH = 4000

# 경로를 찾을 때 건너뛸 폴더 (점 폴더라도 .github 등은 찾는다)
SKIP_DIRS = {".git", "node_modules", "build", "dist", ".dart_tool", ".gradle", ".idea",
             "__pycache__", ".venv", "venv", "Pods", ".next", "target", "out", ".cache"}
MAX_PATH_MATCHES = 5
MAX_PATH_LEN = 200

# npm init이 만드는 기본 test 스크립트 — 실제 테스트가 아니므로 제외
NPM_DEFAULT_TEST = "no test specified"

# 설정 파일 → 검증 명령 탐지에 쓰는 파일 이름 (모노레포 하위 폴더 탐색용)
PROJECT_MARKERS = ("package.json", "pubspec.yaml", "build.gradle", "build.gradle.kts",
                   "pyproject.toml", "Cargo.toml", "go.mod", "pom.xml", "Makefile")

# 설정 파일 없는 파이썬 프로젝트: tests/test_*.py가 무엇을 가져오는지로 pytest·unittest를 정한다 (앞의 몇 파일만 읽는다)
MAX_PY_TEST_FILES = 20
PYTEST_IMPORT_RE = re.compile(r"^\s*(import\s+pytest|from\s+pytest)(?![A-Za-z0-9_])", re.M)
UNITTEST_IMPORT_RE = re.compile(r"^\s*(import\s+unittest|from\s+unittest)(?![A-Za-z0-9_])", re.M)

# ─────────────────────────────────────────────────────────────
# 요청 분석
# ─────────────────────────────────────────────────────────────

FLAGS = re.IGNORECASE | re.MULTILINE

# 따옴표로 묶인 말(화면 문구·에러 메시지). 영어 낱말 안의 아포스트로피(don't)는 따옴표가 아니다
QUOTED_RE = re.compile(r"(?<![A-Za-z])'(?:[^'\n]|(?<=[A-Za-z])'(?=[A-Za-z]))*'(?![A-Za-z])|\"[^\"\n]*\"|`[^`\n]*`|‘[^’\n]*’|“[^”\n]*”|「[^」\n]*」")


# 한국어 서술어 끝 ("떠요", "뭐야", "고쳐", "해줘", "이상함", "안 돼", "느려", "에러 뜸", "안됨", "왜그럼").
# 화면 이름("장바구니", "결제")은 여기에 걸리지 않는다
KO_PREDICATE_RE = re.compile(r"(요|다|줘|봐|와|워|래|해|돼|야|어|아|여|려|쳐|져|음|함|임|림|김|네|냐|까|죠|지|셈|뜸|됨|옴|남|짐|럼)[.,!?~…]*$")
# 명사 끝으로는 거의 쓰이지 않는 서술어 끝 ("고쳐줘", "올려줘", "안됨", "있나요"). 이 끝을 가진 낱말은 줄 어디에 있어도
# 서술어로 본다 ("고쳐줘 TypeError: x is not a function"). 위의 다른 끝은 이름에도 흔해서 줄 끝이거나 한글 낱말이 둘 이상 이어질 때만 본다
KO_STRONG_PREDICATE_RE = re.compile(r"(줘|죠|냐|돼|됨|뜸|봐|쳐|져|니다|세요|해요|어요|아요|네요|데요|까요|는데|줄래|할래)[.,!?~…]*$")
# 바로 뒤의 한글 낱말을 이름으로 만드는 영어 낱말 ("the 마이페이지 button", "to the 메모 screen")
EN_DETERMINERS = {"the", "a", "an", "my", "your", "this", "that", "to", "in", "on", "of", "for", "from", "with", "at"}


def _ko_predicate(words):
    """한 줄의 낱말 가운데 한국어 서술어가 있는지.
    - 강한 서술어 끝(KO_STRONG_PREDICATE_RE)을 가진 한글 낱말은 바로 앞이 영어 관사·전치사가 아니면 서술어다
    - 그 밖에는 한글이 든 낱말이 이어진 묶음마다, 마지막 낱말이 서술어 끝이고, 바로 앞이 영어 관사·전치사가 아니고,
      줄(문장) 끝이거나, 두 낱말 이상이면서 바로 앞이 영어 낱말이 아니면 서술어다
      ("the page says 데이터 없음 even though …"의 "데이터 없음"은 영어 문장 속 화면 문구다)"""
    for k, w in enumerate(words):
        if re.search(r"[가-힣]", w) and KO_STRONG_PREDICATE_RE.search(w):
            before = words[k - 1].strip("\"'()[],.:;!?").lower() if k else ""
            if before not in EN_DETERMINERS:
                return True
    i = 0
    while i < len(words):
        if not re.search(r"[가-힣]", words[i]):
            i += 1
            continue
        j = i
        while j + 1 < len(words) and re.search(r"[가-힣]", words[j + 1]):
            j += 1
        before = words[i - 1].strip("\"'()[],.:;!?").lower() if i else ""
        ends = j == len(words) - 1 or re.search(r"[.!?…]$", words[j]) or not re.search(r"\w", words[j + 1])
        after_en = bool(re.fullmatch(r"[a-z][a-z'’\-]*", before))
        if KO_PREDICATE_RE.search(words[j]) and before not in EN_DETERMINERS and (ends or (j > i and not after_en)):
            return True
        i = j + 1
    return False


def request_lang(text):
    """요청의 언어. 한국어 서술어가 있으면 'ko'. 없으면 따옴표 안 문구와 경로·URL을 뺀 낱말 가운데
    영어로만 된 낱말이 한글이 든 낱말보다 많을 때 'en'"""
    ko, en, predicate = 0, 0, False
    for line in QUOTED_RE.sub(" ", URL_RE.sub(" ", text or "")).splitlines():
        words = [w for w in line.split() if not re.search(r"[./\\]\w", w)]
        ko += sum(1 for w in words if re.search(r"[가-힣]", w))
        en += sum(1 for w in words if re.fullmatch(r"\(?[A-Za-z][A-Za-z'’\-]*[.,!?;:)]*", w))
        # 문장을 맺는 말(서술어)의 언어를 따른다. 한국어 요청에 영어 에러 문구를 붙여 넣거나("TypeError: … 에러 뜸"),
        # 영어 요청에 한국어 화면 이름을 섞는("the 마이페이지 button doesn't work") 일이 흔하기 때문이다
        predicate = predicate or _ko_predicate(words)
    if predicate:
        return "ko"
    return "en" if en > ko else "ko"


def danger_words(text):
    """위험 작업 표현 (화면 요소 이름 "drag and drop" 등은 빼고 본다)"""
    return _matches(DANGER_PATTERNS, DANGER_UI_PHRASES.sub(" ", text or ""))


def _any(patterns, text):
    return any(re.search(p, text, FLAGS) for p in patterns)


def _matches(patterns, text):
    found = []
    for p in patterns:
        m = re.search(p, text, FLAGS)
        if m and m.group(0).strip() not in found:
            found.append(m.group(0).strip())
    return found


def analyze_request(text):
    """요청 문장만 보고 알 수 있는 것 (키워드 기반 — 참고용)"""
    raw_length = len((text or "").strip())
    text = drop_long_words(text).strip()
    present = [n for n in FIELDS if _any(FIELDS[n]["패턴"], text)]
    missing = [n for n in FIELDS if n not in present]
    numbered = len(re.findall(r"^\s*(\d+[.)]|[-*•])\s+", text, re.MULTILINE))
    lang = request_lang(text)
    en = lang == "en"
    cues = QUOTED_RE.sub(" ", text)          # 인용한 화면 문구는 단서로 보지 않는다
    return {
        "lang": lang,
        "is_task": _any(TASK_VERBS, text),
        "present_fields": present,
        "missing_fields": missing,
        "pointers": _matches(POINTER_PATTERNS + (POINTER_PATTERNS_EN if en else []), cues),
        "open_ended": _matches(OPEN_ENDED_PATTERNS + (OPEN_ENDED_PATTERNS_EN if en else []), cues),
        "new_feature": _matches(NEW_FEATURE_PATTERNS + (NEW_FEATURE_PATTERNS_EN if en else []), cues),
        "vague": _matches(VAGUE_PATTERNS + (VAGUE_PATTERNS_EN if en else []), cues),
        "danger": danger_words(text),
        "too_big": numbered > MAX_NUMBERED_ITEMS or raw_length > MAX_LENGTH,
        "numbered_items": numbered,
        "length": raw_length,
    }


# ─────────────────────────────────────────────────────────────
# 저장소 분석
# ─────────────────────────────────────────────────────────────

# 경로로 인정하는 파일 확장자 (그 밖의 "a.b"는 코드 식별자로 본다: response.data, user.name)
FILE_EXTS = {
    "py", "ts", "tsx", "js", "jsx", "mjs", "cjs", "kt", "kts", "java", "dart", "swift", "go", "rs",
    "md", "mdx", "json", "yaml", "yml", "toml", "sql", "gradle", "xml", "html", "css", "scss", "vue",
    "svelte", "sh", "txt", "cfg", "ini", "lock", "properties", "plist", "c", "h", "cpp", "hpp", "m",
    "mm", "rb", "php", "cs", "env", "graphql", "proto", "csv", "png", "jpg", "svg",
}
# 파일 이름 끝 확장자 모양. 길이는 FILE_EXTS의 가장 긴 것을 따른다 (properties). 표에 없는 확장자는 뒤에서 코드 식별자로 거른다
_EXT = r"\.[A-Za-z][A-Za-z0-9]{0,%d}" % (max(len(e) for e in FILE_EXTS) - 1)

URL_RE = re.compile(r"(?<![A-Za-z0-9+.\-])[A-Za-z][A-Za-z0-9+.\-]*://\S+")
EMAIL_RE = re.compile(r"(?<![A-Za-z0-9_.+\-])[A-Za-z0-9_.+\-]+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)+")
# 경로 한 구간: 영문·숫자·기호, Next.js의 [id]·[...slug], @modal, $id. (shop)처럼 구간 전체가 괄호인 것(라우트 그룹)은 따로 받는다
_SEG = r"(?:[A-Za-z0-9_.\-@$]|\[[^\]\s/]*\])+"
_GROUP_SEG = r"\([^)\s/]+\)"
# 경로 후보: 백틱 내용, 확장자 있는 파일 이름, 슬래시가 든 경로 (영문·숫자·기호만 — 조사 앞에서 끊긴다)
PATH_RE = re.compile(
    r"`([^`\n]+)`"
    r"|(?<![A-Za-z0-9_\-./가-힣])([A-Za-z0-9_\-./]*[A-Za-z0-9_\-]" + _EXT + r")(?![A-Za-z0-9_])"
    r"|(?<![A-Za-z0-9_\-./])(" + _SEG + r"/(?:" + _SEG + "|" + _GROUP_SEG + r")(?:/(?:" + _SEG + "|" + _GROUP_SEG + r")?)*)"
)
# 파일 이름처럼 보이지만 파일이 아닌 흔한 표기
NOT_PATHS = {"e.g", "i.e", "etc", "vs", "node.js", "next.js", "vue.js", "nuxt.js", "react.js"}


def _read(path):
    """설정 파일 읽기 — BOM·비UTF-8이 섞여도 죽지 않는다"""
    try:
        return path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return ""


_INDEX = {}


def _index(root):
    """저장소의 이름 → 경로 색인. os.walk는 저장소마다 한 번만 돈다"""
    key = str(root)
    if key not in _INDEX:
        exact, lower = {}, {}
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
            for entry in sorted(filenames) + dirnames:
                rel = str(Path(dirpath, entry).relative_to(root))
                nfc = unicodedata.normalize("NFC", entry)       # macOS는 한글 이름을 풀어서(NFD) 저장한다
                exact.setdefault(nfc, []).append(rel)
                lower.setdefault(nfc.lower(), []).append(rel)
        _INDEX[key] = (exact, lower)
    return _INDEX[key]


def _walk_find(root, name, ignore_case=False):
    """파일·폴더 이름만 주어졌을 때 저장소에서 찾는다"""
    exact, lower = _index(root)
    name = unicodedata.normalize("NFC", name)
    hits = (lower.get(name.lower()) if ignore_case else exact.get(name)) or []
    return hits[:MAX_PATH_MATCHES]


def _inside(root, p):
    try:
        p.resolve().relative_to(root)
        return True
    except (ValueError, OSError):
        return False


def _listing(d):
    """폴더의 실제 이름 {NFC 이름: 디스크의 이름} (macOS는 한글 이름을 풀어서(NFD) 저장한다)"""
    try:
        return {unicodedata.normalize("NFC", n): n for n in os.listdir(d)}
    except (OSError, ValueError):
        return {}


def _disk_path(root, rel):
    """rel(조합형으로 쓴 경로)이 가리키는 디스크의 실제 경로. 없으면 None.
    리눅스는 이름을 바이트 그대로 견주므로, 디스크에 풀어 쓴(NFD) 한글 이름은 Path.exists()로 찾지 못한다.
    구간마다 폴더 목록과 조합형으로 맞춰 본다(대소문자는 그대로 가린다)"""
    cur, found = Path(root), False
    for seg in [s for s in unicodedata.normalize("NFC", rel).split("/") if s not in ("", ".")]:
        names = _listing(cur)
        if seg == ".." or seg not in names:
            return None
        cur, found = cur / names[seg], True
    return cur if found else None


def real_case(root, rel):
    """rel의 구간마다 실제 폴더 목록과 맞춰 본 경로. 대소문자만 다르면 실제 표기로 돌려주고, 없으면 None.
    macOS처럼 대소문자를 가리지 않는 파일 시스템에서도 틀린 표기를 알아보려는 것이다"""
    out, cur = [], Path(root)
    for seg in [s for s in unicodedata.normalize("NFC", rel).split("/") if s not in ("", ".")]:
        names = _listing(cur)
        if seg not in names:
            same = [n for n in names if n.lower() == seg.lower()]
            if len(same) != 1:
                return None
            seg = same[0]
        out.append(seg)
        cur = cur / names[seg]
    return "/".join(out) + ("/" if rel.endswith("/") and out else "")


MAX_WORD_LEN = 200
_LONG_WORD_RE = re.compile(r"\S{%d,}" % (MAX_WORD_LEN + 1))


def drop_long_words(text):
    """공백 없이 200자를 넘는 덩어리는 경로·URL·이메일이 아니다. 정규식이 길게 되짚지 않게 미리 뺀다"""
    return _LONG_WORD_RE.sub(" ", text or "")


def read_stdin():
    """표준 입력을 UTF-8로 읽는다. 잘못된 바이트는 �로 바꿔 죽지 않게 한다"""
    buf = getattr(sys.stdin, "buffer", None)
    if buf is None:
        return sys.stdin.read()
    return buf.read().decode("utf-8", "replace")


def _candidates(text, root=None):
    text = URL_RE.sub(" ", drop_long_words(text))
    text = EMAIL_RE.sub(" ", text)
    seen = []
    for m in PATH_RE.finditer(text):
        tick, fname, slashed = m.group(1), m.group(2), m.group(3)
        if tick is not None:
            cand = tick.strip()
            if re.search(r"\s", cand):      # 공백이 든 백틱은 명령·문장이지 경로가 아니다
                continue
        else:
            cand = (fname or slashed or "").strip().rstrip(".,)")
        if (not cand or cand in seen or len(cand) > MAX_PATH_LEN
                or re.fullmatch(r"[\d.]+", cand) or cand.lower() in NOT_PATHS):
            continue
        if cand.startswith("$"):                # $HOME/notes 같은 환경 변수
            continue
        if re.fullmatch(r"@[\w.\-]+/[\w.\-]+", cand):    # @types/node 같은 패키지 이름은 저장소에 있을 때만 경로
            try:
                if not (root and (root / cand).exists()):
                    continue
            except OSError:
                continue
        seen.append(cand)
    return seen


# 한글이 섞인 경로 후보 ("문서/가이드/설치.md에서"). 조사가 붙어 있으므로 존재하는 것만 쓴다
HANGUL_PATH_RE = re.compile(r"(?<![\w\-./])([\w\-./]*[가-힣][\w\-./]*)")
# 확장자 없이도 파일로 보는 이름
BARE_FILENAMES = {"Dockerfile", "Makefile", "Jenkinsfile", "Procfile", "Gemfile", "Podfile",
                  "Brewfile", "Vagrantfile", "Rakefile", "LICENSE", "CODEOWNERS"}


MAX_PARTICLE_LEN = 4
EXT_TAIL_RE = re.compile(r"^(.*" + _EXT + r")[가-힣]{1,%d}$" % MAX_PARTICLE_LEN)


def hangul_candidates(text, root, include_missing=False):
    """한글이 섞인 경로 중 저장소에 실제로 있는 것. 끝의 조사는 한 글자씩(4자까지) 떼며 맞춰 본다.
    include_missing이면, 못 찾았어도 확장자로 끝나는 모양(조사 뗀 것)은 돌려준다"""
    out = []
    for m in HANGUL_PATH_RE.finditer(URL_RE.sub(" ", drop_long_words(text))):
        word = m.group(1).rstrip(".,)")
        if "/" not in word and not re.search(_EXT, word):
            continue
        found_one = False
        cur, cut = word, 0
        while cur and cut <= MAX_PARTICLE_LEN:
            try:
                p = root / cur
                if ("/" in cur and p.exists() and _inside(root, p)) or \
                        ("/" not in cur and "." in cur and _walk_find(root, cur)):
                    if cur not in out:
                        out.append(cur)
                    found_one = True
                    break
            except OSError:
                break
            if not re.search(r"[가-힣]$", cur):
                break
            cur, cut = cur[:-1], cut + 1
        if include_missing and not found_one and re.search(r"[가-힣]", word):
            m2 = EXT_TAIL_RE.match(word)
            miss = m2.group(1) if m2 else (word if re.search(_EXT + "$", word) else None)
            # 없는 것은 파일 확장자로 끝날 때만 경로로 본다 (response.data를 → 코드 식별자)
            if miss and miss.rsplit(".", 1)[-1].lower() in FILE_EXTS and miss not in out:
                out.append(miss)
    return out


_BARE_LOWER = {n.lower(): n for n in BARE_FILENAMES}


def bare_file_candidates(text, root):
    """Dockerfile·Makefile처럼 확장자 없는 파일 이름 (대소문자 무시, 중복 제거)"""
    out = []
    seen = set()
    # 더 긴 이름의 일부(Dockerfile.dev, docker/Dockerfile)는 따로 뽑지 않는다. 뒤의 조사·마침표는 괜찮다
    for w in re.findall(r"(?<![A-Za-z0-9_./\-])[A-Za-z][A-Za-z0-9_\-]*(?![A-Za-z0-9_\-]|\.[A-Za-z0-9])", drop_long_words(text)):
        if w.lower() in _BARE_LOWER and w.lower() not in seen:
            seen.add(w.lower())
            out.append(w)
    return out


def existing_candidates(text, root):
    """모양으로는 경로인지 알 수 없지만 낱말 그대로 저장소에 있는 것 (.gitignore, build.gradle, go.mod, src/).
    점이나 슬래시가 든 낱말만 보고, 끝에 붙은 조사는 뗀다. 한글이 남는 낱말은 hangul_candidates가 맡는다.
    점과 슬래시만으로 된 낱말(./, ..., ../)은 경로 이름이 아니므로 뺀다"""
    out = []
    text = EMAIL_RE.sub(" ", URL_RE.sub(" ", drop_long_words(text)))
    for word in re.split(r"[\s,`'\"()\[\]<>“”‘’「」]+", text):
        word = re.sub(r"[가-힣]+$", "", word).rstrip(".,:;")
        if (len(word) < 2 or len(word) > MAX_PATH_LEN or word in out or not re.search(r"[./]", word)
                or re.fullmatch(r"[./]+", word) or re.search(r"[가-힣]", word) or word.startswith("/") or ".." in word
                or re.fullmatch(r"[\d.]+", word) or word.lower() in NOT_PATHS):
            continue
        try:
            if (root / word).exists() and _inside(root, root / word):
                out.append(word)
        except OSError:
            continue
    return out


def check_paths(text, root):
    """요청에 나온 경로·파일 이름이 저장소 안에 실제로 있는지"""
    results = []
    cands = _candidates(text, root)
    for c in (hangul_candidates(text, root, include_missing=True) + bare_file_candidates(text, root)
              + existing_candidates(text, root)):
        if c not in cands:                    # 출처가 달라도 같은 이름은 한 번만
            cands.append(c)
    cands = [c for c in cands if not any(o != c and o.startswith(c) and c.endswith("/") for o in cands)]
    for cand in cands:
        try:
            p = root / cand
            if p.exists() and _inside(root, p):
                results.append({"mention": cand, "exists": True, "found": [cand]})
                continue
            if cand.startswith("/") or ".." in Path(cand).parts:
                continue                      # 저장소 밖 경로는 다루지 않는다
            on_disk = _disk_path(root, cand)  # 디스크의 이름이 풀어 쓴 한글이어도 같은 경로다 (리눅스)
            if on_disk is not None and _inside(root, on_disk):
                results.append({"mention": cand, "exists": True, "found": [cand]})
                continue
            name = Path(cand).name
            found = _walk_find(root, name) or _walk_find(root, name, ignore_case=True)
            if "/" in cand:                   # 경로로 썼다면 끝부분이 맞는 것만
                tail = unicodedata.normalize("NFC", cand.strip("/")).lower()
                found = [f for f in found if unicodedata.normalize("NFC", f).lower().endswith(tail)] or found
            if (not found and "/" not in cand and cand.rsplit(".", 1)[-1].lower() not in FILE_EXTS
                    and cand.lower() not in _BARE_LOWER):
                continue                      # 없고 파일 확장자도 아니면 코드 식별자(response.data)로 본다
            results.append({"mention": cand, "exists": bool(found), "found": found})
        except OSError:
            continue
    return results


def _pkg_runner(d):
    """lock 파일로 러너를 정한다. 모노레포 하위 폴더는 lock 파일이 루트에 있으므로 위로 올라가며 찾는다"""
    cur = d.resolve()
    for _ in range(10):
        if (cur / "pnpm-lock.yaml").exists():
            return "pnpm"
        if (cur / "yarn.lock").exists():
            return "yarn"
        if (cur / "bun.lockb").exists() or (cur / "bun.lock").exists():
            return "bun run"
        if (cur / "package-lock.json").exists() or (cur / ".git").exists() or cur.parent == cur:
            break
        cur = cur.parent
    return "npm run"


def _commands_in(d):
    """폴더 하나의 설정 파일에서 검증 명령 후보를 찾는다"""
    cmds = []
    pkg = d / "package.json"
    if pkg.exists():
        try:
            data = json.loads(_read(pkg) or "{}")
            scripts = data.get("scripts") if isinstance(data, dict) else None
            if isinstance(scripts, dict):
                runner = _pkg_runner(d)
                for key in ("typecheck", "type-check", "lint", "test", "build"):
                    val = scripts.get(key)
                    if isinstance(val, str) and NPM_DEFAULT_TEST not in val:
                        cmds.append(f"{runner} {key}")
        except ValueError:
            pass
    if (d / "gradlew").exists():
        cmds += ["./gradlew test", "./gradlew build"]
    if (d / "pom.xml").exists():
        cmds.append("mvn test")
    pub = d / "pubspec.yaml"
    if pub.exists():
        tool = "flutter" if re.search(r"sdk:\s*flutter", _read(pub)) else "dart"
        cmds.append(f"{tool} analyze")
        if (d / "test").is_dir():
            cmds.append(f"{tool} test")
    if any((d / f).exists() for f in ("pyproject.toml", "pytest.ini", "setup.cfg")):
        has_tests = any(d.glob("tests/**/test_*.py")) or any(d.glob("tests/**/*_test.py")) \
            or any(d.glob("test_*.py"))
        if has_tests or (d / "pytest.ini").exists():        # tests/에 __init__.py만 있으면 후보로 내지 않는다
            prefix = "uv run " if (d / "uv.lock").exists() else ""
            cmds.append(f"{prefix}pytest")
    elif (d / "tests").is_dir():
        # 설정 파일 없이 tests/test_*.py만 있는 파이썬 프로젝트 — 테스트 파일이 가져오는 것으로 러너를 정한다
        files = sorted(d.glob("tests/**/test_*.py"))[:MAX_PY_TEST_FILES]
        heads = [_read(f) for f in files]
        if any(PYTEST_IMPORT_RE.search(h) for h in heads) or any(d.glob("tests/**/conftest.py")) \
                or (d / "conftest.py").exists():
            cmds.append("pytest")
        elif any(UNITTEST_IMPORT_RE.search(h) for h in heads):
            cmds.append("python3 -m unittest discover -s tests")
    if (d / "Cargo.toml").exists():
        cmds += ["cargo test", "cargo clippy"]
    if (d / "go.mod").exists():
        cmds += ["go test ./...", "go vet ./..."]
    mk = d / "Makefile"
    if mk.exists():
        targets = re.findall(r"^([\w\-]+):", _read(mk), re.MULTILINE)
        cmds += [f"make {t}" for t in ("lint", "test", "check") if t in targets]
    return cmds


def project_dirs(root, targets=()):
    """루트와, 대상마다 위로 올라가며 찾은 가장 가까운 프로젝트 폴더(설정 파일이 있는 곳)"""
    dirs = [root]
    for t in targets:
        p = root / t
        try:
            cur = p if p.is_dir() else p.parent
        except (OSError, ValueError):
            continue
        while _inside(root, cur) and cur != root:
            if any((cur / m).exists() for m in PROJECT_MARKERS):
                if cur not in dirs:
                    dirs.append(cur)
                break
            cur = cur.parent
    return dirs


def detect_verify_commands(root, targets=()):
    """루트와, 대상 경로에서 가장 가까운 하위 프로젝트의 검증 명령 후보.

    반환: [{"dir": ".", "cmd": "pnpm test"}, {"dir": "apps/web", "cmd": "pnpm test"}, ...]
    """
    out = []
    for d in project_dirs(root, targets):
        try:
            rel = "." if d == root else str(d.relative_to(root))
            out += [{"dir": rel, "cmd": c} for c in _commands_in(d)]
        except Exception:                      # 한 폴더 오류가 전체를 죽이지 않게
            continue
    return out


def find_root(explicit=None):
    """저장소 루트: --root > git 최상위 > 현재 폴더"""
    if explicit:
        return Path(explicit).expanduser().resolve()
    try:
        top = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True,
                             text=True, timeout=5)
        if top.returncode == 0 and top.stdout.strip():
            return Path(top.stdout.strip()).resolve()
    except (OSError, subprocess.SubprocessError):
        pass
    return Path.cwd().resolve()


def scan(text, root):
    root = Path(root).resolve()
    result = analyze_request(text)
    result["root"] = str(root)
    result["root_is_git"] = (root / ".git").exists()
    result["paths"] = check_paths(text, root)
    targets = [f for p in result["paths"] for f in p["found"]]
    result["verify_commands"] = detect_verify_commands(root, targets)
    return result


# ─────────────────────────────────────────────────────────────
# 출력
# ─────────────────────────────────────────────────────────────

# 작업 규칙 — 프롬프트 끝에 그대로 붙는 여섯 문장. 이 프롬프트만 받은 쪽도 같은 방식으로 일하게 한다.
# SKILL.md 4단계 형식과 글자 그대로 같아야 한다 (테스트로 확인)
WORK_RULES = (
    "고치기 전에 대상 파일과 관련 코드를 직접 읽고 원인이나 현재 구조를 확인한다. 읽지 않은 코드를 추측해서 고치지 않는다.",
    "완료 기준을 채우는 데 필요한 만큼만 바꾼다. 요청에 없는 정리·리팩터링·기능 추가는 하지 않는다.",
    "다 고친 뒤 완료 기준을 하나씩 '확인'에 적힌 방법으로 확인하고 검증 명령을 실제로 돌린다. 테스트를 통과시키려고 값을 끼워 맞추지 않는다.",
    "결과는 완료 기준별로 보고한다: 확인한 방법, 돌린 명령, 결과. 직접 확인하지 못한 기준은 못 했다고 쓰고 사용자가 무엇을 해 보면 되는지 적는다.",
    "대상 밖을 고쳐야 하거나 가정이 틀린 것 같으면 멈추고 묻는다.",
    "커밋·push·PR·배포·삭제는 사용자가 그 작업 이름을 들어 승인했을 때만 한다.",
)

# SKILL.md 4단계 코드 블록과 글자 그대로 같다 (테스트로 확인)
TEMPLATE = """요청 원문: (사용자가 쓴 말 그대로 — 되물어 받은 답은 / 로 이어 붙인다)
상황: (사용자가 쓰는 말로 — 지금 어디에서 무엇을 하면 어떻게 되는지, 어떻게 되면 되는지)
목표: (무엇을 하는지 한 문장)
대상: (실제로 존재하는 파일·모듈 경로)
완료 기준:
  - (사용자가 보게 될 결과) — 확인: (이 기준을 무엇으로 확인하는지)
  - (결과 2) — 확인: (확인 방법)
검증: (실제로 돌릴 명령)
제약: (지켜야 할 것 — 출처를 붙인다)
가정: (요청에 없어서 정한 것 — 사용자 확인 필요)
참고: (먼저 읽으면 좋은 코드·문서 위치)
작업 규칙:
""" + "\n".join("  - " + rule for rule in WORK_RULES)

# 영어 요청일 때의 작업 규칙 — WORK_RULES와 같은 뜻의 여섯 문장. SKILL.md '영어 요청일 때'와 글자 그대로 같다 (테스트로 확인)
WORK_RULES_EN = (
    "Before changing anything, read the target files and related code yourself and confirm the cause or the current structure. Do not change code you have not read.",
    "Change only what is needed to meet the done criteria. Do not clean up, refactor, or add features the request did not ask for.",
    "When finished, check each done criterion with the method in its 'check' and actually run the verify command. Do not bend values just to make tests pass.",
    "Report results per done criterion: how you checked, the command you ran, and the result. If you could not check a criterion yourself, say so and write what the user can try.",
    "If you need to change something outside the targets, or an assumption looks wrong, stop and ask.",
    "Commit, push, open a PR, deploy, or delete only when the user approves that action by name.",
)

# 영어 형식 — SKILL.md '영어 요청일 때' 코드 블록과 글자 그대로 같다 (테스트로 확인)
TEMPLATE_EN = """Original request: (the user's exact words — append answers to follow-up questions with / )
Situation: (in the user's everyday words — where, doing what, what happens now, and what should happen)
Goal: (what to do, in one sentence)
Targets: (file or module paths that actually exist)
Done when:
  - (what the user will see) — check: (how this criterion is checked)
  - (result 2) — check: (how to check)
Verify: (the command to actually run)
Constraints: (what must be respected — with its source)
Assumptions: (what was decided because the request did not say — needs user confirmation)
References: (code or docs worth reading first)
Work rules:
""" + "\n".join("  - " + rule for rule in WORK_RULES_EN)

# SKILL.md 1단계가 이 줄 이름들을 그대로 언급한다 (테스트로 확인)
LABELS = ("저장소 루트", "요청 언어", "요청에 있는 항목", "요청에 빠진 항목", "가리키는 말", "끝이 없는 표현", "새로 만드는 요청", "모호한 표현",
          "위험 작업 표현", "작업이 큼", "경로", "검증 명령 후보")


def to_text(r):
    out = []
    root_note = "" if r["root_is_git"] else "  ⚠ git 저장소 루트가 아님 — 위치가 맞는지 확인"
    out.append(f"저장소 루트: {r['root']}{root_note}")
    if r.get("lang") == "en":
        out.append("요청 언어: 영어  (SKILL.md '영어 요청일 때'의 형식과 문구로 쓴다)")
    out.append(f"요청에 있는 항목: {', '.join(r['present_fields']) or '없음'}  (키워드 기준, 확정 아님)")
    out.append(f"요청에 빠진 항목: {', '.join(r['missing_fields']) or '없음'}")
    if r["pointers"]:
        out.append(f"가리키는 말: {', '.join(r['pointers'])}  (무엇을 가리키는지 요청에 없음 — 요청의 다른 말로 알 수 없으면 묻는다. 저장소에서 찾은 문제가 그것이라고 짐작하지 않는다)")
    if r["open_ended"]:
        out.append(f"끝이 없는 표현: {', '.join(r['open_ended'])}  (어디까지 하면 끝인지 없음 — 범위와 끝낼 조건을 먼저 좁힌다)")
    if r["new_feature"]:
        out.append(f"새로 만드는 요청: {', '.join(r['new_feature'])}  (다 된 모습은 사용자만 안다 — 무엇이 보이면 끝인지 요청에 없으면 묻는다)")
    if r["vague"]:
        out.append(f"모호한 표현: {', '.join(r['vague'])}")
    if r["danger"]:
        out.append(f"위험 작업 표현: {', '.join(r['danger'])}  (키워드 기준 — 그 작업을 실제로 실행하라는 요청일 때만 위험 작업)")
    if r["too_big"]:
        why = f"목록 {r['numbered_items']}개" if r["numbered_items"] > MAX_NUMBERED_ITEMS else f"{r['length']}자"
        out.append(f"작업이 큼({why}) → 프롬프트를 나누는 것을 검토")
    for p in r["paths"]:
        if p["exists"]:
            extra = "" if p["found"] == [p["mention"]] else f" → {', '.join(p['found'])}"
            out.append(f"경로 '{p['mention']}': 있음{extra}")
        else:
            out.append(f"경로 '{p['mention']}': 저장소에서 못 찾음(경로가 아닐 수 있음)")
    cmds = [f"{c['cmd']}" if c["dir"] == "." else f"({c['dir']}에서) {c['cmd']}" for c in r["verify_commands"]]
    out.append("검증 명령 후보: " + (", ".join(cmds) or "찾지 못함") + "  (설정 파일 기준 — 실행 전 확인)")
    return "\n".join(out)


def _fail(msg):
    sys.stderr.write(f"[prompt_helper] {msg}\n")
    return 2


def version_mismatch(script):
    """SKILL.md가 넘긴 PROMPT_BUILDER_SKILL_VERSION이 SKILL_VERSION과 다르면 알릴 한 줄, 같거나 없으면 None"""
    want = os.environ.get("PROMPT_BUILDER_SKILL_VERSION")
    if want is None or want.strip() == str(SKILL_VERSION):
        return None
    return (f"{os.path.abspath(script)}은(는) 버전 {SKILL_VERSION}인데 SKILL.md는 버전 {want.strip() or '(빈 값)'}을 기대합니다 — "
            f"다른 설치본에서 온 스크립트입니다. 이 점검은 건너뛰고 SKILL.md의 직접 점검 목록으로 확인하세요. "
            f"SKILL.md와 스크립트를 같은 버전으로 다시 설치하면 고쳐집니다")


def main(argv):
    try:
        return _main(argv)
    except Exception as e:                     # 예상 못 한 오류도 1·2와 섞이지 않게 3으로 끝낸다
        print(f"단서를 뽑지 못했습니다(내부 오류: {type(e).__name__}). SKILL.md 1단계 표의 항목을 직접 점검하세요")
        return 3


def _main(argv):
    if len(argv) < 2 or argv[1] in ("-h", "--help"):
        print(__doc__)
        return 0
    for stream in (sys.stdout, sys.stderr):    # 로캘이 UTF-8이 아니어도 한글 출력에서 죽지 않게
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    mismatch = version_mismatch(__file__)
    if mismatch:
        print(mismatch)
        return 3
    mode, args = argv[1], list(argv[2:])
    if mode == "template":
        print(TEMPLATE_EN if "--en" in args else TEMPLATE)
        return 0
    if mode != "scan":
        return _fail(f"알 수 없는 모드: {mode}")

    as_text = "--text" in args
    args = [a for a in args if a != "--text"]
    explicit_root = None
    if "--root" in args:
        i = args.index("--root")
        if i + 1 >= len(args):
            return _fail("--root 뒤에 경로가 없습니다")
        explicit_root = args[i + 1]
        del args[i:i + 2]

    if args:                                   # 남은 인자는 요청 문장
        text = " ".join(args)
    elif sys.stdin.isatty():
        return _fail("요청이 비어 있습니다 — heredoc(<<'PROMPT_BUILDER_EOF')이나 인자로 넘기세요")
    else:
        text = read_stdin()
    if not text.strip():
        return _fail("요청이 비어 있습니다 — heredoc(<<'PROMPT_BUILDER_EOF')이나 인자로 넘기세요")

    root = find_root(explicit_root)
    if not root.is_dir():
        return _fail(f"저장소 루트가 폴더가 아닙니다: {root}")

    r = scan(text, root)
    print(to_text(r) if as_text else json.dumps(r, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
