import { describe, expect, test } from "vitest";
import * as states from "./states";

const { runState, toolState, askProblem, readProblem, requestState, decisionProblem } = states;

// 계약이 적은 값을 그대로 읽어, 표에서 빠진 값이 있으면 실패하게 한다.
const contracts = import.meta.glob<string>(
  [
    "../../../../../contracts/harness/event.schema.json",
    "../../../../../contracts/approvals/openapi.yaml",
  ],
  { query: "?raw", import: "default", eager: true },
);
const [approvals = "", events = ""] = Object.keys(contracts)
  .sort()
  .map((path) => contracts[path]);

function valuesOf(name: string): string[] {
  const found = new RegExp(`"${name}": \\{\\s*"enum": \\[([^\\]]*)\\]`).exec(events)?.[1];
  return JSON.parse(`[${found}]`);
}

const UNKNOWN = "알 수 없는 상태";
const problem = (status: number, code: string, reason?: string) =>
  ({ kind: "problem", status, code, ...(reason && { reason }) }) as const;

describe("실행", () => {
  test.each([
    ["running", "답하는 중", "아직 끝나지"],
    ["completed", "완료", undefined],
    ["interrupted", "중단됨", "이어서 할 수 있습니다"],
  ])("%s", (status, label, text) => {
    const state = runState(status, null);
    expect(state.label).toBe(label);
    if (text) expect(state.text).toContain(text);
  });

  test.each([
    ["model_auth_failed", "다시 해도 같습니다"],
    ["model_unavailable", "모델에 닿지 못했습니다"],
    ["model_error", "모델이 오류를 냈습니다"],
    ["step_limit", "나눠 물을 수 있습니다"],
    ["agent_definition_invalid", "에이전트의 정의가 틀렸습니다"],
    ["internal_error", "플랫폼의 오류입니다"],
  ])("failed, %s", (code, text) => {
    expect(runState("failed", code)).toMatchObject({
      label: "오류",
      text: expect.stringContaining(text),
    });
  });

  test("계약의 error_code를 모두 안다", () => {
    const codes = valuesOf("error_code");
    expect(codes).toHaveLength(6);
    for (const code of codes) expect(runState("failed", code).value).toBeUndefined();
  });

  test("재개는 중단됐거나 실패한 것만", () => {
    const all = ["running", "completed", "interrupted", "failed", "paused"];
    expect(all.filter(states.canResume)).toEqual(["interrupted", "failed"]);
    expect(states.RESUMED_BY_OPERATOR).toContain("전용 신청은 접수되지 않습니다");
  });

  test.each(["paused", "", "constructor", "toString"])("모르는 상태 %j", (status) => {
    expect(runState(status)).toMatchObject({ label: UNKNOWN, value: status });
    expect(runState("failed", status)).toMatchObject({ value: status });
  });
});

