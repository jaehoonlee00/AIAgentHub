---
id: T-053
title: M2 통합 검증 보고와 시연 절차
role: qa-engineer
status: todo
phase: 5
milestone: M2
depends_on: [T-048, T-049, T-050, T-051, T-058, T-063, T-068, T-069, T-075, T-076]
owns: [docs/prd/m2-verification.md, docs/prd/m2-demo.md, evals/]
---

## 목표

M2의 수용 기준 19개가 실제로 채워졌는지 병합된 `main`에서 한 번에 돌려 확인하고, 사람이 따라 할 시연 절차를 쓴다. 실모델 기준의 판정은 T-054가 이 보고에 이어 적는다.

## 산출물

- `docs/prd/m2-verification.md`: 기준마다 돌린 명령, 결과, 근거(시험 파일, 기록). 자동 기준(AC-M2-01~12, AC-M2-19의 13개)과 시연 기준(AC-M2-13)을 채우고, 실모델 기준의 자리는 비워 둔다.
- AC-M2-13: 진짜 Langfuse(`make up-langfuse`)에서 AC-M2-12의 두 세션을 열어 정의의 id와 판이 화면에 보이는지, id나 판으로 그 정의를 쓴 실행을 화면이나 API에서 찾을 수 있는지 확인한다. 하네스가 실제로 보낸 `context_version` 키가 찾아지는지는 설계가 확인하지 못한 것이다(`docs/architecture/m2.md` 10절). 화면을 찍어 `/mnt/project-files/t-053/`에 둔다.
- `docs/prd/m2-demo.md`: Q1~Q8의 대화, 정의를 바꿔 답이 따라 바뀌는 것, 전용 신청의 통과와 거부, 트레이스에서 정의를 찾는 것을 보여 주는 절차.
- `docs/architecture/m2.md` 10절의 "확인하지 못한 것"마다 어느 작업이 무엇으로 확인했는지, 남은 것은 무엇인지의 표.
- 종단 시험 사이의 빈 곳(수용 기준에 시험 파일이 없거나 기준의 일부만 보는 곳)을 메운다.

## 완료 기준

- 새로 복제한 `main`에서 `make check`, `make check-integration`, `make e2e`가 통과하고 요약 줄이 보고에 있다.
- 19개 기준마다 "통과", "실패", "T-054가 판정" 가운데 하나가 근거와 함께 있다. 실패가 있으면 고치지 않고 `docs/backlog/inbox/`에 제안하고 조정자에게 알린다.
- `code-reviewer` 검토를 받았다.

## 참고

- 사람이 해 주면 좋은 확인 하나(없어도 막히지 않는다): 클라우드 세션 밖의 컴퓨터에서 `.env`에 `MODEL_BASE_URL`, `MODEL_NAME`, `MODEL_API_KEY`를 넣고 `make up`만으로 실제 모델에 닿는지는 아무도 확인하지 못했다. 에이전트는 키의 값이 없어 돌릴 수 없다(T-030의 제안). 사람이 아래를 돌리고 끝난 상태와 결과 파일의 이름을 알려 주었으면 보고에 적고, 아니면 "확인하지 못한 것"에 남긴다.

  ```
  cp .env.example .env    # MODEL_* 셋을 채운다
  make up
  uv run --all-packages python -m evals.real_model.run
  make down
  ```

- 가짜 모델로는 같은 길을 `make e2e`가 확인한다.
- `evals/demo/show.py`의 감사 기록 보기는 호출 id가 목록으로 남은 기록(`X-Tool-Call-Id` 헤더가 둘 이상인 호출)도 `call_id None`으로 찍어, 헤더가 없던 호출과 같아 보인다. 시연 절차를 쓸 때 `record.raw`의 값을 보이게 고친다(PR 79의 검토에서 나온 제안).

## 결과

(끝낼 때 채운다)
