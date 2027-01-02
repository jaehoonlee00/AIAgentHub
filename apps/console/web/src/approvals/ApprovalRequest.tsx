import { type FormEvent, useEffect, useId, useReducer, useRef, useState } from "react";
import type { TransferRequest } from "../shared/contract";
import { Link } from "../shared/Link";
import { useOpen } from "../shared/open";
import { StateView } from "../shared/StateView";
import { REASON_RULE, reasonFits } from "../shared/states";
import { Time } from "../shared/Time";
import { Untrusted } from "../shared/Untrusted";
import {
  canDecide,
  type Desk,
  mustReadAfter,
  nowStates,
  OPENED,
  step,
  undecided,
} from "./decision";
import { RequestFacts } from "./RequestFacts";

/** 승인할 신청 하나. 보고, 승인하거나 사유를 적어 거절한다. */
export function ApprovalRequest({ id }: { id: string }) {
  const { server } = useOpen();
  const [desk, tell] = useReducer(step, OPENED);
  const here = useRef(false);

  // 로그인이 끝났거나(ended) 떠난 화면의 답은 버린다.
  const read = async () => {
    const answer = await server.transferRequest(id);
    if (here.current && answer.kind !== "ended") tell({ type: "read", answer });
  };
  const decide = async (doing: "approve" | "reject", reason = "") => {
    if (!canDecide(desk)) return;
    if (doing === "reject" && !reasonFits(reason)) return tell({ type: "misfit" });
    tell({ type: "start", doing });
    const answer = await (doing === "approve" ? server.approve(id) : server.reject(id, reason));
    if (!here.current || answer.kind === "ended") return;
    tell({ type: "decided", answer });
    if (mustReadAfter(answer)) await read();
  };

  // biome-ignore lint/correctness/useExhaustiveDependencies: 열 때 한 번 읽는다. 번호나 로그인이 바뀌면 부품이 새로 생긴다
  useEffect(() => {
    here.current = true;
    read();
    return () => {
      here.current = false;
    };
  }, []);

  return (
    <ApprovalRequestView
      id={id}
      desk={desk}
      onRead={() => {
        tell({ type: "start", doing: "read" });
        read();
      }}
      onApprove={() => decide("approve")}
      onReject={(reason) => decide("reject", reason)}
    />
  );
}

export function ApprovalRequestView({
  id,
  desk,
  onRead,
  onApprove,
  onReject,
}: {
  id: string;
  desk: Desk;
  onRead: () => void;
  onApprove: () => void;
  onReject: (reason: string) => void;
}) {
  const { request, problem, notice } = desk;
  // 볼 수 없게 된 신청의 내용은 남기지 않는다.
  const shown = problem && problem.status < 500 ? null : request;
  return (
    <>
      <h1>승인할 신청 {id}</h1>
      <div aria-live="polite">
        {notice && <StateView state={notice} />}
        {nowStates(desk).map((state) => (
          <StateView key={state.label + state.text} state={state} />
        ))}
      </div>
      <p>
        <button type="button" disabled={desk.doing !== null} onClick={onRead}>
          지금의 상태 읽기
        </button>
      </p>
      {shown && (
        <>
          <RequestFacts request={shown} />
          <Decided request={shown} />
          {undecided(shown) && (
            <Decide locked={!canDecide(desk)} onApprove={onApprove} onReject={onReject} />
          )}
          <p>
            <Link to={`/transfers/${id}`}>처리 기록 보기</Link>
          </p>
        </>
      )}
      <p>
        <Link to="/approvals">승인함으로</Link>
      </p>
    </>
  );
}

/** 받아들여진 결정. 없으면 아무것도 그리지 않는다. */
function Decided({ request }: { request: TransferRequest }) {
  const { decided_by, decided_at, rejection_reason } = request;
  if (decided_by === null) return null;
  return (
    <dl>
      <dt>결정한 사람</dt>
      <dd>
        <Untrusted text={decided_by} />
      </dd>
      {decided_at !== null && (
        <>
          <dt>결정한 시각</dt>
          <dd>
            <Time at={decided_at} />
          </dd>
        </>
      )}
      {rejection_reason !== null && (
        <>
          <dt>거절 사유</dt>
          <dd>
            <Untrusted text={rejection_reason} />
          </dd>
        </>
      )}
    </dl>
  );
}

/** 잠그는 것은 편의다. 누가 결정해도 되는지와 한 번만 실행되는 것은 서비스가 지킨다. */
function Decide({
  locked,
  onApprove,
  onReject,
}: {
  locked: boolean;
  onApprove: () => void;
  onReject: (reason: string) => void;
}) {
  const [reason, setReason] = useState("");
  const input = useId();
  const reject = (event: FormEvent) => {
    event.preventDefault();
    onReject(reason);
  };
  return (
    <div className="decide">
      <button type="button" disabled={locked} onClick={onApprove}>
        승인
      </button>{" "}
      <span className="why">승인하면 바로 실행됩니다.</span>
      <form onSubmit={reject}>
        <label htmlFor={input}>거절 사유</label>
        <input
          id={input}
          type="text"
          autoComplete="off"
          value={reason}
          readOnly={locked}
          onChange={(event) => setReason(event.target.value)}
        />
        <button type="submit" disabled={locked}>
          거절
        </button>{" "}
        <span className="why">
          {REASON_RULE} 지금 {[...reason].length}자입니다.
        </span>
      </form>
    </div>
  );
}
