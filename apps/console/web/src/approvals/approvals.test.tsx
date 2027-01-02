import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, test } from "vitest";
import type { TransferRequest } from "../shared/contract";
import type { Problem } from "../shared/server";
import { ApprovalListView } from "./ApprovalList";
import { ApprovalRequestView } from "./ApprovalRequest";
import { canDecide, type Desk, OPENED, type Step, step } from "./decision";

const ID = "TRQ-7K2M9QXA";
const PENDING: TransferRequest = {
  request_id: ID,
  status: "pending",
  requested_by: "fin-kim",
  agent: "expense-agent",
  session_id: "s1",
  run_id: "r1",
  call_id: "c1",
  from_department: "영업2팀",
  to_department: "영업3팀",
  expense_item: "국내출장비",
  quarter: "2026-Q4",
  amount: 500000,
  available_at_intake: 3900000,
  contract_package: "budget",
  contract_version: "3f9a".repeat(16),
  requested_at: "2027-01-02T00:00:00.000Z",
  decided_by: null,
  decided_at: null,
  decision_id: null,
  rejection_reason: null,
  failure_reason: null,
  finished_at: null,
  applied: false,
};
const decided = (status: string, more: Partial<TransferRequest> = {}): TransferRequest => ({
  ...PENDING,
  status,
  decided_by: "lead-park",
  decided_at: "2027-01-02T01:00:00.000Z",
  decision_id: "d1",
  applied: status === "executed",
  ...more,
});

const ok = (body: TransferRequest) => ({ kind: "ok", body }) as const;
const problem = (status: number, code: string, reason?: string): Problem => ({
  kind: "problem",
  status,
  code,
  ...(reason && { reason }),
});
const UNKNOWN = { kind: "unknown" } as const;
const run = (...steps: Step[]): Desk => steps.reduce(step, OPENED);
const read = (answer: ReturnType<typeof ok> | Problem): Step => ({ type: "read", answer });
const approve: Step = { type: "start", doing: "approve" };
const again: Step = { type: "start", doing: "read" };
const answered = (answer: ReturnType<typeof ok> | Problem | typeof UNKNOWN): Step => ({
  type: "decided",
  answer,
});

const nothing = () => {};
const plain = (html: string) => html.replace(/<\/?bdi[^>]*>/g, "");
const draw = (desk: Desk) =>
  plain(
    renderToStaticMarkup(
      <ApprovalRequestView
        id={ID}
        desk={desk}
        onRead={nothing}
        onApprove={nothing}
        onReject={nothing}
      />,
    ),
  );
/** 단추가 있는지와 누를 수 있는지 */
function button(html: string, name: string): "없음" | "잠김" | "열림" {
  const found = new RegExp(`<button[^>]*>${name}</button>`).exec(html)?.[0];
  if (!found) return "없음";
  return found.includes("disabled") ? "잠김" : "열림";
}
const buttons = (html: string) => [button(html, "승인"), button(html, "거절")];

const list = (requests: TransferRequest[] | null, failed: Problem | null = null) =>
  plain(
    renderToStaticMarkup(
      <ApprovalListView
        reading={{
          body: requests && { requests },
          problem: failed,
          loading: false,
          reload: async () => true,
        }}
      />,
    ),
  );

const FACTS = [
  "fin-kim",
  "영업2팀",
  "영업3팀",
  "국내출장비",
  "2026-Q4",
  "500,000원",
  "3,900,000원",
];

describe("목록", () => {
  test("신청마다 결정하기 전에 볼 것과 그 신청으로 가는 길이 있다", () => {
    const html = list([PENDING]);
    for (const text of [...FACTS, "2027", "승인 대기"]) expect(html).toContain(text);
    expect(html).toContain(`href="/approvals/${ID}"`);
    expect(html.indexOf("영업2팀")).toBeLessThan(html.indexOf("영업3팀"));
  });

  test("책임지는 부서가 없는 것은 빈 목록과 다르다", () => {
    const empty = list([]);
    const denied = list(null, problem(403, "not_permitted", "not_budget_owner"));
    expect(empty).toContain("승인을 기다리는 신청이 없습니다");
    expect(denied).toContain("책임지는 부서가 없음");
    expect(denied).not.toContain("승인을 기다리는 신청이 없습니다");
  });

  test("다시 읽지 못하면 앞의 목록을 지금의 것처럼 두지 않는다", () => {
    const html = list([PENDING], problem(503, "ledger_unavailable"));
    expect(html).toContain("지금은 확인할 수 없습니다");
    expect(html).not.toContain(ID);
  });

  test("번호의 꼴이 틀리면 주소를 만들지 않는다", () => {
    const html = list([{ ...PENDING, request_id: "../../logout" }]);
    expect(html).toContain("../../logout");
    expect(html).not.toContain("<a ");
  });

  test("더 있을 수 있으면 그렇게 적는다", () => {
    const many = (length: number) =>
      list(Array.from({ length }, (_, at) => ({ ...PENDING, request_id: `n${at}` })));
    expect(many(200)).toContain("더 있을 수 있습니다");
    expect(many(199)).not.toContain("더 있을 수 있습니다");
  });
});

