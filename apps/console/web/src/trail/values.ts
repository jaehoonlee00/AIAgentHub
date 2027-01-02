import type { Attempt, TransferRequest } from "../shared/contract";
import { executionState, requestState, type State, unknownState } from "../shared/states";

/**
 * 처리 기록에만 나오는 값의 이름. 값의 목록은 contracts/approvals/openapi.yaml의 Trail이다.
 * 단계의 상태는 shared/states.ts에 있다. 여기에도 없는 값은 "알 수 없는 상태"로 보인다.
 */
type Names = Record<string, State>;

const good = (label: string): State => ({ label, tone: "good" });
const blocked = (label: string): State => ({ label, tone: "blocked" });
const unsure = (label: string): State => ({ label, tone: "unsure" });

/** 1단계. 검사 서비스의 판정 전체 */
export const JUDGEMENTS: Names = {
  pass: good("통과"),
  violation: blocked("업무 규칙에 맞지 않음"),
  unchecked: unsure("확인하지 못함"),
  denied: blocked("정책이 거부함"),
};

export const POLICIES: Names = {
  allow: good("허용"),
  deny: blocked("거부"),
  unchecked: unsure("확인하지 못함"),
};

export const CLAUSES: Names = {
  pass: good("통과"),
  violated: blocked("어긋남"),
  unchecked: unsure("확인하지 못함"),
};

/** 3단계. 도구 경계를 지났는지 */
export const BOUNDARY: Names = { true: good("허용"), false: blocked("막힘") };

export const CALLS: Names = {
  success: good("성공"),
  failure: { label: "실패", tone: "error" },
  not_executed: blocked("실행되지 않음"),
  unknown: unsure("알 수 없음(답을 받기 전에 끊김)"),
};

const ACTIONS: Names = {
  approve: { label: "승인", tone: "plain" },
  reject: { label: "거절", tone: "plain" },
};

export function nameOf(names: Names, value: unknown): State {
  const key = String(value);
  return (Object.hasOwn(names, key) && names[key]) || unknownState(value);
}

export const actionName = (action: string) => nameOf(ACTIONS, action);

const DENIALS: Record<string, string> = {
  not_budget_owner: "보내는 부서의 책임자가 아니었습니다.",
  self_approval: "자기가 낸 신청이었습니다.",
  not_permitted: "이 신청을 결정할 권한이 없었습니다.",
};

/** 시도 하나. 거부됐다고 적는 것은 정책이 거부한 것뿐이다. 허용됐는데 받아들인 결정이 아닌 것은 있는 그대로 적는다. */
export function attemptState(attempt: Attempt): State {
  const { policy_outcome, policy_reason, accepted, result } = attempt;
  if (accepted && policy_outcome === "allow") return good("받아들인 결정");
  if (accepted)
    return {
      ...unsure("기록이 어긋남"),
      text: "받아들인 결정인데 정책이 허용한 기록이 아닙니다. 운영자에게 알려 주세요.",
      value: `policy_outcome=${policy_outcome}`,
    };
  const reason = policy_reason ?? "까닭이 적혀 있지 않음";
  switch (policy_outcome) {
    case "deny": {
      const text = Object.hasOwn(DENIALS, reason) ? DENIALS[reason] : undefined;
      return text
        ? { ...blocked("거부된 시도"), text }
        : { ...blocked("거부된 시도, 알 수 없는 까닭"), value: reason };
    }
    case "unchecked":
      return {
        ...unsure("권한을 확인하지 못해 막힌 시도"),
        text: "권한의 문제라는 뜻이 아닙니다.",
        value: reason,
      };
    case "allow":
      return allowed(result);
    default:
      return unknownState(policy_outcome);
  }
}

/** 정책은 허용했지만 신청 줄에 적힌 결정은 아닌 시도 */
function allowed(result: string | null): State {
  const state = unsure("정책이 허용한 시도");
  switch (result) {
    case null:
      return { ...state, text: "어떻게 끝났는지의 기록은 찾지 못했습니다." };
    case "unknown":
      return { ...state, text: "반영됐는지 답을 받지 못했습니다." };
    case "conflict":
      return { ...state, text: "이미 다른 결정이 있어 받아들여지지 않았습니다." };
    case "pending":
    case "approved":
    case "executed":
    case "failed":
    case "rejected": {
      const then = requestState({ status: result, applied: result === "executed" });
      return {
        ...state,
        text: `이 기록을 읽은 때의 신청에 적힌 결정은 아닙니다. 시도가 끝난 때의 신청: ${then.label}.`,
      };
    }
    default:
      return { ...unknownState(result), label: "정책이 허용한 시도, 알 수 없는 결과" };
  }
}

/** 5단계. 신청의 상태와 원장의 반영이 어긋나면 실행됐다고도 안 됐다고도 적지 않는다. */
export function executionOf(state: string, request: TransferRequest): State {
  if (request.applied !== (request.status === "executed")) return requestState(request);
  return executionState(state, request);
}
