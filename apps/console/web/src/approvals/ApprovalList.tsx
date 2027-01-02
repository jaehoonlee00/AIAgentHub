import type { TransferRequest } from "../shared/contract";
import { Link } from "../shared/Link";
import { type Reading, useOpen, useReading } from "../shared/open";
import { isRequestId } from "../shared/route";
import { StateLabel, StateView } from "../shared/StateView";
import { readProblem, requestState } from "../shared/states";
import { Untrusted } from "../shared/Untrusted";
import { RequestFacts } from "./RequestFacts";

/** 승인 창구가 한 번에 주는 신청의 수(contracts/approvals/openapi.yaml) */
const LIST_LIMIT = 200;

/** 내가 결정할 수 있는, 승인을 기다리는 신청 */
export function ApprovalList() {
  const { server } = useOpen();
  return <ApprovalListView reading={useReading(server.transferRequests)} />;
}

export function ApprovalListView({
  reading: { body, problem, loading, reload },
}: {
  reading: Reading<{ requests: TransferRequest[] }>;
}) {
  return (
    <>
      <h1>승인함</h1>
      <p>
        <button type="button" disabled={loading} onClick={reload}>
          목록 다시 읽기
        </button>
      </p>
      {loading && !body && !problem && <p role="status">신청을 읽는 중입니다.</p>}
      {problem && <StateView state={readProblem(problem, "requests")} />}
      {body && !problem && <Requests requests={body.requests} />}
    </>
  );
}

function Requests({ requests }: { requests: TransferRequest[] }) {
  if (requests.length === 0) return <p>승인을 기다리는 신청이 없습니다.</p>;
  return (
    <>
      {requests.length >= LIST_LIMIT && (
        <p>먼저 접수된 {LIST_LIMIT}건까지만 보입니다. 더 있을 수 있습니다.</p>
      )}
      {requests.map((request) => (
        <article key={request.request_id}>
          <h2>
            {isRequestId(request.request_id) ? (
              <Link to={`/approvals/${request.request_id}`}>{request.request_id}</Link>
            ) : (
              <Untrusted text={request.request_id} />
            )}{" "}
            <StateLabel state={requestState(request)} />
          </h2>
          <RequestFacts request={request} />
        </article>
      ))}
    </>
  );
}
