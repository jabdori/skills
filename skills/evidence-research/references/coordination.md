# 실제 담당, 승인과 자원

## 누가 움직이고 있는지 먼저 확인한다

총괄이 최초 목표와 정본을 읽는다. `study.py next study`에서 목표별 실제 담당·미결·비용·남은 권한을 확인한다. `next`는 등록된 상태를 정리한다. 호스트를 조회하거나 작업을 실행하지는 않는다. 실제 담당이 없으면 우선순위가 높은 실행 가능 목표를 직접 맡는다. 권한 안에서 위임할 때는 해당 사용 환경에서 지원하는 전용 배정 도구와 회신 수단을 쓴다.

1. 실험 설계자, 구현자, 반론 담당, 독립 검토자, 추가 검산자, 화면 검토자, 수락자를 구분한다. 모델 수와 실제 독립성은 따로 확인한다. 여러 담당자가 같은 파일을 동시에 쓰지 않게 한다. 모델·도구가 바뀌면 기존 제약과 최신 정정을 먼저 넘긴다.
2. 업무별로 정확한 판, 승인된 자료 목록, 작업 범위와 금지, 실행할 수 있는 명령, 한도, 회수할 원자료, 완료 조건과 전달 경로를 준다. 가림이 필요할 때는 정답·다른 검토 의견·추정 원인은 제외한다. 대상 파일을 다시 확인하고, 역할만 부여한 상태에서 결과를 추정하지 않는다.
3. 총괄이 실행 시작 전에 예약하고, 호스트가 실제로 발급한 응답과 과제·배정 시도를 연결한다. 발급 결과가 불명인 경우 먼저 상태를 대조한다. 이전 작업이 살아 있거나 종료 근거가 없으면 새 실행을 보내지 않는다. 응답 유실, 실행 실패, 시간 초과, 자원 회수, 실제 종료를 구분한다.
4. 회신을 받으면 자료판, 실제 변경, 관찰, 원문 지지 범위, 미검증을 직접 대조한다. 수신과 품질 판정을 나눈다. 새 판을 승인할 때는 이전 판의 승인서를 재사용하지 않는다. [검토와 이견](review.md)에 따라 공통·단독 지적, 오탐, 설명·주석·접근성 영향, 검증 지적 자체의 오류를 분리한다.
5. 수신함이 비어도 목표표를 다시 본다. 회신·중단·압축·백업 직후에는 누가 어떤 결과를 기다리는지와 실제 실행 여부를 확인한다. 재개할 때 이전 담당과 지시의 효력이 유지되는지 보고 불필요한 재배정을 막는다.

## 오르카가 있는 경우

해당 세션의 `orca-cli`와 `orchestration` 운영 지침을 먼저 읽는다. 실행 파일·호스트·프로젝트·실행 권한과 본인에게 속한 Run을 확인한다. 명령은 설치된 버전의 도움말과 영수증을 우선한다. 지원되는 경우 과제 생성과 의존 순서, 감독형 배정, 결과 조회와 후속 재검토를 같은 Run의 실제 식별자에 연결한다.

- `task-list`는 과제, `worker-list`는 시도와 자원, `dispatch-show`는 해당 과제의 최근 배정이다. 마지막 배정 하나로 과거 시도를 대체하지 않는다. 목록은 다음 커서가 없을 때까지 읽는다. 시각이 늦게 도착한 이전 조회는 기존 상태를 되돌리지 않는다.
- 업무를 실제로 보내는 작업과 회신은 호스트의 권한과 지침을 따른다. 실제 호출 직전에 이전 시도, 한도와 권한부터 대조한다. 이전 실행 상태가 불확실하면 영수증과 본인의 실행 목록부터 본다. 다른 작업자의 터미널을 조작하거나 다른 세션의 수신함을 소모하지 않는다.
- [읽기 전용 조회](../scripts/orca_probe.py)는 지정한 실행 파일로 로컬 본인 Run의 자료만 한 번 수집한다. 스스로 새 작업을 띄우거나 감시를 반복하지 않는다. 다른 호스트의 상태는 그 호스트의 권한 있는 도구로 별도 검증한다.

```sh
python3 -IB "$S/scripts/orca_probe.py" --cli "$ORCA_PATH" --host orca --run "$RUN_ID" --generation 1
```

실행 파일은 해당 세션에서 확인한 값으로 지정한다. 바인딩이 없거나 조회 중 바뀌면 중단한다. 새로운 조회에 앞서 증가하는 조회 번호를 배정한다. `--run` 대신 `--pages pages.json`을 쓰면 미리 허용된 수집본을 오프라인으로 확인한다. 형식은 `run, observed, tasks, pages`이며 pages는 `cursor`와 `body`를 가진 배열이다. 첫 cursor는 null이고 이후에는 직전 응답의 nextCursor를 그대로 쓴다. 최초 원본은 권한 범위 안에서 별도 보존한다.