describe("도구 호출", () => {
  const QUERY = "get_budget_status";
  const TRANSFER = states.TRANSFER_TOOL;
  const run = {
    status: "running",
    subject: "fin-kim",
    requested_by: "fin-kim",
    started_at: "2027-01-02T00:00:00.000Z",
  };
  const at = "2027-01-02T00:00:10.000Z";
  const failed = (tool: string, error_kind: unknown, denial?: unknown) =>
    toolState({ tool, completed: { status: "error", error_kind, denial, at } }, run);

  test.each([
    [QUERY, "running", "도구 호출 중"],
    [TRANSFER, "running", "도구 호출 중"],
    [QUERY, "interrupted", "결과를 받지 못함"],
    [QUERY, "failed", "결과를 받지 못함"],
    [TRANSFER, "interrupted", "결과를 모름"],
    [TRANSFER, "failed", "결과를 모름"],
    [TRANSFER, "paused", UNKNOWN],
  ])("시작만 있는 %s, 실행은 %s", (tool, status, label) => {
    expect(toolState({ tool }, { ...run, status }).label).toBe(label);
  });

  test("끝난 호출", () => {
    const completed = { status: "ok", at };
    expect(toolState({ tool: QUERY, completed }, run).label).toBe("도구 호출 끝남");
    expect(toolState({ tool: TRANSFER, completed }, run)).toMatchObject({
      label: "승인 대기",
      text: expect.stringContaining("아직 실행되지 않았습니다"),
    });
    const odd = toolState({ tool: QUERY, completed: { status: "partial", at } }, run);
    expect(odd).toMatchObject({ label: UNKNOWN, value: "partial" });
  });

  test.each([
    ["not_available", QUERY, "보내지 않음", "없는 도구"],
    ["not_asked", QUERY, "보내지 않음", "묻지 않은 지표"],
    ["not_provided", QUERY, "보내지 않음", "주지 않는 도구"],
    ["too_many_calls", QUERY, "보내지 않음", "도구의 수를 넘었습니다"],
    ["one_write_per_response", TRANSFER, "보내지 않음", "접수된 것이 없습니다"],
    ["write_after_human_text", TRANSFER, "보내지 않음", "다시 요청하면 신청합니다"],
    ["context_mismatch", QUERY, "결과를 쓰지 않음", "판이 달라"],
    ["context_mismatch", TRANSFER, "결과를 모름", "판이 달라"],
    ["call_failed", QUERY, "오류", "바뀐 것은 없습니다"],
    ["call_failed", TRANSFER, "결과를 모름", "다시 신청하지 말고"],
    ["boundary_denied", QUERY, "호출이 거부됨", "도구 경계가 막았습니다"],
    ["boundary_denied", TRANSFER, "신청이 거부됨", "접수되지 않았습니다. 도구 경계가 막았습니다"],
  ])("%s, %s", (kind, tool, label, text) => {
    expect(failed(tool, kind)).toMatchObject({ label, text: expect.stringContaining(text) });
  });

  test.each([
    ["not_requester", "전용을 신청할 권한이 없습니다"],
    ["over_limit", "건당 한도"],
    ["policy_denied", "권한이 없습니다"],
    ["contract_violation", "업무 규칙"],
    ["unchecked", "권한의 문제가 아닙니다"],
    ["not_allowed", "쓸 수 없는 도구"],
    ["rate_limited", "신청의 수를 넘었습니다"],
  ])("denial %s", (denial, text) => {
    const state = failed(TRANSFER, "boundary_denied", denial);
    expect(state).toMatchObject({ label: "신청이 거부됨", text: expect.stringContaining(text) });
    expect(state.text).toContain("접수되지 않았습니다");
    expect(state.text).not.toContain("짐작");
  });

  test("계약의 error_kind와 denial을 모두 안다", () => {
    expect(valuesOf("error_kind")).toHaveLength(9);
    expect(valuesOf("denial")).toHaveLength(7);
    for (const kind of valuesOf("error_kind")) expect(failed(TRANSFER, kind).value).toBeUndefined();
    for (const denial of valuesOf("denial"))
      expect(failed(TRANSFER, "boundary_denied", denial).value).toBeUndefined();
  });

  test("운영자가 재개한 실행의 거부", () => {
    const completed = {
      status: "error",
      error_kind: "boundary_denied",
      denial: "not_requester",
      at: "2027-01-02T00:10:00.000Z",
    };
    const state = toolState({ tool: TRANSFER, completed }, { ...run, requested_by: "ops-han" });
    expect(state.text).toBe("운영자가 재개한 대화라 신청은 접수되지 않습니다.");
  });

  test.each([
    ["2027-01-02T00:03:20.000Z", false],
    ["2027-01-02T00:03:20.001Z", true],
  ])("200초를 넘게 걸렸을 때만 짐작을 덧붙인다: %s", (late, guessed) => {
    const completed = {
      status: "error",
      error_kind: "boundary_denied",
      denial: "not_requester",
      at: late,
    };
    const state = toolState({ tool: TRANSFER, completed }, run);
    expect(state.text?.includes("짐작")).toBe(guessed);
  });

  test("모르는 값", () => {
    expect(failed(QUERY, "melted")).toMatchObject({ label: UNKNOWN, value: "melted" });
    expect(failed(QUERY, undefined)).toMatchObject({ label: UNKNOWN });
    expect(failed(TRANSFER, "boundary_denied", "full_moon")).toMatchObject({
      label: "신청이 거부됨",
      text: expect.stringContaining("알 수 없는 까닭"),
      value: "full_moon",
    });
  });
});

