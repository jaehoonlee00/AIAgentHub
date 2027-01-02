import type { TransferRequest } from "./contract";
import type { Problem } from "./server";

/**
 * 값에서 상태와 글을 정하는 표. 원본은 contracts/console/README.md의 "상태와 글"이다.
 * 서비스가 준 값만 보고 정한다. 모델의 답에서 미루지 않는다. 모르는 값은 unknownState로 보인다.
 */
export type State = {
  label: string;
  text?: string;
  tone: "plain" | "busy" | "good" | "waiting" | "blocked" | "error" | "unsure";
  /** 모르는 값이나 어긋난 값. 믿지 않는 글로 그린다 */
  value?: string;
};

export function unknownState(value: unknown): State {
  const shown = typeof value === "string" ? value : (JSON.stringify(value) ?? "없음");
  return { label: "알 수 없는 상태", tone: "unsure", value: shown };
}

/** 물려받은 이름(`constructor` 등)에 속지 않고 찾는다. */
function lookUp<T>(table: Record<string, T>, key: string | undefined): T | undefined {
  return key !== undefined && Object.hasOwn(table, key) ? table[key] : undefined;
}

// 실행

const RUN_ERRORS: Record<string, string> = {
  model_auth_failed:
    "모델에 들어가지 못했습니다. 운영자가 설정을 고쳐야 합니다. 다시 해도 같습니다.",
  model_unavailable: "모델에 닿지 못했습니다. 잠시 뒤 재개할 수 있습니다.",
  model_error: "모델이 오류를 냈습니다. 재개할 수 있습니다.",
  step_limit: "정해진 횟수 안에 답하지 못했습니다. 재개하거나 나눠 물을 수 있습니다.",
  agent_definition_invalid: "에이전트의 정의가 틀렸습니다. 운영자가 고쳐야 합니다.",
  internal_error: "플랫폼의 오류입니다. 재개할 수 있습니다.",
};

export function runState(status: string, errorCode?: string | null): State {
  switch (status) {
    case "running":
      return { label: "답하는 중", text: "아직 끝나지 않았습니다.", tone: "busy" };
    case "completed":
      return { label: "완료", tone: "good" };
    case "interrupted":
      return { label: "중단됨", text: "멈췄고 이어서 할 수 있습니다.", tone: "waiting" };
    case "failed": {
      // 대화의 목록에는 까닭이 없다.
      if (errorCode === undefined) return { label: "오류", tone: "error" };
      const text = lookUp(RUN_ERRORS, errorCode ?? undefined);
      if (text) return { label: "오류", text, tone: "error" };
      return { ...unknownState(errorCode), label: "오류, 알 수 없는 까닭", tone: "error" };
    }
    default:
      return unknownState(status);
  }
}

export function canResume(status: string): boolean {
  return status === "interrupted" || status === "failed";
}

export const RESUMED_BY_OPERATOR =
  "재개하면 조회만 이어지고 전용 신청은 접수되지 않습니다. 이 대화를 만든 사람이 직접 다시 요청해야 합니다.";

// 도구 호출

export const TRANSFER_TOOL = "request_budget_transfer";

const NOT_SENT: Record<string, string> = {
  not_available: "이 에이전트에 없는 도구입니다.",
  not_asked: "묻지 않은 지표를 조회하려 했습니다.",
  not_provided: "물은 지표를 주지 않는 도구입니다.",
  too_many_calls: "한 번에 부를 수 있는 도구의 수를 넘었습니다.",
  one_write_per_response: "전용 신청을 한 번에 둘 이상 내려 했습니다. 접수된 것이 없습니다.",
  write_after_human_text:
    "신청의 상태를 읽은 답에서는 새로 신청하지 않습니다. 다시 요청하면 신청합니다. 접수된 것이 없습니다.",
};

const TRANSFER_UNKNOWN: State = {
  label: "결과를 모름",
  text: "접수됐는지 아직 모릅니다. 다시 신청하지 말고 “내 신청이 접수됐는지” 먼저 물어 확인해 주세요.",
  tone: "unsure",
};

export const TRANSFER_SUBMITTED: State = {
  label: "승인 대기",
  text: "접수한 때의 상태입니다. 아직 실행되지 않았습니다.",
  tone: "waiting",
};

/** 접수됐다는 답이 왔지만 결과의 꼴이 계약과 다르다. */
export const TRANSFER_UNREADABLE: State = {
  ...unknownState("결과의 형식이 다름"),
  text: "접수됐다는 답이 왔지만 신청의 내용을 읽지 못했습니다. 다시 신청하지 말고 “내 신청이 접수됐는지” 먼저 물어 확인해 주세요.",
};

