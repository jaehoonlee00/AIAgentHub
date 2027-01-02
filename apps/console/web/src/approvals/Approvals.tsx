/** 승인함. 번호가 있으면 그 신청 하나다. T-138이 만든다. */
export function Approvals({ requestId }: { requestId?: string }) {
  return (
    <section>
      <h1>승인함</h1>
      <p>{requestId ? "승인할 신청의 화면을" : "승인할 신청의 목록을"} 아직 만들지 않았습니다.</p>
    </section>
  );
}
