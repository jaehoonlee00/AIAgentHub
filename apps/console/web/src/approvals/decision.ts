import type { TransferRequest } from "../shared/contract";
import type { Answer, Problem } from "../shared/server";
import {
  DECISION_UNKNOWN,
  decisionProblem,
  readProblem,
  requestState,
  type State,
} from "../shared/states";

type Settled = Exclude<Answer<TransferRequest>, { kind: "ended" }>;

/**
 * 승인할 신청 하나의 화면이 쥔 것. 조회와 결정은 한 번에 하나만 돈다.
 * 결정의 답이 곧 지금의 신청이라 조회의 답과 한자리에 둔다(그래서 useReading을 쓰지 않는다).
 */
export type Desk = {
  request: TransferRequest | null;
  /** 마지막 조회가 되지 않았다 */
  problem: Problem | null;
  doing: "read" | "approve" | "reject" | null;
  /** 결과를 모르는 결정. unread: 그 답 뒤로 아직 읽지 못했다. read: 읽었는데 여전히 승인 대기다. */
  unknown: "unread" | "read" | null;
  /** 결정이 되지 않은 까닭 */
  notice: State | null;
};

export type Step =
  | { type: "start"; doing: "read" | "approve" | "reject" }
  | { type: "read"; answer: Settled }
  | { type: "decided"; answer: Settled }
  /** 사유가 규칙에 맞지 않아 보내지 않았다 */
  | { type: "misfit" };

export const OPENED: Desk = {
  request: null,
  problem: null,
  doing: "read",
  unknown: null,
  notice: null,
};

const MISFIT: Problem = { kind: "problem", status: 400, code: "invalid_request" };

export function step(desk: Desk, now: Step): Desk {
  switch (now.type) {
    case "start":
      if (now.doing === "read") return { ...desk, doing: "read", notice: null };
      return { ...desk, doing: now.doing, notice: null };
    case "misfit":
      return { ...desk, notice: decisionProblem(MISFIT) };
    case "read": {
      const { answer } = now;
      if (answer.kind !== "ok")
        return { ...desk, doing: null, problem: answer.kind === "problem" ? answer : null };
      const request = answer.body;
      const unknown = desk.unknown && undecided(request) ? "read" : null;
      return { ...desk, doing: null, problem: null, request, unknown };
    }
    case "decided": {
      const { answer } = now;
      if (answer.kind === "ok")
        return { ...desk, doing: null, problem: null, request: answer.body, unknown: null };
      if (answer.kind === "unknown") return { ...desk, doing: null, unknown: "unread" };
      const doing = mustReadAfter(answer) ? "read" : null;
      return { ...desk, doing, notice: decisionProblem(answer) };
    }
  }
}

/** 쥔 신청이 낡았거나(409) 더는 볼 수 없을 수 있다(403, 404). 결정의 답을 받고 바로 다시 읽는다. */
export function mustReadAfter(answer: Settled): boolean {
  return answer.kind === "problem" && [403, 404, 409].includes(answer.status);
}

/** 아직 결정되지 않은 신청인지. 기록이 어긋난 것은 아니다. */
export function undecided(request: TransferRequest): boolean {
  return request.status === "pending" && request.applied === false;
}

/** 지금 결정을 보낼 수 있는지. 결과를 모르는 결정이 있으면 그 답 뒤에 읽은 다음이다. */
export function canDecide(desk: Desk): boolean {
  return (
    desk.doing === null &&
    desk.problem === null &&
    desk.unknown !== "unread" &&
    desk.request !== null &&
    undecided(desk.request)
  );
}

const SENDING: State = {
  label: "답을 기다리는 중",
  text: "결정을 보냈습니다. 반영됐는지는 답이 와야 압니다.",
  tone: "busy",
};
const READING: State = { label: "읽는 중", text: "지금의 상태를 읽고 있습니다.", tone: "busy" };

// 조회의 실패를 적는 글에는 "바뀐 것은 없습니다"가 있다. 결과를 모르는 결정 옆에서는 틀린 말이 된다.
const NOT_READ: State = {
  label: "오류",
  text: "지금의 상태를 읽지 못했습니다. 잠시 뒤 다시 읽어 주세요.",
  tone: "error",
};

const STILL_PENDING: State = {
  label: "결과를 모름",
  text: "다시 읽었을 때는 아직 승인 대기입니다. 앞에 보낸 결정이 늦게 반영될 수 있습니다. 잠시 뒤 한 번 더 읽어 보고, 그래도 그대로면 다시 보내 주세요.",
  tone: "unsure",
};

/** 화면의 맨 위에 적을 지금의 상태들. 쥔 신청이 낡았을 수 있으면 그 상태를 지금의 것처럼 적지 않는다. */
export function nowStates(desk: Desk): State[] {
  const { request, problem, doing, unknown } = desk;
  if (doing === "approve" || doing === "reject") return [SENDING];
  const states: State[] = [];
  if (unknown === "unread" || (unknown && (doing === "read" || problem)))
    states.push(DECISION_UNKNOWN);
  if (doing === "read") return [...states, READING];
  if (problem && unknown && problem.status >= 500) return [...states, NOT_READ];
  if (problem) return [...states, readProblem(problem, "request")];
  if (unknown === "unread" || !request) return states;
  states.push(requestState(request));
  if (unknown === "read") states.push(STILL_PENDING);
  return states;
}