describe("신청 하나의 상태", () => {
  test("승인 대기면 볼 것이 있고 결정할 수 있다", () => {
    const html = draw(run(read(ok(PENDING))));
    for (const text of [...FACTS, "승인 대기", "아직 실행되지 않았습니다"])
      expect(html).toContain(text);
    expect(buttons(html)).toEqual(["열림", "열림"]);
    expect(html).toContain(`href="/transfers/${ID}"`);
  });

  test.each([
    ["approved", "승인됨, 실행을 기다림", "다시 승인하지 않아도 됩니다"],
    ["executed", "실행됨", "원장에 반영됐습니다"],
    ["failed", "실행 실패", "잔액이 모자라"],
    ["rejected", "거절됨", "승인권자가 거절했습니다"],
  ])("%s", (status, label, text) => {
    const html = draw(run(read(ok(decided(status)))));
    expect(html).toContain(`>${label}<`);
    expect(html).toContain(text);
    expect(html).toContain("lead-park");
    expect(buttons(html)).toEqual(["없음", "없음"]);
  });

  test("거절됐으면 사유를 글자 그대로 보인다", () => {
    const rejection_reason = "<img src=x onerror=approve()>\u202e행사";
    const html = draw(run(read(ok(decided("rejected", { rejection_reason })))));
    expect(html).toContain("&lt;img src=x onerror=approve()&gt;\\u202e행사");
    expect(html).not.toContain("<img");
  });

  test.each([
    ["pending", true],
    ["executed", false],
  ])("기록이 어긋나면 두 값을 보이고 결정하게 하지 않는다: %s, %s", (status, applied) => {
    const html = draw(run(read(ok({ ...PENDING, status, applied }))));
    expect(html).toContain("기록이 어긋남");
    expect(html).toContain(`status=${status}, applied=${applied}`);
    expect(buttons(html)).toEqual(["없음", "없음"]);
  });

  test("모르는 상태는 아는 상태로 적지 않는다", () => {
    const html = draw(run(read(ok({ ...PENDING, status: "x-new" }))));
    expect(html).toContain("알 수 없는 상태: x-new");
    expect(buttons(html)).toEqual(["없음", "없음"]);
  });

  test.each([404, 403])("볼 수 없으면 앞에 읽은 내용도 지운다: %s", (status) => {
    const html = draw(run(read(ok(PENDING)), again, read(problem(status, "x"))));
    expect(html).toContain("그런 신청이 없거나 볼 수 없습니다");
    expect(html).not.toMatch(/fin-kim|500,000/);
  });

  test("다시 읽지 못하면 앞의 상태를 적지 않고 결정을 잠근다", () => {
    const html = draw(run(read(ok(PENDING)), again, read(problem(503, "ledger_unavailable"))));
    expect(html).toContain("지금은 확인할 수 없습니다");
    expect(html).not.toContain("승인 대기");
    expect(buttons(html)).toEqual(["잠김", "잠김"]);
  });
});

