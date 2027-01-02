import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, test } from "vitest";
import type { Attempt, Trail, TransferRequest } from "../shared/contract";
import { time } from "../shared/format";
import type { Reading } from "../shared/open";
import type { Problem } from "../shared/server";
import { TrailView } from "./Trail";
import { actionName, attemptState, BOUNDARY, CALLS, CLAUSES, JUDGEMENTS, POLICIES } from "./values";

// 단계마다 시각이 달라, 다른 단계의 시각을 빌리면 드러난다.
const AT = {
  judged: "2027-01-02T01:00:01.000Z",
  requested: "2027-01-02T01:00:02.000Z",
  called: "2027-01-02T01:00:03.000Z",
  denied: "2027-01-02T01:00:04.000Z",
  decided: "2027-01-02T01:00:05.000Z",
  executed: "2027-01-02T01:00:06.000Z",
};
const HASH = "3f9a".repeat(16);
const NOT_FOUND = { state: "not_found" } as const;

const pending: TransferRequest = {
  request_id: "TRQ-7K2M9QXA",
  status: "pending",
  requested_by: "fin-kim",
  agent: "expense-agent",
  session_id: "0b3c9a52-6f0e-4d1a-9a57-2f6f7a1d1c11",
  run_id: "5d1b4f0e-31c4-4f0b-8a3e-6c1b0f7f9d22",
  call_id: "9e7a2c44-7b1d-4b59-8f0a-0d9c3e5b6a33",
  from_department: "영업2팀",
  to_department: "영업3팀",
  expense_item: "국내출장비",
  quarter: "2026-Q4",
  amount: 500000,
  available_at_intake: 3900000,
  contract_package: "budget",
  contract_version: HASH,
  requested_at: AT.requested,
  decided_by: null,
  decided_at: null,
  decision_id: null,
  rejection_reason: null,
  failure_reason: null,
  finished_at: null,
  applied: false,
};
const decided = { decided_by: "lead-park", decided_at: AT.decided, decision_id: "d1" };
const executed = { ...pending, ...decided, status: "executed", applied: true };
const rejected = { ...pending, ...decided, status: "rejected", rejection_reason: "다음 분기에" };

const denial: Attempt = {
  at: AT.denied,
  user: "lead-yoon",
  action: "approve",
  policy_outcome: "deny",
  policy_reason: "not_budget_owner",
  accepted: false,
  result: null,
};
const approval: Attempt = {
  at: AT.decided,
  user: "lead-park",
  action: "approve",
  policy_outcome: "allow",
  policy_reason: null,
  accepted: true,
  result: "executed",
};

const trail = (more: Partial<Trail> = {}): Trail => ({
  request: executed,
  judgement: {
    state: "found",
    at: AT.judged,
    outcome: "pass",
    policy: { outcome: "allow", reason: null, data_version: HASH },
    clauses: [{ ref: "contract.budget_transfer.balance", result: "pass", observed: 3900001 }],
    contract_package: "budget",
    contract_version: HASH,
  },
  tool_call: { state: "found", at: AT.called, allowed: true, outcome: "success" },
  decision: { state: "found", attempts: [denial, approval] },
  execution: { state: "executed", at: AT.executed },
  ...more,
});

function view(reading: Partial<Reading<Trail>>, user = "fin-kim"): string {
  const whole = { body: null, problem: null, loading: false, reload: async () => true, ...reading };
  return renderToStaticMarkup(<TrailView reading={whole} user={user} />)
    .replace(/<\/?bdi[^>]*>/g, "")
    .replaceAll("&lt;", "<");
}

/** 단계 다섯의 글. 차례대로 */
function stages(body: Trail): string[] {
  const found = view({ body }).match(/<article>.*?<\/article>/g) ?? [];
  expect(found.map((each) => /<h2>(.*?)<\/h2>/.exec(each)?.[1])).toEqual([
    "1. 판정",
    "2. 접수",
    "3. 도구 호출의 결과",
    "4. 결정",
    "5. 실행",
  ]);
  return found;
}
const stage = (number: number, body: Trail) => stages(body)[number - 1] ?? "";
const times = (html: string) => Object.values(AT).filter((at) => html.includes(time(at)));

test("일어난 단계마다 그 단계의 시각과 내용이 있다", () => {
  const [judged = "", requested = "", called = "", decision = "", execution = ""] = stages(trail());
  expect(times(judged)).toEqual([AT.judged]);
  for (const text of ["통과", "허용", "contract.budget_transfer.balance", "3,900,001원", HASH])
    expect(judged).toContain(text);
  expect(times(requested)).toEqual([AT.requested]);
  for (const text of ["fin-kim", "expense-agent", "영업2팀 (국내출장비, 2026-Q4)", "500,000원"])
    expect(requested).toContain(text);
  expect(times(called)).toEqual([AT.called]);
  expect(called).toContain("성공");
  expect(times(decision)).toEqual([AT.denied, AT.decided]);
  expect(decision.indexOf("lead-yoon")).toBeLessThan(decision.indexOf("받아들인 결정"));
  expect(decision).toContain("거부된 시도");
  expect(times(execution)).toEqual([AT.executed]);
  expect(execution).toContain("실행됨");
});