// 실행을 시작할 때의 로그인 토큰은 240초 넘게 남아 있다. 이보다 늦은 호출이면 그사이 끝났을 수 있다(계약의 200초).
const LOGIN_MAY_HAVE_ENDED_MS = 200_000;

export type ToolCall = {
  tool: string;
  /** tool.completed의 값. 아직 없으면 undefined */
  completed?: { status: unknown; error_kind?: unknown; denial?: unknown; at: string };
};

type RunOfCall = { status: string; subject?: string; requested_by?: string; started_at?: string };

export function toolState(call: ToolCall, run: RunOfCall): State {
  const transfer = call.tool === TRANSFER_TOOL;
  const { completed } = call;
  if (!completed) {
    if (run.status === "running") return { label: "도구 호출 중", tone: "busy" };
    if (!["interrupted", "failed", "completed"].includes(run.status))
      return unknownState(run.status);
    if (transfer) return TRANSFER_UNKNOWN;
    return {
      label: "결과를 받지 못함",
      text: "실행이 먼저 끝났습니다. 바뀐 것은 없습니다.",
      tone: "waiting",
    };
  }
  if (completed.status === "ok") {
    if (!transfer) return { label: "도구 호출 끝남", tone: "good" };
    return TRANSFER_SUBMITTED;
  }
  if (completed.status !== "error") return unknownState(completed.status);
  const kind = typeof completed.error_kind === "string" ? completed.error_kind : undefined;
  const notSent = lookUp(NOT_SENT, kind);
  if (notSent) return { label: "보내지 않음", text: notSent, tone: "blocked" };
  switch (kind) {
    case "context_mismatch": {
      const text = "계산에 쓴 정의의 판이 달라 결과를 버렸습니다.";
      if (transfer) return { ...TRANSFER_UNKNOWN, text: `${text} ${TRANSFER_UNKNOWN.text}` };
      return { label: "결과를 쓰지 않음", text, tone: "blocked" };
    }
    case "call_failed":
      if (transfer) return TRANSFER_UNKNOWN;
      return {
        label: "오류",
        text: "도구에 닿지 못했거나 도구가 오류를 냈습니다. 바뀐 것은 없습니다. 다시 물어도 됩니다.",
        tone: "error",
      };
    case "boundary_denied":
      return denied(transfer, completed, run);
    default:
      return unknownState(completed.error_kind);
  }
}

const DENIALS: Record<string, string> = {
  not_requester: "전용을 신청할 권한이 없습니다.",
  over_limit: "건당 한도를 넘었습니다.",
  policy_denied: "권한이 없습니다.",
  contract_violation:
    "업무 규칙에 맞지 않습니다(없는 부서나 비목, 같은 부서, 보내는 쪽의 잔액 부족 가운데 하나).",
  unchecked:
    "지금은 확인할 수 없어 막혔습니다. 권한의 문제가 아닙니다. 잠시 뒤 다시 요청할 수 있습니다.",
  not_allowed: "이 에이전트가 쓸 수 없는 도구입니다.",
  rate_limited: "한 답에서 낼 수 있는 신청의 수를 넘었습니다.",
};

function denied(
  transfer: boolean,
  completed: NonNullable<ToolCall["completed"]>,
  run: RunOfCall,
): State {
  const state: State = {
    label: transfer ? "신청이 거부됨" : "호출이 거부됨",
    tone: "blocked",
  };
  const opening = transfer ? "접수되지 않았습니다. " : "";
  const { denial } = completed;
  if (denial === undefined) return { ...state, text: `${opening}도구 경계가 막았습니다.` };
  const reason = typeof denial === "string" ? lookUp(DENIALS, denial) : undefined;
  if (!reason) {
    return { ...unknownState(denial), ...state, text: `${opening}알 수 없는 까닭입니다.` };
  }
  if (denial === "not_requester") {
    if (run.subject !== run.requested_by) {
      return { ...state, text: "운영자가 재개한 대화라 신청은 접수되지 않습니다." };
    }
    const elapsed = Date.parse(completed.at) - Date.parse(run.started_at ?? "");
    if (elapsed > LOGIN_MAY_HAVE_ENDED_MS) {
      return {
        ...state,
        text: `${opening}${reason} 짐작으로는, 답이 길어져 로그인 확인이 끝났을 수도 있습니다. 권한이 있다면 다시 요청하면 됩니다.`,
      };
    }
  }
  return { ...state, text: opening + reason };
}

// 질문과 재개

export const QUESTION_LIMIT = 8000;
export const QUESTION_RULE = "질문은 1자 이상 8,000자 이하입니다.";

/** 글자의 수는 코드 포인트로 센다. 서버와 같다. */
export function questionFits(text: string): boolean {
  const length = [...text].length;
  return length >= 1 && length <= QUESTION_LIMIT;
}