describe("결정", () => {
  const sent = [read(ok(PENDING)), approve] as const;

  test("답을 기다리는 동안 잠그고 상태를 미루어 적지 않는다", () => {
    const html = draw(run(...sent));
    expect(html).toContain("답을 기다리는 중");
    expect(html).not.toMatch(/승인 대기|실행됨/);
    expect(buttons(html)).toEqual(["잠김", "잠김"]);
    expect(button(html, "지금의 상태 읽기")).toBe("잠김");
  });

  test.each([
    ["executed", "실행됨"],
    ["failed", "실행 실패"],
    ["approved", "승인됨, 실행을 기다림"],
  ])("승인의 답이 곧 결과다: %s", (status, label) => {
    const html = draw(run(...sent, answered(ok(decided(status)))));
    expect(html).toContain(`>${label}<`);
    expect(buttons(html)).toEqual(["없음", "없음"]);
  });

  test.each([
    ["not_budget_owner", "보내는 부서의 책임자가 아닙니다"],
    ["self_approval", "자기가 낸 신청입니다"],
    ["not_permitted", "결정할 권한이 없습니다"],
  ])("403 %s", (reason, text) => {
    const late = run(...sent, answered(problem(403, "not_permitted", reason)));
    expect(late.doing).toBe("read");
    const html = draw(step(late, read(ok(PENDING))));
    for (const each of ["결정이 거부됨", text, "신청이 바뀌지 않았습니다", "승인 대기"])
      expect(html).toContain(each);
    expect(html).not.toContain("거절됨");
  });

  test.each([
    [404, "request_not_found"],
    [403, "not_permitted"],
  ])("결정하다 볼 수 없게 됐으면 다시 읽어 내용을 지운다: %s", (status, code) => {
    const late = run(...sent, answered(problem(status, code)));
    expect(late.doing).toBe("read");
    const html = draw(step(late, read(problem(status, code))));
    expect(html).toContain("그런 신청이 없거나 볼 수 없습니다");
    expect(html).not.toMatch(/fin-kim|500,000|승인 대기/);
    expect(buttons(html)).toEqual(["없음", "없음"]);
  });

  test("이미 결정됐으면 다시 읽고, 읽은 상태를 함께 보인다", () => {
    const late = run(...sent, answered(problem(409, "already_decided")));
    expect(late.doing).toBe("read");
    expect(draw(late)).not.toContain("승인 대기");
    const html = draw(step(late, read(ok(decided("rejected", { rejection_reason: "행사" })))));
    for (const text of ["이미 결정됨", "거절됨", "행사"]) expect(html).toContain(text);
  });

  test("이미 결정됐는데 다시 읽지 못하면 결정을 잠근다", () => {
    const html = draw(
      run(
        ...sent,
        answered(problem(409, "already_decided")),
        read(problem(503, "ledger_unavailable")),
      ),
    );
    expect(html).toContain("이미 결정됨");
    expect(html).not.toContain("승인 대기");
    expect(buttons(html)).toEqual(["잠김", "잠김"]);
  });

  test.each([
    "record_failed",
    "policy_unavailable",
    "ledger_unavailable",
    "credentials_unavailable",
    "identity_unavailable",
    "service_unreachable",
  ])("503 %s: 바뀐 것이 없고 다시 할 수 있다", (code) => {
    const html = draw(run(...sent, answered(problem(503, code))));
    expect(html).toContain("되지 않았고 바뀐 것이 없습니다");
    expect(buttons(html)).toEqual(["열림", "열림"]);
  });

  test("사유가 맞지 않으면 보내지 않고 고칠 것을 적는다", () => {
    for (const desk of [
      run(read(ok(PENDING)), { type: "misfit" }),
      run(...sent, answered(problem(400, "invalid_request"))),
    ]) {
      const html = draw(desk);
      expect(html).toContain("고칠 것");
      expect(html).toContain("1자 이상 200자 이하의 한 줄");
      expect(buttons(html)).toEqual(["열림", "열림"]);
    }
  });
});

describe("결과를 모르는 결정", () => {
  const lost = [read(ok(PENDING)), approve, answered(UNKNOWN)] as const;

  test("실패, 실행됨, 승인 대기로 적지 않고 읽는 단추를 준다", () => {
    const html = draw(run(...lost));
    expect(html).toContain("결과를 모름");
    expect(html).toContain("다시 보내지 말고 지금의 상태를 읽어 주세요");
    expect(html).not.toMatch(/승인 대기|실행됨|실패|오류|바뀐 것/);
    expect(buttons(html)).toEqual(["잠김", "잠김"]);
    expect(button(html, "지금의 상태 읽기")).toBe("열림");
  });

  test("읽는 중이거나 읽지 못했으면 여전히 잠근다", () => {
    const reading = run(...lost, again);
    const failed = step(reading, read(problem(503, "ledger_unavailable")));
    // 읽어서 아직 승인 대기인 것을 본 뒤에도 늦게 반영됐을 수 있다.
    const later = run(...lost, again, read(ok(PENDING)), again);
    const laterFailed = step(later, read(problem(503, "ledger_unavailable")));
    for (const desk of [reading, failed, step(failed, again), later, laterFailed]) {
      const html = draw(desk);
      expect(html).toContain("결과를 모름");
      expect(html).not.toMatch(/승인 대기|바뀐 것은 없습니다/);
      expect(canDecide(desk)).toBe(false);
    }
  });

  test("읽었더니 실행됐으면 그것만 적는다", () => {
    const html = draw(run(...lost, again, read(ok(decided("executed")))));
    expect(html).toContain("실행됨");
    expect(html).not.toContain("결과를 모름");
  });

  test("읽었는데 승인 대기면 늦게 반영될 수 있다고 적고 다시 보낼 수 있다", () => {
    const desk = run(...lost, again, read(ok(PENDING)));
    const html = draw(desk);
    expect(html).toContain("승인 대기");
    expect(html).toContain("늦게 반영될 수 있습니다");
    expect(buttons(html)).toEqual(["열림", "열림"]);
    // 다시 보낸 것이 되지 않아도 앞의 것은 여전히 모른다.
    const refused = run(
      ...lost,
      again,
      read(ok(PENDING)),
      approve,
      answered(problem(503, "record_failed")),
    );
    expect(draw(refused)).toContain("늦게 반영될 수 있습니다");
    expect(step(step(desk, approve), answered(ok(decided("executed")))).unknown).toBeNull();
  });
});
