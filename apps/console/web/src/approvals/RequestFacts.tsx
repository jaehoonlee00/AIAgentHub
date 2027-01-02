import type { TransferRequest } from "../shared/contract";
import { won } from "../shared/format";
import { Time } from "../shared/Time";
import { Untrusted } from "../shared/Untrusted";
import "./approvals.css";

/** 결정하기 전에 볼 것. 접수할 때 정해져 그 뒤로 바뀌지 않는 값이다. */
export function RequestFacts({ request }: { request: TransferRequest }) {
  return (
    <>
      <div className="cells">
        <Cell title="보내는 칸" department={request.from_department} request={request} />
        <Cell title="받는 칸" department={request.to_department} request={request} />
      </div>
      <dl>
        <dt>금액</dt>
        <dd>{won(request.amount)}</dd>
        <dt>접수할 때 보내는 칸의 잔액</dt>
        <dd>
          {won(request.available_at_intake)} <span className="why">지금의 잔액이 아닙니다.</span>
        </dd>
        <dt>신청한 사람</dt>
        <dd>
          <Untrusted text={request.requested_by} />
        </dd>
        <dt>신청한 시각</dt>
        <dd>
          <Time at={request.requested_at} />
        </dd>
      </dl>
    </>
  );
}

function Cell({
  title,
  department,
  request,
}: {
  title: string;
  department: string;
  request: TransferRequest;
}) {
  return (
    <section>
      <h3>{title}</h3>
      <strong>
        <Untrusted text={department} />
      </strong>
      <div>
        <Untrusted text={request.expense_item} />, <Untrusted text={request.quarter} />
      </div>
    </section>
  );
}
