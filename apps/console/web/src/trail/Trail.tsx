import { type ReactNode, useCallback } from "react";
import type { Attempt, Trail as TrailBody } from "../shared/contract";
import { won } from "../shared/format";
import { Link } from "../shared/Link";
import { type Reading, useOpen, useReading } from "../shared/open";
import { isSessionId } from "../shared/route";
import { StateLabel, StateView } from "../shared/StateView";
import { decisionState, readProblem, recordState, requestState } from "../shared/states";
import { Time } from "../shared/Time";
import { Untrusted } from "../shared/Untrusted";
import {
  actionName,
  attemptState,
  BOUNDARY,
  CALLS,
  CLAUSES,
  executionOf,
  JUDGEMENTS,
  nameOf,
  POLICIES,
} from "./values";

// 승인 창구가 주는 시도의 상한(contracts/approvals/openapi.yaml). 넘으면 오래된 것이 빠져서 온다.
const MOST_ATTEMPTS = 200;

/** 신청 하나의 처리 기록 */
export function Trail({ requestId }: { requestId: string }) {
  const { user, server } = useOpen();
  const reading = useReading(useCallback(() => server.trail(requestId), [server, requestId]));
  return (
    <>
      <h1>처리 기록 {requestId}</h1>
      <TrailView reading={reading} user={user} />
    </>
  );
}

/** 다시 읽다 실패하면 앞에 읽은 단계도 보이지 않는다. 지금도 볼 수 있는 사람인지 모르기 때문이다. */
export function TrailView({ reading, user }: { reading: Reading<TrailBody>; user: string }) {
  const { body, problem, loading, reload } = reading;
  return (
    <>
      {problem ? (
        <StateView state={readProblem(problem, "trail")} />
      ) : (
        body && <Stages trail={body} user={user} />
      )}
      {loading && <p role="status">처리 기록을 읽는 중입니다.</p>}
      <p>
        <button type="button" disabled={loading} onClick={() => reload()}>
          다시 읽기
        </button>
      </p>
    </>
  );
}

function Stages({ trail, user }: { trail: TrailBody; user: string }) {
  const { request, execution } = trail;
  const { session_id } = request;
  const scope = `${request.expense_item}, ${request.quarter}`;
  const ended = execution.state === "executed" || execution.state === "failed";
  return (
    <>
      <StateView state={requestState(request)} />
      <dl>
        <dt>대화 번호</dt>
        <dd>
          {/* 남의 대화는 열리지 않으므로 신청한 사람에게만 잇는다. */}
          {request.requested_by === user && isSessionId(session_id) ? (
            <Link to={`/sessions/${session_id}`}>{session_id}</Link>
          ) : (
            <Untrusted text={session_id} />
          )}
          <div className="why">트레이스는 Langfuse에서 이 번호로 찾습니다.</div>
        </dd>
      </dl>
      <Judgement judgement={trail.judgement} />
      <Stage title="2. 접수">
        <dl>
          <At at={request.requested_at} />
          <Row name="신청한 사람">
            <Untrusted text={request.requested_by} />
          </Row>
          <Row name="에이전트">
            <Untrusted text={request.agent} />
          </Row>
          <Row name="보내는 칸">
            <Untrusted text={request.from_department} /> (<Untrusted text={scope} />)
          </Row>
          <Row name="받는 칸">
            <Untrusted text={request.to_department} /> (<Untrusted text={scope} />)
          </Row>
          <Row name="금액">{won(request.amount)}</Row>
          <Row name="접수할 때 보내는 칸의 잔액">{won(request.available_at_intake)}</Row>
        </dl>
      </Stage>
      <ToolCall call={trail.tool_call} />
      <Decision trail={trail} />
      <Stage title="5. 실행">
        <StateView state={executionOf(execution.state, request)} />
        {(ended || execution.at) && (
          <dl>
            <At at={execution.at} />
          </dl>
        )}
      </Stage>
    </>
  );
}

