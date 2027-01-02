import { ApprovalList } from "./ApprovalList";
import { ApprovalRequest } from "./ApprovalRequest";

/** 승인함. 번호가 있으면 그 신청 하나다. 값은 승인 창구의 답에서만 온다. */
export function Approvals({ requestId }: { requestId?: string }) {
  return requestId ? <ApprovalRequest key={requestId} id={requestId} /> : <ApprovalList />;
}