const NOT_ACCEPTED = "받아들여지지 않았습니다.";

/** 질문이나 재개가 거절됐다. 결과를 모르는 것은 RUN_UNKNOWN이다. */
export function askProblem(problem: Problem): State {
  switch (problem.code) {
    case "run_in_progress":
      return {
        label: "이미 답하는 중",
        text: `이 대화는 이미 답하는 중이어서 보낸 것은 ${NOT_ACCEPTED}`,
        tone: "blocked",
      };
    case "resume_required":
      return {
        label: "먼저 재개해야 함",
        text: `멈춘 대화입니다. 먼저 재개해 주세요. 질문은 ${NOT_ACCEPTED}`,
        tone: "blocked",
      };
    case "nothing_to_resume":
      return {
        label: "이어서 할 것이 없음",
        text: "이 대화는 이미 끝까지 답했습니다.",
        tone: "blocked",
      };
    case "session_not_found":
      return NO_SESSION;
    case "agent_not_found":
      return {
        label: "오류",
        text: `에이전트의 정의를 찾지 못했습니다. 운영자가 고쳐야 합니다. 질문은 ${NOT_ACCEPTED}`,
        tone: "error",
      };
  }
  if (problem.status === 400)
    return { label: "고칠 것", text: `${QUESTION_RULE} ${NOT_ACCEPTED}`, tone: "blocked" };
  if (problem.status === 403)
    return {
      label: "할 수 없음",
      text: `이 대화에 할 수 없는 일입니다. ${NOT_ACCEPTED}`,
      tone: "blocked",
    };
  if (problem.status === 503)
    return {
      label: "오류",
      text: "되지 않았고 시작된 실행이 없습니다. 잠시 뒤 다시 할 수 있습니다.",
      tone: "error",
    };
  return unknownState(problem.code);
}

export const RUN_UNKNOWN: State = {
  label: "결과를 모름",
  text: "시작됐는지 아직 모릅니다. 다시 보내지 말고 대화를 다시 읽어 확인해 주세요.",
  tone: "unsure",
};

/** 다시 읽었는데도 새 실행이 없다. 늦게 생길 수 있어 안 됐다고 하지 않는다. */
export const RUN_STILL_UNKNOWN: State = {
  label: "결과를 모름",
  text: "대화를 다시 읽었지만 보낸 것으로 시작된 실행이 아직 없습니다. 잠시 뒤 한 번 더 읽어 보고, 그래도 없으면 다시 보내 주세요.",
  tone: "unsure",
};

// 읽기(조회)의 실패

export const NO_SESSION: State = {
  label: "없음",
  text: "그런 대화가 없거나 볼 수 없습니다.",
  tone: "blocked",
};

export const NO_REQUEST: State = {
  label: "없음",
  text: "그런 신청이 없거나 볼 수 없습니다.",
  tone: "blocked",
};

const NO_DEPARTMENT: State = {
  label: "책임지는 부서가 없음",
  text: "책임지는 부서가 있어야 신청을 보고 결정할 수 있습니다.",
  tone: "blocked",
};

/** 조회가 되지 않았다. 무엇을 읽으려 했는지에 따라 없는 것의 글이 다르다. */
export function readProblem(
  problem: Problem,
  reading: "sessions" | "session" | "requests" | "request" | "trail",
): State {
  if (reading === "requests" && problem.status === 403) {
    if (problem.reason === "not_budget_owner") return NO_DEPARTMENT;
    return { label: "볼 수 없음", text: "신청의 목록을 볼 권한이 없습니다.", tone: "blocked" };
  }
  if (reading === "session" && problem.status === 404) return NO_SESSION;
  // 신청 하나는 남의 부서의 것이면 403이다. 없는 것과 같은 글을 보인다.
  if (reading === "request" && (problem.status === 404 || problem.status === 403))
    return NO_REQUEST;
  if (reading === "trail" && problem.status === 404) return NO_REQUEST;
  if (problem.status === 503 || problem.code === "internal_error")
    return {
      label: "오류",
      text: "지금은 확인할 수 없습니다. 바뀐 것은 없습니다. 잠시 뒤 다시 읽어 주세요.",
      tone: "error",
    };
  return unknownState(problem.code);
}

// 신청과 결정

/** 신청의 지금 상태. status와 applied를 함께 본다. */
export function requestState(request: Pick<TransferRequest, "status" | "applied">): State {
  const { status, applied } = request;
  const state = lookUp(REQUESTS, status);
  if (!state) return unknownState(status);
  if (applied !== (status === "executed")) {
    return {
      label: "기록이 어긋남",
      text: "신청의 상태와 원장의 반영이 서로 맞지 않습니다. 운영자에게 알려 주세요.",
      tone: "unsure",
      value: `status=${status}, applied=${applied}`,
    };
  }
  return state;
}

