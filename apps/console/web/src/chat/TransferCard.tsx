import { won } from "../shared/format";
import { Link } from "../shared/Link";
import { StateView } from "../shared/StateView";
import {
  type State,
  TRANSFER_SUBMITTED,
  TRANSFER_UNREADABLE,
  unknownState,
} from "../shared/states";
import { Untrusted } from "../shared/Untrusted";
import type { Transfer } from "./timeline";

/** 접수된 신청의 상태. 결과 JSON의 status만 본다. null은 접수됐다는데 내용을 읽지 못한 것이다. */
export function transferState(transfer: Transfer | null): State {
  if (!transfer) return TRANSFER_UNREADABLE;
  return transfer.status === "pending" ? TRANSFER_SUBMITTED : unknownState(transfer.status);
}

/** 접수된 신청의 카드. 접수한 때의 값이고 그 뒤로 바뀌지 않는다. */
export function TransferCard({ transfer }: { transfer: Transfer }) {
  const scope = `${transfer.expense_item}, ${transfer.quarter}`;
  return (
    <section className="card" aria-label="접수된 전용 신청">
      <StateView state={transferState(transfer)} />
      <dl>
        <dt>신청 번호</dt>
        <dd>{transfer.request_id}</dd>
        <dt>보내는 칸</dt>
        <dd>
          <Untrusted text={transfer.from_department} /> (<Untrusted text={scope} />)
        </dd>
        <dt>받는 칸</dt>
        <dd>
          <Untrusted text={transfer.to_department} /> (<Untrusted text={scope} />)
        </dd>
        <dt>금액</dt>
        <dd>{won(transfer.amount)}</dd>
      </dl>
      <Link to={`/transfers/${transfer.request_id}`}>지금의 상태와 처리 기록 보기</Link>
    </section>
  );
}
