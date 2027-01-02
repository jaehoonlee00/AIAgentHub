import type { MouseEvent, ReactNode } from "react";
import { navigate } from "./route";

/** 콘솔 안의 화면으로 간다. to에는 코드가 만든 주소만 넣는다(번호는 isSessionId, isRequestId로 본 것). */
export function Link({ to, children }: { to: `/${string}`; children: ReactNode }) {
  const go = (event: MouseEvent) => {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey)
      return;
    event.preventDefault();
    navigate(to);
  };
  return (
    <a href={to} onClick={go}>
      {children}
    </a>
  );
}
