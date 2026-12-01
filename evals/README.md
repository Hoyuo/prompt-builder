# 평가 도구

README의 "평가 결과"를 다시 만들어 볼 수 있게, 그때 쓴 도구와 평가 자료를 모아 둔 폴더입니다. 모델이 쓴 원본 기록(`*.jsonl`)은 넣지 않았으므로, 결과를 다시 보려면 아래 절차로 새로 돌려야 합니다.

**알아 둘 점**

- 하네스가 헤드리스 모드(`claude -p`)에서 Bash·Edit·Write를 미리 허용해 둡니다. 그래서 대화형에서 권한을 묻는 절차는 평가하지 않았습니다.
- 모델을 부르는 것은 `eval_turn.sh`와 `e2e_exec.sh` 둘뿐입니다. 나머지는 파일만 읽고 쓰므로 비용이 들지 않습니다.
- 속사정과 답은 결과를 보기 전에 정합니다. 채점은 스킬을 고친 쪽이 아니라 별도 검토자가 합니다. 검토자에게는 속사정 표와 대화 기록만 줍니다.

## 준비

저장소 루트에서 실행합니다. `claude` CLI, `git`, `uuidgen`, `timeout`(macOS는 `brew install coreutils` 후 `gtimeout`을 `timeout`으로 연결)이 필요합니다.

```bash
export EVAL_MODEL=claude-opus-4-6      # 평가할 모델. 꼭 지정해야 합니다 (기본값 없음)
export EVAL_DIR=$PWD/evals/.work       # 작업 폴더. 생략하면 ./evals/.work (git이 무시합니다)
export EVAL_EFFORT=low                 # 선택. 실행 강도(low, medium, high, xhigh, max). 생략하면 모델의 기본값
```

작업 폴더의 상위 폴더에 `AGENTS.md`나 `CLAUDE.md`가 있으면(예: 홈 폴더에 둔 개인 지시 파일) 평가용 세션이 그 파일도 읽을 수 있습니다. "묻지 말고 진행하라" 같은 지시가 섞이면 스킬이 되묻는 행동이 달라져 결과가 흐려집니다. 그런 파일이 있으면 `EVAL_DIR`을 그 바깥으로 지정하세요(예: `export EVAL_DIR=/tmp/prompt-builder-eval`).

## 폴더

| 폴더 | 내용 |
|---|---|
| `scripts/` | 평가 도구 (아래 표) |
| `truths/` | 속사정 표. 요청마다 사용자가 실제로 겪는 일과, 물으면 하는 답을 결과를 보기 전에 적어 둔 것. `ledger.md`의 사례는 미리 적은 답 파일이 없고, 스킬의 질문을 보고 표에서 꺼내 답함 |
| `replies/` | 2턴에서 사용자 역할로 보내는 답 (`shop/`, `todo/`, `exec/`). `round1/`은 앞선 시험에서 쓴 답 |
| `results/RESULTS.md` | 2차 평가 결과 요약 |
| `results/RESULTS-2026-12-01.md` | 수정 뒤 확인 평가(따로 떼어 둔 8건) 결과 |
| `results/RESULTS-2026-12-01-ledger.md` | 절차 문구를 고치기 전과 뒤를 가계부 앱 7건으로 견준 결과 |

## 도구

| 파일 | 하는 일 | 모델 호출 |
|---|---|---|
| `make_eval_fixtures.py` | 쇼핑몰 프런트엔드에 문제를 심은 임시 저장소를 만들고 스킬을 `.claude/skills/`에 설치 | 없음 |
| `make_todo_fixtures.py` | 처음 보는 저장소(할 일 앱) g1~g9를 같은 방식으로 만듦 | 없음 |
| `make_ledger_fixtures.py` | 세 번째 저장소(가계부 앱) m1~m7. 2026-12-01 확인 평가에서 드러난 약점의 유형마다 사례를 하나씩 둠 | 없음 |
| `make_py_fixture.py` | 실행 비교용 파이썬 저장소(`make test`가 돎). 스킬 폴더 자리에 `-`를 주면 스킬 없이 만듦 | 없음 |
| `eval_turn.sh` | 한 턴을 여러 저장소에서 동시에 실행. 1턴은 `/prompt-builder <요청>`, 2턴부터는 `replies/`의 답을 보냄 | 있음 |
| `e2e_exec.sh` | 스킬 없는 저장소에서 글(요청 그대로 또는 만들어진 프롬프트)만 주고 실제로 실행시킴 | 있음 |
| `eval_show.py`, `eval_brief.py` | 한 턴의 결과를 사람이 읽기 좋게 보여 줌 (전문 / 요약) | 없음 |
| `eval_metrics.py` | 셀 수 있는 것을 셈: 프롬프트가 나왔는지, 칸이 다 있는지, 기준마다 확인이 있는지, 가정 수, 작업 규칙 유지 등 | 없음 |
| `extract_prompt.py` | 답에서 프롬프트 코드 블록만 뽑아 파일로 씀 | 없음 |
| `hidden_check.py` | 실행 비교 뒤, 저장소 밖에 둔 검사로 실제로 고쳐졌는지 확인 (cart, date, badge, login) | 없음 |
| `collect_for_grading.py` | 요청마다 대화(사용자 말과 스킬의 답)를 모아 채점 자료를 만듦 | 없음 |
| `transcript.py` | 실행 기록(jsonl)에서 실제로 돌린 명령·출력과 마지막 답을 뽑음 | 없음 |

## 사례 구분