function Judgement({ judgement }: { judgement: TrailBody["judgement"] }) {
  const missing = recordState(judgement.state);
  return (
    <Stage title="1. 판정">
      {missing && <StateView state={missing} />}
      {"at" in judgement && !missing && (
        <>
          <StateView state={nameOf(JUDGEMENTS, judgement.outcome)} />
          <dl>
            <At at={judgement.at} />
            <Row name="정책">
              <StateLabel state={nameOf(POLICIES, judgement.policy.outcome)} />
              {judgement.policy.reason !== null && (
                <>
                  {" "}
                  까닭: <Untrusted text={judgement.policy.reason} />
                </>
              )}
            </Row>
            {judgement.policy.data_version !== null && (
              <Row name="정책 자료의 판">
                <Untrusted text={judgement.policy.data_version} />
              </Row>
            )}
            <Row name="검사에 쓴 정의">
              <Untrusted text={judgement.contract_package} />, 판{" "}
              <Untrusted text={judgement.contract_version} />
            </Row>
          </dl>
          <h3>행동 계약의 조항</h3>
          {judgement.clauses.length === 0 && <p>판정한 조항이 없습니다.</p>}
          <ul>
            {judgement.clauses.map((clause, at) => (
              // biome-ignore lint/suspicious/noArrayIndexKey: 읽은 기록은 차례가 바뀌지 않고 이름이 겹칠 수 있다
              <li key={at}>
                <StateLabel state={nameOf(CLAUSES, clause.result)} />{" "}
                <Untrusted text={clause.ref} />
                {clause.observed !== null && <> (그때 원장의 값 {won(clause.observed)})</>}
              </li>
            ))}
          </ul>
        </>
      )}
    </Stage>
  );
}

function ToolCall({ call }: { call: TrailBody["tool_call"] }) {
  const missing = recordState(call.state);
  return (
    <Stage title="3. 도구 호출의 결과">
      {missing && <StateView state={missing} />}
      {"at" in call && !missing && (
        <dl>
          <At at={call.at} />
          <Row name="도구 경계">
            <StateLabel state={nameOf(BOUNDARY, call.allowed)} />
          </Row>
          <Row name="호출의 결과">
            <StateLabel state={nameOf(CALLS, call.outcome)} />
          </Row>
        </dl>
      )}
    </Stage>
  );
}

function Decision({ trail: { request, decision } }: { trail: TrailBody }) {
  const { state, attempts } = decision;
  return (
    <Stage title="4. 결정">
      <StateView state={decisionState(state, request)} />
      {/* 결정한 사람과 시각은 신청 줄의 것이다. 기록에서 찾지 못했어도 보인다. */}
      {request.decided_by !== null && (
        <dl>
          <At at={request.decided_at} />
          <Row name="결정한 사람">
            <Untrusted text={request.decided_by} />
          </Row>
          {request.rejection_reason !== null && (
            <Row name="거절 사유">
              <Untrusted text={request.rejection_reason} />
            </Row>
          )}
        </dl>
      )}
      <h3>결정하려던 시도</h3>
      {attempts.length === 0 && (
        <p>
          {state === "not_yet"
            ? "아직 없습니다."
            : "찾지 못함. 거부된 시도가 있었는지도 알 수 없습니다."}
        </p>
      )}
      {attempts.length >= MOST_ATTEMPTS && (
        <p>시도가 많아 일부만 보입니다. 오래된 시도는 빠졌을 수 있습니다.</p>
      )}
      <ol>
        {attempts.map((attempt, at) => (
          // biome-ignore lint/suspicious/noArrayIndexKey: 읽은 기록은 차례가 바뀌지 않고 시도에는 번호가 없다
          <li key={at}>
            <AttemptLine attempt={attempt} />
          </li>
        ))}
      </ol>
      {state === "not_yet" && attempts.some((each) => each.policy_outcome === "allow") && (
        <p>읽는 사이에 결정됐을 수 있습니다. 다시 읽어 지금의 상태를 확인해 주세요.</p>
      )}
    </Stage>
  );
}

function AttemptLine({ attempt }: { attempt: Attempt }) {
  return (
    <>
      <Time at={attempt.at} /> <Untrusted text={attempt.user} />{" "}
      <StateLabel state={actionName(attempt.action)} />
      <StateView state={attemptState(attempt)} />
    </>
  );
}

function Stage({ title, children }: { title: string; children: ReactNode }) {
  return (
    <article>
      <h2>{title}</h2>
      {children}
    </article>
  );
}

function Row({ name, children }: { name: string; children: ReactNode }) {
  return (
    <>
      <dt>{name}</dt>
      <dd>{children}</dd>
    </>
  );
}

/** 그 단계의 시각. 없으면 다른 단계의 것을 빌리지 않고 찾지 못했다고 적는다. */
function At({ at }: { at: string | null }) {
  return <Row name="시각">{at ? <Time at={at} /> : "찾지 못함"}</Row>;
}