describe("질문과 재개", () => {
  test.each([
    [409, "run_in_progress", "이미 답하는 중"],
    [409, "resume_required", "먼저 재개"],
    [409, "nothing_to_resume", "이미 끝까지"],
    [400, "invalid_request", "8,000자"],
    [403, "not_session_owner", "할 수 없는 일"],
    [404, "session_not_found", "그런 대화가 없거나 볼 수 없습니다"],
    [404, "agent_not_found", "운영자가 고쳐야"],
    [503, "service_unreachable", "시작된 실행이 없습니다"],
    [503, "identity_unavailable", "시작된 실행이 없습니다"],
  ])("%i %s", (status, code, text) => {
    expect(askProblem(problem(status, code)).text).toContain(text);
  });

  test("결과를 모르는 것과 모르는 코드", () => {
    expect(states.RUN_UNKNOWN).toMatchObject({ label: "결과를 모름" });
    expect(states.RUN_STILL_UNKNOWN).toMatchObject({ label: "결과를 모름" });
    expect(askProblem(problem(418, "teapot"))).toMatchObject({ label: UNKNOWN, value: "teapot" });
  });

  test.each([
    ["", false],
    ["가", true],
    ["😀".repeat(8000), true],
    ["가".repeat(8001), false],
  ])("질문의 길이(%#)", (text, fits) => {
    expect(states.questionFits(text)).toBe(fits);
  });
});

describe("신청과 결정", () => {
  test.each([
    ["pending", false, "승인 대기", "아직 실행되지 않았습니다"],
    ["approved", false, "승인됨, 실행을 기다림", "다시 승인하지 않아도"],
    ["executed", true, "실행됨", "원장에 반영"],
    ["rejected", false, "거절됨", "승인권자가 거절"],
    ["failed", false, "실행 실패", "잔액이 모자라"],
  ])("%s", (status, applied, label, text) => {
    const state = requestState({ status, applied });
    expect(state).toMatchObject({ label, text: expect.stringContaining(text) });
    const wrong = requestState({ status, applied: !applied });
    expect(wrong.label).toBe("기록이 어긋남");
    expect(wrong.value).toBe(`status=${status}, applied=${!applied}`);
  });

  test("계약의 신청의 상태를 모두 안다", () => {
    const found = /\n {4}Status:\n {6}type: string\n {6}enum: \[([^\]]*)\]/.exec(approvals)?.[1];
    const all = (found ?? "").split(", ");
    expect(all).toHaveLength(5);
    for (const status of all)
      expect(requestState({ status, applied: status === "executed" }).value).toBeUndefined();
    const odd = requestState({ status: "frozen", applied: true });
    expect(odd).toMatchObject({ label: UNKNOWN, value: "frozen" });
  });

  test("목록의 403은 빈 목록이 아니다", () => {
    const denied = problem(403, "not_permitted", "not_budget_owner");
    expect(readProblem(denied, "requests").label).toBe("책임지는 부서가 없음");
    expect(readProblem(problem(403, "not_permitted"), "requests").label).toBe("볼 수 없음");
  });

  test.each([
    [403, "not_permitted", "not_budget_owner", "결정이 거부됨", "책임자가 아닙니다"],
    [403, "not_permitted", "self_approval", "결정이 거부됨", "자기가 낸 신청"],
    [403, "not_permitted", "not_permitted", "결정이 거부됨", "권한이 없습니다"],
    [403, "not_permitted", undefined, "결정이 거부됨", "권한이 없습니다"],
    [409, "already_decided", undefined, "이미 결정됨", "먼저 받아들여진 결정"],
    [400, "invalid_request", undefined, "고칠 것", "200자 이하의 한 줄"],
    [404, "request_not_found", undefined, "없음", "그런 신청이 없거나 볼 수 없습니다"],
    [503, "record_failed", undefined, "오류", "바뀐 것이 없습니다"],
    [503, "policy_unavailable", undefined, "오류", "바뀐 것이 없습니다"],
    [503, "ledger_unavailable", undefined, "오류", "바뀐 것이 없습니다"],
    [503, "credentials_unavailable", undefined, "오류", "바뀐 것이 없습니다"],
    [503, "identity_unavailable", undefined, "오류", "바뀐 것이 없습니다"],
    [503, "service_unreachable", undefined, "오류", "바뀐 것이 없습니다"],
  ])("결정의 %i %s %s", (status, code, reason, label, text) => {
    const state = decisionProblem(problem(status, code, reason));
    expect(state).toMatchObject({ label, text: expect.stringContaining(text) });
    if (status === 403) expect(state.text).toContain("신청이 바뀌지 않았습니다");
  });

  test("결과를 모르는 결정과 모르는 코드", () => {
    expect(states.DECISION_UNKNOWN).toMatchObject({
      label: "결과를 모름",
      text: expect.stringContaining("다시 보내지 말고"),
    });
    expect(decisionProblem(problem(418, "teapot"))).toMatchObject({ value: "teapot" });
  });

  test.each([
    ["", false],
    ["4분기 영업2팀 행사 예정", true],
    ["가".repeat(200), true],
    ["가".repeat(201), false],
    ["두\n줄", false],
    ["방향\u202e", false],
  ])("거절 사유(%#)", (text, fits) => {
    expect(states.reasonFits(text)).toBe(fits);
  });
});

