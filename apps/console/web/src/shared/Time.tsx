import { time } from "./format";
import { Untrusted } from "./Untrusted";

/** 서비스가 준 시각. 시각이 아닌 글이 와도 믿지 않는 글로 그린다. */
export function Time({ at }: { at: string }) {
  return <Untrusted text={time(at)} />;
}
