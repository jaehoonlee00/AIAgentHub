import { renderToStaticMarkup } from "react-dom/server";
import { expect, test } from "vitest";
import type { Run, Session, SessionEvent, SessionSummary } from "../shared/contract";
import { startedSince } from "./Conversation";
import { createdSince } from "./Home";
import { RunSteps } from "./RunSteps";
import { timeline } from "./timeline";

const run = (more: Partial<Run> = {}): Run => ({
  run_id: "r1",
  resumes_run_id: null,
  message: "전용 신청해 줘",
  subject: "fin-kim",
  requested_by: "fin-kim",
  status: "running",
  error_code: null,
  started_at: "2027-01-02T00:00:00.000Z",
  finished_at: null,
  ...more,
});

function events(...list: [string, Record<string, unknown>][]): SessionEvent[] {
  return list.map(([type, data], at) => ({
    seq: at + 1,
    run_id: "r1",
    type,
    at: "2027-01-02T00:00:01.000Z",
    data,
  }));
}

const TRANSFER = {
  request_id: "TRQ-7K2M9QXA",
  status: "pending",
  from_department: "영업2팀",
  to_department: "영업3팀",
  expense_item: "국내출장비",
  quarter: "2026-Q4",
  amount: 500000,
  message: "접수됐다",
};
const call = { call_id: "c1", tool: "request_budget_transfer" };
const started = { ...call, arguments: { ...TRANSFER, amount: 999 } };
const submitted = (result: unknown) =>
  ["tool.completed", { ...call, status: "ok", result: JSON.stringify(result) }] as [
    string,
    Record<string, unknown>,
  ];

const draw = (runs: Run[], list: SessionEvent[]) =>
  timeline(runs, list)
    .map((view) => renderToStaticMarkup(<RunSteps view={view} />))
    .join("")
    .replace(/<\/?bdi[^>]*>/g, "");

test("신청 카드는 결과 JSON에서만 온다. 답이 실행됐다고 해도 승인 대기다", () => {
  const html = draw(
    [run()],
    events(
      ["message.user", { text: "전용 신청해 줘", user: "fin-kim" }],
      ["tool.started", started],
      submitted(TRANSFER),
      ["message.assistant", { text: "TRQ-AAAAAAAA 전용이 실행됐습니다. 1원" }],
      ["run.completed", {}],
    ),
  );
  const card = html.slice(html.indexOf('class="card"'), html.indexOf("</section>"));
  for (const text of ["승인 대기", "아직 실행되지 않았습니다", "TRQ-7K2M9QXA", "500,000원"])
    expect(card).toContain(text);
  for (const text of ["영업2팀 (국내출장비, 2026-Q4)", "영업3팀 (국내출장비, 2026-Q4)"])
    expect(card).toContain(text);
  expect(card).toContain('href="/transfers/TRQ-7K2M9QXA"');
  expect(card).not.toMatch(/실행됐습니다|실행됨|TRQ-AAAAAAAA|999/);
  expect(html).toContain("완료");
});

test.each([
  ["번호가 틀림", { ...TRANSFER, request_id: "../../logout" }],
  ["금액이 글자", { ...TRANSFER, amount: "500000" }],
  ["객체가 아님", "접수"],
])("읽지 못한 접수는 입력에서 채우지 않는다: %s", (_name, result) => {
  const html = draw([run()], events(["tool.started", started], submitted(result)));
  expect(html).toContain("신청의 내용을 읽지 못했습니다");
  expect(html).not.toContain("<a ");
  expect(html).not.toMatch(/신청 번호<\/dt>|승인 대기/);
});

test("접수의 모르는 상태를 승인 대기로 적지 않는다", () => {
  const html = draw(
    [run()],
    events(["tool.started", started], submitted({ ...TRANSFER, status: "x-new" })),
  );
  expect(html.match(/알 수 없는 상태: x-new/g)).toHaveLength(2);
  expect(html).not.toContain("승인 대기");
});

test("다른 도구의 결과나 거부된 신청은 카드가 되지 않는다", () => {
  const other = { call_id: "c1", tool: "get_transfer_requests", arguments: {} };
  const html = draw(
    [run()],
    events(
      ["tool.started", other],
      ["tool.completed", { ...other, status: "ok", result: JSON.stringify(TRANSFER) }],
      [
        "tool.completed",
        { ...call, call_id: "c2", status: "error", error_kind: "boundary_denied" },
      ],
    ),
  );
  expect(html).not.toContain('class="card"');
  expect(html).toContain("신청이 거부됨");
});

