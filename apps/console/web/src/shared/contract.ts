// 서버의 답의 꼴. 원본은 contracts/api/openapi.yaml, contracts/approvals/openapi.yaml, contracts/harness/event.schema.json이다.
// 상태와 코드는 string으로 둔다. 모르는 값이 와도 화면이 아는 상태로 미루지 않게 하려는 것이다(states.ts).

export type Me = { user: string; page_key: string };

export type SessionSummary = {
  session_id: string;
  title: string;
  created_by: string;
  status: string;
  created_at: string;
  last_run_at: string;
};

/** others는 운영자에게만 있다. 없는 것과 빈 것은 다르다. */
export type SessionList = { own: SessionSummary[]; others?: SessionSummary[] };

export type Run = {
  run_id: string;
  resumes_run_id: string | null;
  message: string;
  subject: string;
  requested_by: string;
  status: string;
  error_code: string | null;
  started_at: string;
  finished_at: string | null;
};

export type Session = {
  session_id: string;
  agent_id: string;
  created_by: string;
  status: string;
  created_at: string;
  runs: Run[];
};

export type RunAccepted = { session_id: string; run_id: string; status: string };

export type SessionEvent = {
  seq: number;
  run_id: string;
  type: string;
  at: string;
  data: Record<string, unknown>;
};

export type TransferRequest = {
  request_id: string;
  status: string;
  requested_by: string;
  agent: string;
  session_id: string;
  run_id: string;
  call_id: string;
  from_department: string;
  to_department: string;
  expense_item: string;
  quarter: string;
  amount: number;
  available_at_intake: number;
  contract_package: string;
  contract_version: string;
  requested_at: string;
  decided_by: string | null;
  decided_at: string | null;
  decision_id: string | null;
  rejection_reason: string | null;
  failure_reason: string | null;
  finished_at?: string | null;
  applied: boolean;
};

export type NotFound = { state: "not_found" };

export type Judgement = {
  state: "found";
  at: string;
  outcome: string;
  policy: { outcome: string; reason: string | null; data_version: string | null };
  clauses: { ref: string; result: string; observed: number | null }[];
  contract_package: string;
  contract_version: string;
};

export type ToolCallRecord = { state: "found"; at: string; allowed: boolean; outcome: string };

export type Attempt = {
  at: string;
  user: string;
  action: string;
  policy_outcome: string;
  policy_reason: string | null;
  accepted: boolean;
  result: string | null;
};

export type Trail = {
  request: TransferRequest;
  judgement: Judgement | NotFound;
  tool_call: ToolCallRecord | NotFound;
  decision: { state: string; attempts: Attempt[] };
  execution: { state: string; at: string | null };
};
