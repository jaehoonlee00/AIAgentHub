"""신청 번호 하나로 기록 넷을 잇는다(contracts/approvals/README.md의 "기록을 잇는 방법").

    python -m aiagenthub_evals.transfer_trail TRQ-7K2M9QXA --user lead-park \\
        --audit-log audit.log --decision-log decisions.jsonl --approval-log approvals.jsonl

신청 줄은 승인 창구에서 읽는다. --user는 그 신청을 볼 수 있는 사람(보내는 부서의 예산 책임자)이다.
단계 2에서는 --user 대신 그 사람의 로그인 토큰이 든 파일을 --token-file로 준다.
기록 파일 셋은 컨테이너에서 꺼내 온 것을 준다. 이어지지 않는 데가 있으면 1로 끝난다.

| 무엇 | 어디 | 무엇으로 잇나 |
|---|---|---|
| 신청과 결정, 실행의 결과 | 신청 줄 | 신청 번호 |
| 도구 경계를 지난 호출 | 게이트웨이의 감사 기록 | 신청 줄의 call_id |
| 정책과 행동 계약의 판정 | 검사 서비스의 판정 기록 | 신청 줄의 call_id |
| 승인과 거절의 시도와 결과 | 승인 창구의 기록 | 신청 번호, 받아들인 결정은 decision_id |
| 트레이스의 도구 호출 | 스팬의 aiagenthub.call_id | 신청 줄의 call_id |
"""

import argparse
import re
import sys
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aiagenthub_evals.approvals import (
    ApprovalDesk,
    ApprovalRecord,
    read_approval_records,
    records_of,
)
from aiagenthub_evals.audit import AuditRecord, read_audit
from aiagenthub_evals.decisions import Decision, decisions_of, read_decisions
from aiagenthub_evals.secret import Secret

TRANSFER_TOOL = "request_budget_transfer"
# 신청 줄과 도구의 입력에 같은 값으로 있어야 하는 다섯
GIVEN = ("from_department", "to_department", "expense_item", "quarter", "amount")
# 결정이 받아들여진 뒤의 상태. 승인은 실행을 기다리거나, 실행됐거나, 실행에 실패했다.
AFTER = {"approve": {"approved", "executed", "failed"}, "reject": {"rejected"}}
CALL_ID_ATTRIBUTE = "aiagenthub.call_id"
REQUEST_ID = re.compile(r"TRQ-[0-9A-HJKMNP-TV-Z]{8}")
# 화면에 찍기 전에 풀어 적는 글자. 제어 문자, 방향을 바꾸는 글자, 줄을 나누는 글자다.
_INVISIBLE = {"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"}