이 출력을 `snapshot`의 data와 files에 연결한다. `--host orca`로 기록한 배정은 전체 호스트 목록과 비교해야 한다. 과제 상태와 각 시도의 실제 실행·종료·회신은 따로 확인한다. 조회 누락, 같은 배정의 중복, 다른 Run 혼입, 조회 시점 역전, 등록되지 않은 시도와 증거가 없는 자원 회수를 확인한다. 현재 도구가 해당 실행 내역을 볼 수 없으면 대역 시험과 실제 운영을 분리한다.

### 한 번만 발급하는 로컬 작업

호스트에서 이미 감독 배정을 수행했다면 그 영수증만 연결한다. 별도 호출을 중복으로 실행하지 않는다. 호스트 명령을 직접 쓰는 대신 [발급 도구](../scripts/dispatch.py)를 선택할 수 있다. 이 도구는 소유자가 배정을 허용했고 버전에 맞는 지침을 확인했으며 **현재 로컬 조정자에 이미 연결된 Run**이 있는 경우에 한해, 한 번의 최초 배정만 지원한다. 재개·재배정·다른 호스트와 유실은 호스트의 전용 복구 절차를 따른다.

- 먼저 `task`의 files에 업무 명세의 정확한 파일을 고정하고, `launch`에 현재 Run과 host 값 orca를 둔다. 허용 모델만 models에 지정한다. 모델 이름의 직접 지정은 사용자 지시가 있을 때만 한다.
- 실제 승인권과 허용된 내용·대상을 별도로 확인한다. 승인 기록은 `attempt, run, agent, model, effort, expires, spec, owner, directory, head`가 있는 JSON이다. agent는 실제 설치 ID, model·effort는 지정되지 않았다면 null, expires는 시간대가 있는 유효 기한이다. spec은 명세 바이트, directory는 현재 실제 작업 경로의 파일시스템 바이트에 대한 SHA256, head는 이번 발급 직전 별도 확인한 기록판이다. 이 파일 자체가 권한을 만들어 주지 않는다.
- 같은 폴더에서 `python3 -IB "$S/scripts/dispatch.py" study L1 --cli "$ORCA_PATH" --expect "$HEAD_ID" --observed observed.json --permit permit.json --spec work.txt`로 확인한다. 확인만으로는 발급되지 않는다. 실제 배정까지 허용된 상황에서만 같은 명령에 `--send --receipt issued.json`을 붙인다. 필요한 경우 호스트의 작업 프롬프트 작성·배치 규칙을 먼저 적용한다.
- 발급 전에 submit 기록을 한 번 확정한다. 그 뒤 중단되면 실제 시작 전일 수도 있다. 새 시도를 보내지 말고 제출 기록·Run·호스트 영수증을 대조한다. 응답을 실제로 받으면 해당 운영 지침과 영수증의 다음 단계를 따른다. 수신과 종료, 검증과 회수는 각각 별도다. 원문 영수증에는 개인 정보가 있을 수 있으므로 보관·공유 권한을 확인한다.

## 장부에 기록할 사건

기본 키는 [공통 사건](operations.md)의 `id, kind, goal, by, text, refs, files`다. 아래 표의 내용은 별도의 `data` 객체에 둔다. 해당 목표·판이 등록돼 있어야 한다. 자료는 입력 파일 곁에 둔다. task와 launch도 가능한 경우 명세와 근거를 붙인다. 다른 운영 사건에는 원자료가 필수다. 실제 배정이 없는 업무에 담당자나 비용을 만들어 넣지 않는다.

