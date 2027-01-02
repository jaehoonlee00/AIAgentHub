import type { Run, SessionEvent } from "../shared/contract";
import { endOf } from "../shared/events";
import { isRequestId } from "../shared/route";
import { type ToolCall, TRANSFER_TOOL } from "../shared/states";

export type Call = ToolCall & { callId: string; arguments: unknown; result?: string };

export type Step =
  | { kind: "call"; seq: number; call: Call }
  | { kind: "answer"; seq: number; text: string }
  | { kind: "unknown"; seq: number; type: string };

/** 실행 하나에서 일어난 일. 차례는 이벤트의 차례다. */
export type RunView = {
  id: string;
  /** 질문으로 시작한 실행이면 그 질문. 재개한 실행에는 없다 */
  question?: string;
  steps: Step[];
  status: string;
  errorCode?: string | null;
  /** 세션 조회가 준 것. 이벤트가 먼저 왔으면 아직 없다 */
  run?: Run;
};

/** 세션 조회의 실행과 이벤트를 합친다. 실행의 끝은 이벤트를 먼저 믿는다(조회보다 새것일 수 있다). */
export function timeline(runs: Run[], events: SessionEvent[]): RunView[] {
  const ids = new Set([...runs.map((run) => run.run_id), ...events.map((event) => event.run_id)]);
  return [...ids].map((id) => {
    const run = runs.find((each) => each.run_id === id);
    const mine = events.filter((event) => event.run_id === id);
    const end = endOf(events, id);
    const view: RunView = {
      id,
      steps: steps(mine),
      status: end ? end.type.slice("run.".length) : (run?.status ?? "running"),
      errorCode: end ? text(end.data.error_code) : run?.error_code,
      run,
    };
    const asked = mine.find((event) => event.type === "message.user");
    if (asked) view.question = text(asked.data.text);
    else if (run && !run.resumes_run_id) view.question = run.message;
    return view;
  });
}

const SILENT = new Set([
  "message.user",
  "run.started",
  "run.completed",
  "run.failed",
  "run.interrupted",
]);

function steps(events: SessionEvent[]): Step[] {
  const found: Step[] = [];
  const calls = new Map<string, Call>();
  for (const { seq, type, at, data } of events) {
    if (type === "tool.started" || type === "tool.completed") {
      const callId = text(data.call_id);
      let call = calls.get(callId);
      if (!call) {
        call = { callId, tool: text(data.tool), arguments: data.arguments };
        calls.set(callId, call);
        found.push({ kind: "call", seq, call });
      }
      if (type === "tool.completed") {
        call.completed = {
          status: data.status,
          error_kind: data.error_kind,
          denial: data.denial,
          at,
        };
        call.result = text(data.result);
      }
    } else if (type === "message.assistant") {
      found.push({ kind: "answer", seq, text: text(data.text) });
    } else if (!SILENT.has(type)) {
      found.push({ kind: "unknown", seq, type });
    }
  }
  return found;
}

function text(value: unknown): string {
  return typeof value === "string" ? value : (JSON.stringify(value) ?? "");
}

export type Transfer = {
  request_id: string;
  status: string;
  from_department: string;
  to_department: string;
  expense_item: string;
  quarter: string;
  amount: number;
};

/**
 * 접수된 신청. **접수 도구의 결과 JSON에서만 읽는다.** 모델의 답이나 도구의 입력에서 채우지 않는다.
 * 접수 도구의 성공한 호출이 아니면 undefined, 성공이라는데 읽지 못하면 null이다.
 */
export function transferOf(call: Call): Transfer | null | undefined {
  if (call.tool !== TRANSFER_TOOL || call.completed?.status !== "ok") return undefined;
  try {
    const body = JSON.parse(call.result ?? "");
    const texts = ["status", "from_department", "to_department", "expense_item", "quarter"];
    const good =
      typeof body?.request_id === "string" &&
      isRequestId(body.request_id) &&
      texts.every((name) => typeof body[name] === "string") &&
      Number.isSafeInteger(body.amount);
    return good ? body : null;
  } catch {
    return null;
  }
}