const REQUESTS: Record<string, State> = {
  pending: { label: "승인 대기", text: "아직 실행되지 않았습니다.", tone: "waiting" },
  approved: {
    label: "승인됨, 실행을 기다림",
    text: "승인은 받아들여졌습니다. 다시 승인하지 않아도 됩니다.",
    tone: "busy",
  },
  executed: { label: "실행됨", text: "원장에 반영됐습니다.", tone: "good" },
  rejected: { label: "거절됨", text: "승인권자가 거절했습니다.", tone: "blocked" },
  failed: {
    label: "실행 실패",
    text: "승인됐지만 잔액이 모자라 실행되지 않았습니다.",
    tone: "error",
  },
};

const UNTOUCHED = "이 요청으로 신청이 바뀌지 않았습니다.";

/** 승인이나 거절이 되지 않았다. 결과를 모르는 것은 DECISION_UNKNOWN이다. */
export function decisionProblem(problem: Problem): State {
  if (problem.code === "already_decided")
    return { label: "이미 결정됨", text: "먼저 받아들여진 결정이 있습니다.", tone: "blocked" };
  switch (problem.status) {
    case 400:
      return { label: "고칠 것", text: `${REASON_RULE} ${UNTOUCHED}`, tone: "blocked" };
    case 403: {
      const reason =
        lookUp(DECISION_DENIALS, problem.reason) ?? "이 신청을 결정할 권한이 없습니다.";
      return { label: "결정이 거부됨", text: `${reason} ${UNTOUCHED}`, tone: "blocked" };
    }
    case 404:
      return NO_REQUEST;
    case 503:
      return {
        label: "오류",
        text: "되지 않았고 바뀐 것이 없습니다. 잠시 뒤 다시 할 수 있습니다.",
        tone: "error",
      };
    default:
      return unknownState(problem.code);
  }
}

const DECISION_DENIALS: Record<string, string> = {
  not_budget_owner: "보내는 부서의 책임자가 아닙니다.",
  self_approval: "자기가 낸 신청입니다.",
};

export const DECISION_UNKNOWN: State = {
  label: "결과를 모름",
  text: "반영됐을 수 있습니다. 다시 보내지 말고 지금의 상태를 읽어 주세요.",
  tone: "unsure",
};

export const REASON_RULE = "사유는 1자 이상 200자 이하의 한 줄입니다.";

/** 거절 사유를 보내기 전에 본다. 서버(승인 창구)도 같은 것을 본다. */
export function reasonFits(text: string): boolean {
  const length = [...text].length;
  return length >= 1 && length <= 200 && !/[\p{Cc}\p{Cf}\p{Cs}\p{Zl}\p{Zp}]/u.test(text);
}

// 처리 기록

const RECORD_NOT_FOUND: State = { label: "찾지 못함", tone: "unsure" };

/** 판정과 도구 호출의 단계를 찾았는지. 찾았으면 undefined이고 내용은 화면이 그린다. */
export function recordState(state: string): State | undefined {
  if (state === "found") return undefined;
  return state === "not_found" ? RECORD_NOT_FOUND : unknownState(state);
}

/** 결정의 단계. 신청 줄의 결정은 기록을 찾지 못했어도 보인다. */
export function decisionState(
  state: string,
  request: Pick<TransferRequest, "status" | "decided_by">,
): State {
  switch (state) {
    case "not_yet":
      return { label: "아직 결정되지 않음", tone: "waiting" };
    case "found":
    case "not_found": {
      if (request.decided_by === null) return RECORD_NOT_FOUND;
      const made = lookUp(DECISIONS, request.status);
      if (!made) return unknownState(request.status);
      if (state === "found") return made;
      return { ...made, text: "승인 창구의 기록에서는 찾지 못했습니다.", tone: "unsure" };
    }
    default:
      return unknownState(state);
  }
}

const DECISIONS: Record<string, State> = {
  approved: { label: "승인됨", tone: "good" },
  executed: { label: "승인됨", tone: "good" },
  failed: { label: "승인됨", tone: "good" },
  rejected: { label: "거절됨", tone: "blocked" },
};

/** 실행의 단계. 시각이 없으면 화면은 "찾지 못함"으로 적는다. */
export function executionState(
  state: string,
  request: Pick<TransferRequest, "status" | "applied">,
): State {
  switch (state) {
    case "executed":
    case "failed":
      return requestState(request);
    case "waiting":
      return { label: "승인됐고 실행을 기다림", tone: "busy" };
    case "not_yet":
      return { label: "아직 실행되지 않음", tone: "waiting" };
    case "never":
      return { label: "실행되지 않음", tone: "plain" };
    default:
      return unknownState(state);
  }
}