test("대화 번호는 모두에게 보이고, 링크는 신청한 사람에게만 있다", () => {
  const link = `href="/sessions/${pending.session_id}"`;
  expect(view({ body: trail() })).toContain(link);
  const other = view({ body: trail() }, "ops-han");
  expect(other).toContain(pending.session_id);
  expect(other).not.toContain(link);
});

describe("찾지 못함과 일어나지 않음", () => {
  test("찾지 못한 판정과 도구 호출은 시각이 없고 나머지는 그대로다", () => {
    const body = trail({ judgement: NOT_FOUND, tool_call: NOT_FOUND });
    const [judged = "", requested = "", called = "", decision = "", execution = ""] = stages(body);
    for (const missing of [judged, called]) {
      expect(missing).toContain("찾지 못함");
      expect(times(missing)).toEqual([]);
    }
    expect(times(requested + decision + execution)).toHaveLength(4);
  });

  test("승인 대기면 결정도 실행도 아직이고 시각이 없다", () => {
    const body = trail({
      request: pending,
      decision: { state: "not_yet", attempts: [] },
      execution: { state: "not_yet", at: null },
    });
    for (const [number, text] of [
      [4, "아직 결정되지 않음"],
      [5, "아직 실행되지 않음"],
    ] as const) {
      expect(stage(number, body)).toContain(text);
      expect(stage(number, body)).not.toMatch(/찾지 못함|시각/);
      expect(times(stage(number, body))).toEqual([]);
    }
  });

  test("승인 대기에 거부된 시도가 있으면 함께 보인다", () => {
    const decision = { state: "not_yet", attempts: [denial] };
    const html = stage(4, trail({ request: pending, decision }));
    expect(html).toContain("아직 결정되지 않음");
    expect(html).toContain("보내는 부서의 책임자가 아니었습니다");
    expect(html).not.toContain("결정됐을 수 있습니다");
  });

  test("읽는 사이 끼어든 허용된 시도를 거부된 시도로 적지 않는다", () => {
    const decision = { state: "not_yet", attempts: [{ ...approval, accepted: false }] };
    const html = stage(4, trail({ request: pending, decision }));
    expect(html).toContain("아직 결정되지 않음");
    expect(html).toContain("정책이 허용한 시도");
    expect(html).toContain("읽는 사이에 결정됐을 수 있습니다");
    expect(html).not.toMatch(/거부|막힌|받아들인 결정/);
  });

  test("기록에서 찾지 못한 결정은 신청 줄의 결정을 보인다", () => {
    const html = stage(
      4,
      trail({ request: rejected, decision: { state: "not_found", attempts: [] } }),
    );
    for (const text of ["거절됨", "기록에서는 찾지 못했습니다", "lead-park", "다음 분기에"])
      expect(html).toContain(text);
    expect(times(html)).toEqual([AT.decided]);
    expect(html).toContain("거부된 시도가 있었는지도 알 수 없습니다");
  });

  test("승인 대기인데 기록을 읽지 못했으면 결정은 찾지 못함이다", () => {
    const decision = { state: "not_found", attempts: [] };
    const html = stage(4, trail({ request: pending, decision }));
    expect(html).toContain("찾지 못함");
    expect(html).not.toContain("아직 결정되지 않음");
  });

  test.each([
    ["never", rejected, "실행되지 않음"],
    ["waiting", { ...executed, status: "approved", applied: false }, "승인됐고 실행을 기다림"],
  ])("실행 %s은 시각이 없다", (state, request, text) => {
    const html = stage(5, trail({ request, execution: { state, at: null } }));
    expect(html).toContain(text);
    expect(html).not.toMatch(/찾지 못함|시각/);
  });

  test.each([
    ["executed", executed, "실행됨"],
    ["failed", { ...executed, status: "failed", applied: false }, "잔액이 모자라"],
  ])("끝난 실행 %s에 시각이 없으면 찾지 못함이다", (state, request, text) => {
    const html = stage(5, trail({ request, execution: { state, at: null } }));
    expect(html).toContain(text);
    expect(html).toContain("<dt>시각</dt><dd>찾지 못함</dd>");
    expect(times(html)).toEqual([]);
  });
});

test("원장의 반영이 상태와 어긋나면 실행됐다고도 안 됐다고도 적지 않는다", () => {
  const body = trail({
    request: { ...rejected, applied: true },
    execution: { state: "never", at: null },
  });
  expect(stage(5, body)).toContain("기록이 어긋남");
  expect(stage(5, body)).not.toMatch(/실행되지 않음|실행됨/);
});

