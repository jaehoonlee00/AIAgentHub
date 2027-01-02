/** 신청 하나의 처리 기록. T-139가 만든다. */
export function Trail({ requestId }: { requestId: string }) {
  return (
    <section>
      <h1>처리 기록 {requestId}</h1>
      <p>아직 만들지 않았습니다.</p>
    </section>
  );
}