| 이름 | 뜻 |
|---|---|
| `e1`~`e8` | 개발용. 스킬을 고치면서 본 사례 |
| `h1`~`h8` | 따로 떼어 둔 사례. 스킬을 고칠 때 보지 않고 확인용으로만 씀 |
| `n1`~`n4` | 영어 요청 |
| `k1`~`k6` | 새 요청. 결과를 본 뒤 고친 것을 다시 확인하려고 새로 정한 요청 |
| `g1`~`g8` | 처음 보는 저장소(할 일 앱). 쇼핑몰에서 나온 실패에 맞춰 고친 것이 다른 앱에서도 통하는지 확인 |
| `g9` | 할 일 앱에 나중에 더한 사례. 같은 말로 설명되는 곳이 둘일 때 묻는지 확인 |
| `m1`~`m7` | 가계부 앱. 끝낼 수 없는 일, 증상 후보가 둘, 아무도 모르는 바깥 결정, 여러 파일을 고쳐야 하는 새 기능, 예를 들지 않은 버그, 후보가 하나뿐인 버그, 영어 요청 |
| `r1`~`r3` | 실행 비교(파이썬 저장소). 요청 그대로 실행한 것과 스킬이 만든 프롬프트로 실행한 것을 비교 |

`make_eval_fixtures.py`는 위 말고도 반복 측정용 저장소(`x*`, `y*`)를 함께 만듭니다. 이름을 셋째 인자로 주면 그것만 만듭니다. 어느 사례가 어느 속사정인지는 `truths/`를 보십시오.

## 한 번 돌리는 절차

예로 쇼핑몰 사례 `e1 e2 h1`을 돌립니다. 모든 명령은 저장소 루트에서 실행합니다.

```bash
# 1. 저장소 만들기 (스킬은 지금 작업 트리의 skills/prompt-builder를 복사합니다)
python3 -B evals/scripts/make_eval_fixtures.py skills/prompt-builder "$EVAL_DIR/fx" e1,e2,h1
mkdir -p "$EVAL_DIR/replies" && cp evals/replies/shop/*.txt "$EVAL_DIR/replies/"

# 2. 1턴: 스킬이 묻는지 확인 (모델 호출)
sh evals/scripts/eval_turn.sh 1 e1 e2 h1
python3 evals/scripts/eval_show.py 1 e1 e2 h1

# 3. 2턴: 속사정에 맞춘 사용자 답을 보내고 프롬프트를 받음 (모델 호출)
sh evals/scripts/eval_turn.sh 2 e1 e2 h1
python3 evals/scripts/eval_show.py 2 e1 e2 h1

# 4. 셀 수 있는 것 세기
python3 evals/scripts/eval_metrics.py "$EVAL_DIR/out" e1 e2 h1

# 5. 채점 자료 만들기. 이 파일과 truths/의 속사정 표만 별도 검토자에게 줍니다
#    (zsh는 "$EVAL_DIR:e1"의 :e를 변수 수식어로 읽으므로 중괄호를 꼭 씁니다)
python3 evals/scripts/collect_for_grading.py "${EVAL_DIR}/grading.md" "${EVAL_DIR}:e1,e2,h1"
```

처음 보는 저장소는 1단계에서 `make_todo_fixtures.py`와 `replies/todo/`를 씁니다. 답이 여러 턴이면 `eval_turn.sh 3 …`처럼 이어 갑니다.

## 실행 비교

요청 그대로 실행한 것과 스킬이 만든 프롬프트로 실행한 것을 비교합니다. 사례는 `truths/exec.md`의 r1~r3입니다.

```bash
# 스킬로 프롬프트 만들기: 저장소를 만들고 요청을 적은 뒤 1·2턴을 돌림
python3 -B evals/scripts/make_py_fixture.py skills/prompt-builder "$EVAL_DIR/fx/r1"
printf '%s' '이거 버그났어' > "$EVAL_DIR/fx/r1/.request.txt"      # r2, r3의 요청은 truths/exec.md
mkdir -p "$EVAL_DIR/replies" && cp evals/replies/exec/*.txt "$EVAL_DIR/replies/"
sh evals/scripts/eval_turn.sh 1 r1 && sh evals/scripts/eval_turn.sh 2 r1

# 두 갈래의 글을 준비하고 (스킬 없는 저장소에서) 실행
mkdir -p "$EVAL_DIR/e2e/raw" "$EVAL_DIR/e2e/built"
cp "$EVAL_DIR/fx/r1/.request.txt" "$EVAL_DIR/e2e/raw/r1.txt"
python3 evals/scripts/extract_prompt.py "$EVAL_DIR/out/r1.t2.jsonl" "$EVAL_DIR/e2e/built/r1.txt"
sh evals/scripts/e2e_exec.sh raw r1
sh evals/scripts/e2e_exec.sh built r1

# 채점: 사례와 검사 이름은 r1=login, r2=badge, r3=date
python3 -B evals/scripts/hidden_check.py "$EVAL_DIR/e2e/raw/repo/r1" login
python3 -B evals/scripts/hidden_check.py "$EVAL_DIR/e2e/built/repo/r1" login
```

## 한계

- 사용자 역할의 답은 미리 적어 둔 것이라, 스킬의 질문이 달라지면 어긋날 수 있습니다. 어긋난 사례는 결과에서 따로 적습니다.
- 저장소가 셋, 모델이 하나(Opus 4.6)였습니다. 다른 모델로 돌리면 결과가 달라질 수 있습니다.
- 헤드리스에서 도구를 미리 허용하므로 권한 확인 흐름은 평가하지 않았습니다.