describe("읽지 못했을 때", () => {
  const problem = (status: number, code: string): Problem => ({ kind: "problem", status, code });

  test.each([null, trail()])("503이면 앞에 읽은 것이 있어도 아무 단계도 없다", (body) => {
    for (const loading of [false, true]) {
      const html = view({ body, loading, problem: problem(503, "policy_unavailable") });
      expect(html).toContain("지금은 확인할 수 없습니다");
      expect(html).not.toMatch(/<article>|fin-kim|영업/);
    }
  });

  test("404는 없는 것과 볼 수 없는 것을 가르지 않는다", () => {
    const html = view({ body: trail(), problem: problem(404, "request_not_found") });
    expect(html).toContain("그런 신청이 없거나 볼 수 없습니다");
    expect(html).not.toContain("<article>");
  });
});

describe("시도", () => {
  test.each([
    [{}, "거부된 시도", "책임자가 아니었습니다"],
    [{ policy_reason: "self_approval" }, "거부된 시도", "자기가 낸 신청"],
    [{ policy_reason: "not_permitted" }, "거부된 시도", "권한이 없었습니다"],
    [
      { policy_outcome: "unchecked", policy_reason: "policy_timeout" },
      "막힌 시도",
      "뜻이 아닙니다",
    ],
    [{ policy_outcome: "allow", result: null }, "허용한 시도", "기록은 찾지 못했습니다"],
    [{ policy_outcome: "allow", result: "unknown" }, "허용한 시도", "답을 받지 못했습니다"],
    [{ policy_outcome: "allow", result: "conflict" }, "허용한 시도", "이미 다른 결정이 있어"],
    [{ policy_outcome: "allow", result: "pending" }, "허용한 시도", "승인 대기"],
    [{ accepted: true }, "기록이 어긋남", "운영자에게"],
  ])("%j", (more, label, text) => {
    const state = attemptState({ ...denial, ...more });
    expect(state.label).toContain(label);
    expect(state.text).toContain(text);
  });

  test("모르는 값은 그 값을 보인다", () => {
    const shown = (more: Partial<Attempt>) => attemptState({ ...denial, ...more }).value;
    expect(shown({ policy_reason: "constructor" })).toBe("constructor");
    expect(shown({ policy_outcome: "maybe" })).toBe("maybe");
    expect(shown({ policy_outcome: "allow", result: "melted" })).toBe("melted");
    expect(actionName("toString").value).toBe("toString");
  });

  test("상한만큼 왔으면 빠진 것이 있을 수 있다고 적는다", () => {
    const html = (count: number) =>
      stage(4, trail({ decision: { state: "found", attempts: Array(count).fill(denial) } }));
    expect(html(199)).not.toContain("일부만");
    expect(html(200)).toContain("일부만");
  });
});

test("계약의 값을 모두 안다", () => {
  const files = import.meta.glob<string>("../../../../../contracts/approvals/openapi.yaml", {
    query: "?raw",
    import: "default",
    eager: true,
  });
  const [contract = ""] = Object.values(files);
  const schema = contract.slice(
    contract.indexOf("\n    Trail:"),
    contract.indexOf("\n    NotFound:"),
  );
  const lists = [...schema.matchAll(/enum: \[([^\]]*)\]/g)].map(([, list = ""]) =>
    list.split(", "),
  );
  const [judgements, policies, clauses, calls, , actions, attemptPolicies, results] = lists;
  expect(lists).toHaveLength(9);
  expect(Object.keys(JUDGEMENTS)).toEqual(judgements);
  expect(Object.keys(POLICIES)).toEqual(policies);
  expect(Object.keys(CLAUSES)).toEqual(clauses);
  expect(Object.keys(CALLS)).toEqual(calls);
  expect(Object.keys(BOUNDARY)).toEqual(["true", "false"]);
  for (const action of actions ?? []) expect(actionName(action).value).toBeUndefined();
  expect(attemptPolicies).toEqual(policies);
  for (const each of results ?? []) {
    const result = each === "null" ? null : each;
    const state = attemptState({ ...denial, policy_outcome: "allow", result });
    expect(state.value).toBeUndefined();
  }
});

test("모르는 값과 해로운 글은 글자로 보인다", () => {
  const evil = "<img src=x onerror=alert(1)>\u202e";
  const body = trail({ request: { ...rejected, rejection_reason: evil } });
  const html = renderToStaticMarkup(
    <TrailView
      reading={{ body, problem: null, loading: false, reload: async () => true }}
      user="fin-kim"
    />,
  );
  expect(html).not.toContain("<img");
  expect(html).toContain("\\u202e");
  const odd = { state: "melted", at: AT.judged } as unknown as Trail["judgement"];
  expect(stage(1, trail({ judgement: odd }))).toContain("알 수 없는 상태: melted");
});
