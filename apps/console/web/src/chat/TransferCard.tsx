import { won } from "../shared/format";
import { Link } from "../shared/Link";
import { StateView } from "../shared/StateView";
import { type State, unknownState } from "../shared/states";
import { Untrusted } from "../shared/Untrusted";
import type { Transfer } from "./timeline";

/** 접수된 신청의 카드. 접수한 때의 값이고 그 뒤로 바뀌지 않는다. */
export function TransferCard({ transfer, state }: { transfer: Transfer | null; state: State }) {
  if (!transfer) {
    return (
      <StateView
        state={{
          ...unknownState("결과의 형식이 다름"),
          text: "접수됐다는 답이 왔지만 신청의 내용을 읽지 못했습니다. 다시 신청하지 말고 “내 신청이 접수됐는지” 먼저 물어 확인해 주세요.",
        }}
      />
    );
  }
  const shown = transfer.status === "pending" ? state : unknownState(transfer.status);
  const scope = `${transfer.expense_item}, ${transfer.quarter}`;
  return (
    <section className="card" aria-label="접수된 전용 신청">
      <StateView state={shown} />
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
