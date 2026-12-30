# 에이전트 스킬

[English](README.md)

| 스킬 | 사용할 때 |
| --- | --- |
| [근거 기반 연구와 검증](skills/evidence-research/SKILL.md) | 대안을 비교하고 원자료로 판단을 검증하거나, 변경이 실제 사용에 도움이 됐는지 확인할 때 |
| [독립 제작과 비교](skills/independent-production/SKILL.md) | 같은 자료를 여러 제작자에게 따로 전달해 웹사이트와 브랜드 로고를 만들고 실제 사용 조건에서 비교할 때 |

## 설치

사용할 프로젝트 폴더에서 원하는 스킬의 [skills.sh CLI](https://skills.sh/docs/cli) 명령을 실행하세요.

```sh
npx skills add jabdori/skills --skill evidence-research
```

```sh
npx skills add jabdori/skills --skill independent-production
```

두 스킬의 목록만 보려면 `npx skills add jabdori/skills --list`를 실행하세요. 특정 에이전트를 지정하려면 설치 명령 뒤에 `-a codex` 또는 `-a claude-code`를 붙입니다. 현재 사용자의 여러 프로젝트에서 쓰려면 `-g`를 추가할 수 있습니다.

## 근거 기반 연구와 검증

결정할 문제와 사용할 수 있는 자료부터 알려 주세요. 계획을 요청하면 첫 실험의 결과에 따라 어떤 설계를 채택하고 어떤 일을 생략할지 제시합니다. 원인에 따라 선택이 달라질 때는 더 작은 질문을 먼저 풀고 원래 결정으로 돌아갑니다. 적용까지 맡기면 실제 사용에서 드러난 문제로 해당 가정을 다시 검토합니다.

```text
$evidence-research 새 접수 절차를 도입할지 판단해 줘.
같은 사례에서 기존 방식과 비교하고, 개선된 경우와 악화된 경우를 따로 보여 줘.
누락된 관측과 자료로 확인할 수 있는 범위를 밝혀 줘. 이번에는 읽기만 해 줘.
```

연구와 개발을 함께 계획하려면 다음처럼 요청할 수 있습니다.

```text
$evidence-research 접수 대기 시간을 줄이는 설계와 실험 계획을 만들어 줘.
이번에는 계획까지만. 실험 결과가 다르면 무엇을 바꾸고,
현장에서 다시 문제가 생기면 어떤 판단부터 재검토할지도 알려 줘.
```

[연구 결정서](skills/evidence-research/assets/decision.md)에 결과를 보기 전 판단 기준을 남기고, [인계 양식](skills/evidence-research/assets/handoff.md)에 미결 조건과 승인 범위를 정리할 수 있습니다. 선택 사항인 [검산 도구](skills/evidence-research/references/checks.md)는 파일의 판과 비교 결과, 검토 기록을 로컬에서 대조합니다. 검산을 통과해도 주장의 진위와 실제 실행 권한은 따로 확인해야 합니다.

### 3.2.0 후보에서 다음 연구 고르기

[총괄의 판단](skills/evidence-research/SKILL.md)에서 처음 목표와 이전 결정을 확인합니다. 원자료를 보기 전에 결과에 따라 달라질 작업까지 함께 맡기지 않습니다. 두 곳의 결과가 잘못됐을 때는 어디서 처음 어긋났는지 대조해 공통 변경과 국소 변경을 구분합니다. [판단 사례와 반대 조건](skills/evidence-research/references/framing.md)과 [인계 양식](skills/evidence-research/assets/handoff.md)에 무엇을 생략했고 언제 다시 열지 남기는 방법이 있습니다.

### 3.1.0에서 진행 중 추가 요청을 받았을 때

[추가 지시 전후](skills/evidence-research/references/continuity.md)에 `study.py next`로 기존 목표, 실제 담당과 회수할 판단을 확인합니다. 독립적인 일은 계속하고, 중지·대기 중인 일은 재개 조건을 보존합니다. [남은 업무의 자원 수요](skills/evidence-research/references/coordination.md#남은-일의-자원-예측)는 인력과 기기 사용 시간, 비용, 저장 공간 등 각 연구에서 정한 단위로 비교할 수 있습니다. 도구는 단가를 가정하거나 권한을 변경하지 않습니다.

### 독립 검토와 판정

[3.0.0의 수락 조건](skills/evidence-research/references/acceptance.md)은 운영 장부에서 자체 검증만으로 전체 완료를 처리하지 않습니다. 비교 실험과 제품은 각각 정식 검토자 두 명 이상, 반론 담당과 별도 검산 담당이 필요합니다. 이전 판의 기록은 읽을 수 있습니다. 원래 장부를 보존하고 `lead.py upgrade`로 새 사본에서 검토 조건과 미결을 다시 엽니다. 새 검토를 요청할 권한이 없으면 검토 상태를 미확인으로 남깁니다.

### 총괄 운영과 복원

[운영 절차](skills/evidence-research/references/pipeline.md)는 최초 지시를 목표별로 연결하고, 사람이 직접 쓴 서술과 실제 검증 이력을 같은 판에서 읽게 합니다. 작업 전후에 [운영 대조표](skills/evidence-research/references/coverage.md)로 빠진 책임을 확인합니다.

| 판단할 일 | 확인할 자료 |
|---|---|
| 누가 맡았고 누가 실제 결과를 검토했는가 | [배정, 검토, 한도와 승인](skills/evidence-research/references/coordination.md) |
| 연구 결과를 다시 계산하고 새 표본인지 확인할 수 있는가 | [연구별 검산](skills/evidence-research/references/reproduction.md) |
| 검토판이 실제 사용됐고 다시 복구할 수 있는가 | [적용판·인수·백업과 복원](skills/evidence-research/references/release.md) |

새 연구의 기본은 `start`와 별도 보관한 목표 목록입니다. 구판 장부는 기존 검사를 유지한 채 운영 기준을 연결할 수 있습니다. 선택형 호스트 연결은 사용자가 허용한 로컬 실행에 한정합니다. 스킬 설치나 기록 작성만으로 외부 작업을 실행하지 않습니다.

연구 기간이나 규모에 관계없이 최초 지시·정정·반례·실패·기각·판정·실사용을 연결해 보존합니다. 짧은 변경도 이전 판단에 영향을 줬다면 남깁니다. 쓰기를 허용한 연구에서는 기존 정본을 먼저 확인하고, 없으면 별도 비공개 위치에 [연구 장부](skills/evidence-research/references/operations.md)를 만듭니다. 읽기 전용 검토는 자료를 수정하지 않습니다.

[로컬 장부 도구](skills/evidence-research/scripts/study.py)는 Python 3.9 이상의 표준 라이브러리만 사용합니다. 입력을 추가하면 목표와 다음 행동을 보는 `RESEARCH.md`를 갱신합니다. 이전판과 지문을 대조하고, 미결 목표·열린 반론·판 불일치를 검사하며 백업을 새 위치에 복원할 수 있습니다. 기록과 원자료는 스킬 폴더와 배포물 밖에 보관하세요.

### 한 원본으로 여러 환경 관리

이 저장소의 `skills/evidence-research`만 편집합니다. 우선 [설치 비교 도구](tools/sync_research.py)로 차이를 확인하세요. 아래 경로는 예시입니다. 사용자 설치본은 기본 설정을 따르고, 독립 프로젝트는 목록에서 프로젝트용으로 구별하며 직접 지정할 때만 본문을 읽게 설정합니다.

```sh
python3 -IB tools/sync_research.py --user "$HOME/.codex/skills/evidence-research" --project "./my-project/.codex/skills/evidence-research"
```

필요한 대상만 지정해도 됩니다. 비교는 파일을 바꾸지 않습니다. 종료 코드 0은 일치, 1은 변경 예정, 2는 오류입니다. 차이를 검토하고 같은 명령 뒤에 `--apply`와 비교에서 나온 `seal` 값을 붙이면 그 판만 설치합니다. 다시 비교해 일치를 확인합니다. 연구 근거를 동기화하거나 임의의 파일을 정리하지 않습니다. 한 환경에 동명 스킬이 둘 보이면 목록에서 원하는 설치 경로를 직접 고르세요.

## 독립 제작과 비교

[사이트 제작 기준](skills/independent-production/references/website.md) · [로고 제작 기준](skills/independent-production/references/logo.md)

### 이렇게 요청하세요

기획서가 있으면 첨부하세요. 기존 자료에 없는 정보 중 결과를 바꾸는 부분만 추가로 알려 주면 됩니다. 도구별 호출 방식에 맞춰 스킬 이름을 사용하세요.

**사이트 신규 제작**

```text
$independent-production 첨부한 제품 원문과 상용 사이트 조사 자료로 정식 출시 시점의
한영 공식 사이트를 두 모델에 독립적으로 맡겨 줘. PC와 모바일에서 주요 흐름을
비교하고 각각의 실행본과 소스를 줘. 공개하지 말고 로컬에서 보여 줘.
```

**공통 로고**

```text
$independent-production 이 브랜드의 공통 심벌을 만들어 줘.
브라우저 탭 16px, 앱 아이콘, 밝고 어두운 배경에서 비교하고
같은 사이트 상단에 대입해서 보여 줘. 편집 가능한 원본도 남겨 줘.
```

**기존안 개선**

```text
$independent-production 선택한 사이트와 로고를 유지하고 첨부한 영상의
메뉴 문제를 고쳐 줘. 같은 화면 크기에서 변경 전후를 비교해 줘.
```

### 준비할 정보

| 구분 | 알고 있는 만큼 제공할 내용 |
| --- | --- |
| 공통 | 제품명과 정확한 표기, 고객, 해결할 문제, 기대하는 변화, 원문과 필수 제약 |
| 사이트 | 기준 시점, 필요한 범위와 언어, 주요 사용자 행동, 기능·가격·공식 주소 자료 |
| 로고 | 심벌과 이름 조합의 용도, 최소 크기, 배경, 실제로 쓸 매체와 파일 형식 |
| 신규 | 제작자에게 전달할 수 있는 원문과 참고 자료, 이미 승인된 필수 자산 |
| 개선 | 기준 파일과 버전, 유지할 부분, 바꿀 문제와 재현 조건 |
| 비교 | 후보 수, 지정할 모델이나 도구, 레퍼런스에서 비교할 점, 공개 허용 범위 |

### 실행과 한계

스킬은 조율자가 사용합니다. 새 세션과 작업 공간을 분리할 수 있는 환경에서 모델별로 따로 제작하고, 완성본을 같은 조건에서 확인합니다. 분리가 어려우면 다른 환경에 전달할 의뢰문만 만들거나 단일 제작으로 진행할 수 있습니다. 스킬을 설치해도 모델이 자동으로 연결되거나 전역 권한이 바뀌지 않습니다.

선택 사항인 [자료 준비 도구](skills/independent-production/references/packets.md)는 Python 3.9 이상에서 외부 패키지 없이 동작합니다. 지정한 파일만 복사하고 모델마다 목표와 자료 목록의 순서를 달리해 의뢰문을 작성합니다. 파일 검사값으로 원본과 사본의 일치를 확인할 수 있습니다. 실행 환경의 접근 차단과 실제 모델 확인은 별도로 필요합니다.

프로젝트별 문서, 이전 작업, 조사 이미지와 만들어진 의뢰 묶음은 개인 작업 공간에 두세요. 제출한 원본을 각각 보존하고, 사용할 안의 선택과 외부 공개 결정을 구분합니다.

## 개발

저장소 최상위 폴더에서 Python 3.9 이상으로 두 스킬의 시험을 함께 실행할 수 있습니다.

```sh
python3 -B -m unittest discover -s tests -v
```