describe("조회의 실패", () => {
  test.each([
    ["session", 404, "그런 대화가 없거나 볼 수 없습니다."],
    ["request", 404, "그런 신청이 없거나 볼 수 없습니다."],
    ["request", 403, "그런 신청이 없거나 볼 수 없습니다."],
    ["trail", 404, "그런 신청이 없거나 볼 수 없습니다."],
  ] as const)("%s %i", (reading, status, text) => {
    expect(readProblem(problem(status, "x"), reading).text).toBe(text);
  });

  test("503과 모르는 코드", () => {
    const state = readProblem(problem(503, "policy_unavailable"), "trail");
    expect(state.text).toContain("지금은 확인할 수 없습니다");
    expect(readProblem(problem(418, "teapot"), "sessions").value).toBe("teapot");
  });
});

describe("처리 기록", () => {
  const request = (status: string, decided_by: string | null = "lead-park") => ({
    status,
    decided_by,
    applied: status === "executed",
  });

  test("판정과 도구 호출", () => {
    expect(states.recordState("found")).toBeUndefined();
    expect(states.recordState("not_found")?.label).toBe("찾지 못함");
    expect(states.recordState("lost")?.label).toBe(UNKNOWN);
  });

  test.each([
    ["not_yet", request("pending", null), "아직 결정되지 않음"],
    ["not_found", request("pending", null), "찾지 못함"],
    ["found", request("executed"), "승인됨"],
    ["found", request("failed"), "승인됨"],
    ["found", request("rejected"), "거절됨"],
    ["found", request("frozen"), UNKNOWN],
    ["lost", request("executed"), UNKNOWN],
  ])("결정 %s", (state, of, label) => {
    expect(states.decisionState(state, of).label).toBe(label);
  });

  test("기록에 없는 결정은 신청 줄의 결정과 함께 적는다", () => {
    expect(states.decisionState("not_found", request("rejected"))).toMatchObject({
      label: "거절됨",
      text: expect.stringContaining("기록에서는 찾지 못했습니다"),
    });
  });

  test.each([
    ["executed", "executed", "실행됨"],
    ["failed", "failed", "실행 실패"],
    ["waiting", "approved", "승인됐고 실행을 기다림"],
    ["not_yet", "pending", "아직 실행되지 않음"],
    ["never", "rejected", "실행되지 않음"],
    ["melted", "executed", UNKNOWN],
  ])("실행 %s", (state, status, label) => {
    expect(states.executionState(state, request(status)).label).toBe(label);
  });
});