@dataclass(frozen=True)
class Trail:
    """신청 하나의 흔적. 이어지지 않은 곳은 빈 목록이고 problems()가 알려 준다."""

    # 신청 줄. 승인 창구의 TransferRequest나 ledger.transfer_requests의 줄(step_id가 더 있다)
    request: dict[str, Any]
    audit: tuple[AuditRecord, ...]  # call_id로 이은 감사 기록
    decisions: tuple[Decision, ...]  # call_id로 이은 판정 기록
    approvals: tuple[ApprovalRecord, ...]  # 신청 번호로 이은 승인 창구의 기록. 거부된 시도도 있다
    # call_id로 이은 도구 호출의 스팬. 주지 않았으면 비어 있다
    spans: tuple[dict[str, Any], ...] = ()

    @property
    def request_id(self) -> str:
        return self.request["request_id"]

    @property
    def accepted(self) -> tuple[ApprovalRecord, ...]:
        """받아들인 결정의 줄(attempt와, 있으면 result). 승인 대기면 비어 있다."""
        decision_id = self.request["decision_id"]
        if decision_id is None:
            return ()
        return tuple(record for record in self.approvals if record.decision_id == decision_id)

    def problems(self) -> list[str]:
        """이어지지 않거나 서로 어긋난 곳. 빈 목록이면 넷이 빠진 데 없이 이어진 것이다.

        스팬은 보지 않는다. 하네스를 거치지 않은 신청에는 없기 때문이다. 부르는 쪽이 spans로 본다.
        기록끼리 맞는지만 본다. 거부돼야 할 시도가 거부됐는지(권한), 원장의 값과 실행 횟수는
        보지 않는다. 그것은 시험이 approvals와 원장에서 직접 단언한다.
        """
        return [
            *self._state_problems(),
            *self._audit_problems(),
            *self._decision_problems(),
            *self._approval_problems(),
        ]

    def _state_problems(self) -> list[str]:
        request, found = self.request, []
        if (request["status"] == "executed") != bool(request["applied"]):
            status, applied = request["status"], request["applied"]
            found.append(f"상태({status})와 원장의 반영({applied})이 어긋난다")
        decided = (request["decided_by"], request["decision_id"])
        if request["status"] == "pending" and decided != (None, None):
            found.append("승인 대기인 신청 줄에 결정이 적혀 있다")
        if request["decided_by"] == request["requested_by"]:
            found.append("신청한 사람이 결정했다")
        return found

    def _audit_problems(self) -> list[str]:
        request = self.request
        if len(self.audit) != 1:
            return [f"call_id로 이어지는 감사 기록이 {len(self.audit)}건이다"]
        [record] = self.audit
        found = []
        # 응답을 받기 전에 부른 쪽이 죽은 접수는 unknown으로 남는다. 거부와 실패만 어긋난 것이다.
        if not record.allowed or record.outcome == "failure":
            found.append(f"감사 기록이 접수된 호출이 아니다({record.outcome}, {record.reason})")
        if record.tool != TRANSFER_TOOL:
            found.append(f"감사 기록의 도구가 {record.tool}이다")
        found += _identity_problems("감사 기록", request, record)
        given = record.arguments or {}
        if differing := [key for key in GIVEN if given.get(key) != request[key]]:
            found.append(f"감사 기록의 입력이 신청 줄과 다르다: {', '.join(differing)}")
        if "step_id" in request and record.step_id != request["step_id"]:
            found.append("감사 기록의 접수 키가 신청 줄과 다르다")
        return found

    def _decision_problems(self) -> list[str]:
        request = self.request
        if len(self.decisions) != 1:
            return [f"call_id로 이어지는 판정 기록이 {len(self.decisions)}건이다"]
        [decision] = self.decisions
        found = []
        if decision.outcome != "pass":
            found.append(f"판정 기록이 통과가 아니다({decision.outcome})")
        if decision.policy is None or decision.policy.outcome != "allow":
            found.append("판정 기록에 정책의 허용이 없다")
        if decision.tool != TRANSFER_TOOL:
            found.append(f"판정 기록의 도구가 {decision.tool}이다")
        found += _identity_problems("판정 기록", request, decision)
        judged = (decision.package, decision.version)
        if judged != (request["contract_package"], request["contract_version"]):
            found.append("판정에 쓰인 계약의 판이 신청 줄의 판과 다르다")
        if decision.step_id is None:
            found.append("판정 기록에 접수 키가 없다")
        elif self.audit and decision.step_id != self.audit[0].step_id:
            found.append("판정 기록의 접수 키가 감사 기록과 다르다")
        return found

    def _approval_problems(self) -> list[str]:
        request, found = self.request, []
        attempts = {r.decision_id: r for r in self.approvals if r.kind == "attempt"}
        if len(attempts) != sum(r.kind == "attempt" for r in self.approvals):
            found.append("같은 decision_id의 시도가 두 줄 이상이다")
        for record in self.approvals:
            if record.kind == "result" and record.decision_id not in attempts:
                found.append(f"시도의 줄이 없는 결과가 있다({record.decision_id})")
            elif record.kind == "result":
                found += self._result_problems(attempts[record.decision_id], record)
        if request["status"] == "pending":
            return found
        attempt = attempts.get(request["decision_id"])
        if attempt is None:
            return [*found, "받아들인 결정의 시도가 승인 창구의 기록에 없다"]
        if attempt.policy is None or attempt.policy.outcome != "allow":
            found.append("받아들인 결정에 정책의 허용이 없다")
        if attempt.user != request["decided_by"]:
            found.append("기록의 결정한 사람이 신청 줄과 다르다")
        if request["status"] not in AFTER[attempt.action]:
            found.append(f"기록의 결정({attempt.action})이 상태({request['status']})와 어긋난다")
        results = [r for r in self.accepted if r.kind == "result"]
        if len(results) != 1:
            # 결과의 줄은 쓰지 못해도 결정이 무르지 않는다. 그래도 빠진 것은 알린다.
            found.append(f"받아들인 결정의 결과가 승인 창구의 기록에 {len(results)}줄이다")
        return found

    def _result_problems(self, attempt: ApprovalRecord, result: ApprovalRecord) -> list[str]:
        """결과의 줄 하나가 그 시도, 신청 줄과 맞는지. 받아들이지 않은 결정의 결과도 본다.

        결과는 결정한 때의 값이다. 신청 줄은 그 뒤에 나아갔을 수 있다(approved에서 executed).
        unknown(답을 받지 못했다)과 pending(바뀐 것이 없다)은 신청 줄이 무엇이든 맞는다.
        """
        request, found = self.request, []
        where = f"결과({result.decision_id})"
        if (result.user, result.action) != (attempt.user, attempt.action):
            found.append(f"{where}의 사람이나 결정이 시도의 줄과 다르다")
        if attempt.policy is None or attempt.policy.outcome != "allow":
            found.append(f"{where}가 정책이 허용하지 않은 시도에 달려 있다")
        accepted = result.decision_id == request["decision_id"]
        if accepted and (result.conflict or result.status == "pending"):
            found.append(f"받아들인 결정의 {where}가 받아들여지지 않았다고 한다({result.status})")
        if result.status in ("unknown", "pending"):
            return found
        if result.applied and not request["applied"]:
            found.append(f"{where}는 원장에 반영됐다는데 신청 줄은 아니다")
        if result.status == "approved":  # 실행 서비스가 뒤에 마쳤을 수 있다
            agrees = request["status"] in AFTER["approve"]
        else:  # rejected, executed, failed는 끝난 상태다
            agrees = request["status"] == result.status
        if not agrees:
            status = request["status"]
            found.append(f"{where}의 상태({result.status})가 신청 줄({status})과 어긋난다")
        # 받아들이지 않은 결정의 결과는 충돌이 아니어도 반대쪽의 상태일 수 있다. 결정에 앞서 읽은
        # 뒤 실행 서비스에 닿지 못하면 읽은 값이 그대로 적힌다. 그래서 받아들인 결정만 본다.
        if accepted and result.status not in AFTER[result.action]:
            found.append(f"{where}의 상태({result.status})가 그 결정({result.action})과 어긋난다")
        if (result.status == "executed") != bool(result.applied):
            found.append(f"{where}의 상태({result.status})와 반영({result.applied})이 어긋난다")
        return found

    def describe(self) -> str:
        """사람이 읽는 글. 신청, 판정, 승인, 실행의 차례다."""
        request = self.request
        cell = f"{request['expense_item']} / {request['quarter']}"
        lines = [
            f"{self.request_id}  {request['status']}  원장에 반영: {request['applied']}",
            f"  신청      {request['requested_by']} (에이전트 {request['agent']},"
            f" 세션 {request['session_id']})",
            f"            {request['from_department']} -> {request['to_department']}, {cell},"
            f" {request['amount']:,}원",
            f"            접수 때 보내는 칸의 값 {request['available_at_intake']:,}원",
            f"  도구 호출 call_id {request['call_id']}",
        ]
        for record in self.audit:
            lines.append(f"  감사 기록 {record.time}  {record.tool}  {record.outcome}")
        for decision in self.decisions:
            policy = decision.policy
            judged = "없음" if policy is None else f"{policy.outcome} {policy.reason or ''}".strip()
            lines.append(f"  정책      {judged}")
            seen = [f"{clause.observed:,}원" for clause in decision.clauses if clause.observed]
            lines.append(
                f"  계약      {decision.outcome}, 조항 {len(decision.clauses)}개,"
                f" {decision.package}@{decision.version[:12]}"
                + (f", 검사할 때 읽은 값 {', '.join(seen)}" if seen else "")
            )
        for record in self.approvals:
            if record.kind == "attempt" and record.policy is not None:
                judged = f"{record.policy.outcome} {record.policy.reason or ''}".strip()
                lines.append(f"  시도      {record.time}  {record.user}  {record.action}  {judged}")
            elif record.kind == "result":
                lines.append(
                    f"  결과      {record.time}  {record.user}  {record.status}"
                    f"  반영: {record.applied}"
                )
        if request["decided_by"] is not None:
            lines.append(f"  결정      {request['decided_by']}  {request['decided_at']}")
        if request["rejection_reason"] is not None:
            lines.append(f"  거절 사유 {request['rejection_reason']!r}")
        if request["failure_reason"] is not None:
            lines.append(f"  실패 사유 {request['failure_reason']}")
        for span in self.spans:
            lines.append(f"  트레이스  {span['trace_id']}  {span['name']}")
        return "\n".join(visible(line) for line in lines)