| kind | data의 필드와 확인할 일 |
|---|---|
| task | `role, owner, deps, target, done`. 역할은 author, critic, reviewer, auditor, screen, operator, judge 중 하나다. 선행 과제 ID를 배열로 적는다. 검토 전에 대상 후보 ID를 고정한다. 대상이 없는 준비 작업은 null이다. |
| launch | `task, host, run, model, family, reserve, retry`. 과제 ID를 refs에도 넣는다. 승인된 모델과 예약할 단위별 자원을 선언한다. 최초 retry는 null, 재시도는 직전 시도 ID다. |
| signal | `attempt, remote, state, resource, model, family, source, time`. 시도 ID를 참조하고 실제 배정 ID를 remote에 연결한다. 상태는 running·reported·failed·unknown·stopped, 자원은 active·unknown·exited·released다. time에는 시간대를 포함한다. |
| collect | `attempt, disposition`. 최근 시도와 실제 회신 ID 둘 다 참조한다. 수신을 확인한 뒤 accepted·rejected·retry·cancelled로 정리한다. retry는 실패나 중지와 실제 종료·회수를 확인한 경우에 한한다. |
| cleanup | `attempt, time, state`. 해당 시도의 자원 종료나 회수를 별도 관찰로 연결한다. 단말별 사용 주체와 미사용 확인 없이 정리하지 않는다. |
| cancel | `task`. 착수 전이나 재시도 대기 중인 일만 별도 근거로 취소한다. 일시 정지와 취소를 구분한다. |
| charge | `reference, items`. 시도나 행동 예약 ID를 참조한다. 독립된 직접 비용은 null을 참조한다. 한 시도에 한 번만 합산한다. |
| reconcile | `charge, items`. 이전에 알려지지 않은 사용량만 새 영수증으로 보충한다. |
| budget | `authorization, limits`. 명시적으로 변경된 한도와 승인권자의 최신 지시를 참조한다. |
| snapshot | `host, run, generation, observed, complete, rows`. 각 행은 remote·state·resource다. 오르카 수집본에는 tasks·pages 및 행별 task가 추가된다. |
| board | `target, reports, findings, decision`. reports에는 독립적으로 수신한 과제 ID를 쓰고 refs에는 각 collect 사건 ID를 연결한다. 변경판의 검토와 추가 감사는 같은 입력 범위와 실제 검토판으로 대조한다. |

source는 unspecified, configured, admitted, provider, observed 중 실제 확인 수준에 맞춘다. 모델·판·요청 강도·승인 계열·실제 수신 구간·작업 단말은 원자료로 대조한다. 설정·허용·공급자 표시는 실측으로 세지 않는다. 최소 계열 수는 observed인 검토 역할에서만 센다. 역할과 실제 사람이 같은지, 타인이 대신 입력한 이름인지는 직접 확인해야 한다. 한 명이 여러 역할을 겸했다면 서로 독립적인 검사로 합산하지 않는다.

검토 지적 하나는 `id, reports, verdict, evidence, reason`을 쓴다. reports는 이 지적을 실제로 낸 과제들의 부분집합, evidence는 첨부한 판정 자료의 SHA256이다. confirmed·unresolved는 미결이다. 새 board에서 지우지 않고 종전 board를 참조하고 새 근거로 fixed 또는 false_positive 여부를 정한다. advice는 비차단 제안이다. 검토 대상의 수정을 지적한 검토자도 검토문을 다시 낸다. review 사건·최종 판단과 실제 적용에는 같은 판의 board ID를 참조한다.

## 자원과 외부 행동

- calls, input_tokens, output_tokens, micros, millis, disk_bytes를 필요한 단위에 맞춰 쓴다. 금액은 통화가 같은 백만분의 1 단위만 더한다. 순간 최대치와 누계를 섞지 않는다. 모델 요청, 배정, 공급자 시도와 재시도 중 무엇을 세었는지 원문에 쓴다. 예약·실측·청구를 분리한다. 미보고는 null, 실측 0만 0이다. 한도·초기화 시각·지연·디스크·임시 자료 회수 내역과 실제 비용을 확인한다.
- 허용된 행동을 예약하기 전 최종 승인자에게서 받은 실제 근거를 `consent`로 연결한다. data는 `target, action, destination, expires, requires`다. 대상판과 선행 검사 ID를 지정한다. `grant`는 동일한 키와 `authorization`에 해당 consent ID를 쓰고 참조한다. `revoke`는 grant ID를 참조한다.
- `intent`에는 `grant, action, destination, target, key, reserve`를 적는다. **실제 호출 직전** 현재 지시·승인·대상·판·권한·예산·선행 조건·중복과 수신자를 다시 대조한다. `receipt`는 `intent, key, status`를 담는다. confirmed, unknown, not_performed를 구분한다. 불명은 추가 발송을 막고 원천 상태에서 확인한다. 실제로 수행되지 않았다는 근거가 있어야 새 승인과 새 키로 다시 시도한다.
- `launch`와 `intent`는 장부에 예약만 한다. **장부 명령 자체에는 발송이나 권한 발급 기능이 없다.** 예약 뒤 실제 호스트를 사용하고 즉시 결과를 결속한다. 프로그램 밖에서 가능한 별도 동작을 완전히 차단하려면 그 호스트의 실행 경로에서도 이 계약을 강제해야 한다.