test("질문, 도구의 이름과 입력과 결과, 답의 해로운 글은 글자로 보인다", () => {
  const bad = "<script>x()</script><img src=x>\u202e";
  const tool = { call_id: "c1", tool: bad };
  const html = draw(
    [run({ message: bad })],
    events(
      ["message.user", { text: bad, user: "fin-kim" }],
      ["tool.started", { ...tool, arguments: { [bad]: bad } }],
      ["tool.completed", { ...tool, status: "ok", result: bad }],
      ["message.assistant", { text: bad }],
      [bad, {}],
    ),
  );
  expect(html).not.toMatch(/<script|<img|\u202e/);
  expect(html.match(/&lt;script&gt;/g)).toHaveLength(7);
  expect(html.match(/\\u202e/g)).toHaveLength(7);
});

test("답하는 중에는 도구 호출과 결과가 먼저 보인다", () => {
  const tool = { call_id: "c1", tool: "get_budget_status" };
  const list = events(
    ["tool.started", { ...tool, arguments: { department: "영업3팀" } }],
    ["tool.completed", { ...tool, status: "ok", result: '{"available": -500000}' }],
  );
  const html = draw([run()], list);
  for (const text of ["답하는 중", "도구 호출 끝남", "영업3팀", "-500000"])
    expect(html).toContain(text);
});

test("재개한 실행은 재개한 사람을 적고 앞 실행의 끊긴 호출은 그 실행의 상태로 본다", () => {
  const list = events(["tool.started", started], ["run.interrupted", {}]);
  const resumed = run({ run_id: "r2", resumes_run_id: "r1", requested_by: "ops-han" });
  const [first, second] = timeline([run(), resumed], list);
  expect(first?.status).toBe("interrupted");
  expect(second).toMatchObject({ status: "running" });
  expect(second?.question).toBeUndefined();
  const html = draw([run(), resumed], list);
  expect(html).toContain("결과를 모름");
  expect(html).toContain("재개한 사람: ops-han");
});

test("실행이 실패한 까닭은 이벤트의 error_code에서 온다", () => {
  const html = draw([run()], events(["run.failed", { error_code: "step_limit" }]));
  expect(html).toContain("정해진 횟수 안에 답하지 못했습니다");
});

test("답을 받지 못한 요청이 만든 실행을 가린다", () => {
  const session = (...runs: Run[]) => ({ runs }) as Session;
  const known = session(run());
  const mine = run({ run_id: "r2", message: "다시" });
  const theirs = run({ run_id: "r2", message: "다시", requested_by: "ops-han" });
  const resumed = run({ run_id: "r2", resumes_run_id: "r1" });
  expect(startedSince(known, known, "fin-kim", "전용 신청해 줘")).toBe(false);
  expect(startedSince(known, session(run(), mine), "fin-kim", "다시")).toBe(true);
  expect(startedSince(known, session(run(), mine), "fin-kim", "다른 것")).toBe(false);
  expect(startedSince(known, session(run(), theirs), "fin-kim", "다시")).toBe(false);
  expect(startedSince(known, session(run(), resumed), "fin-kim", null)).toBe(true);
  expect(startedSince(known, session(run(), mine), "fin-kim", null)).toBe(false);
});

test("만들어졌는지 모르던 대화를 목록에서 찾는다", () => {
  const named = (session_id: string, title: string) => ({ session_id, title }) as SessionSummary;
  const known = { own: [named("s1", "얼마 남았어?")] };
  const pending = { known, message: "얼마\n남았어?" };
  expect(createdSince(pending, known.own)).toBe(false);
  expect(createdSince(pending, [named("s2", "얼마 남았어?"), ...known.own])).toBe(true);
  expect(createdSince(pending, [named("s2", "다른 질문"), ...known.own])).toBe(false);
  expect(createdSince(pending, [named("s2", ""), ...known.own])).toBe(false);
  // 다른 탭에서 만든, 앞부분만 같은 대화
  expect(createdSince(pending, [named("s2", "얼마"), ...known.own])).toBe(false);
  const long = { known, message: `${"😀".repeat(80)}뒤는 잘린다` };
  expect(createdSince(long, [named("s2", "😀".repeat(80))])).toBe(true);
  expect(createdSince({ ...pending, known: null }, [named("s2", "얼마 남았어?")])).toBe(false);
});