def visible(text: str) -> str:
    """보이지 않는 글자를 \\x1b, \\u202e의 꼴로 풀어 적는다. 화면을 바꾸지 못하게 한다."""
    return "".join(
        ascii(char)[1:-1] if unicodedata.category(char) in _INVISIBLE else char for char in text
    )


def _identity_problems(where: str, request: dict[str, Any], record: Any) -> list[str]:
    """신청한 사람, 에이전트, 세션, 실행이 신청 줄과 같은지."""
    pairs = (
        ("user", "requested_by"),
        ("agent", "agent"),
        ("session_id", "session_id"),
        ("run_id", "run_id"),
    )
    differing = [ours for ours, theirs in pairs if getattr(record, ours) != request[theirs]]
    return [f"{where}의 신원이 신청 줄과 다르다: {', '.join(differing)}"] if differing else []


def trail_of(
    request: dict[str, Any],
    *,
    audit: Iterable[AuditRecord],
    decisions: Iterable[Decision],
    approvals: Iterable[ApprovalRecord],
    spans: Iterable[dict[str, Any]] = (),
) -> Trail:
    """신청 줄 하나에 기록 전부에서 고른 것을 잇는다. 기록은 읽은 것을 통째로 준다."""
    call_id = request["call_id"]
    return Trail(
        request=request,
        audit=tuple(record for record in audit if record.call_id == call_id),
        decisions=tuple(decisions_of(call_id, decisions)),
        approvals=tuple(records_of(request["request_id"], approvals)),
        spans=tuple(
            span for span in spans if span.get("attributes", {}).get(CALL_ID_ATTRIBUTE) == call_id
        ),
    )


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="aiagenthub_evals.transfer_trail", description="신청 번호로 기록 넷을 잇는다"
    )
    parser.add_argument("request_id")
    who = parser.add_mutually_exclusive_group(required=True)
    who.add_argument("--user", help="그 신청을 볼 수 있는 승인권자(단계 1)")
    who.add_argument("--token-file", type=Path, help="그 사람의 로그인 토큰이 든 파일(단계 2)")
    parser.add_argument("--url", default="http://127.0.0.1:8010", help="승인 창구의 주소")
    parser.add_argument("--audit-log", required=True, type=Path, help="게이트웨이의 감사 기록")
    parser.add_argument("--decision-log", required=True, type=Path, help="검사 서비스의 판정 기록")
    parser.add_argument("--approval-log", required=True, type=Path, help="승인 창구의 기록")
    args = parser.parse_args(arguments)

    if REQUEST_ID.fullmatch(args.request_id) is None:
        print("신청 번호의 꼴이 아니다(TRQ-와 여덟 글자)", file=sys.stderr)
        return 1
    login = None
    if args.token_file is not None:
        try:
            token = Secret(args.token_file.read_text(encoding="ascii").strip())
        except (OSError, ValueError):
            # 예외의 글에 파일의 내용이 실릴 수 있다. 옮기지 않는다.
            print("토큰 파일을 읽을 수 없다", file=sys.stderr)
            return 1
        login = lambda _: token  # noqa: E731
    shown = ApprovalDesk(args.url, login).show(args.user or "", args.request_id)
    if not shown.ok:
        print(visible(f"신청을 읽지 못했다: {shown.problem}"), file=sys.stderr)
        return 1
    if shown.request["request_id"] != args.request_id:
        print("승인 창구가 다른 신청을 주었다", file=sys.stderr)
        return 1
    trail = trail_of(
        shown.request,
        audit=read_audit(args.audit_log.read_text(encoding="utf-8")),
        decisions=read_decisions(args.decision_log.read_text(encoding="utf-8")),
        approvals=read_approval_records(args.approval_log.read_text(encoding="utf-8")),
    )
    print(trail.describe())
    problems = trail.problems()
    for problem in problems:
        print(visible(f"이어지지 않는다: {problem}"), file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
