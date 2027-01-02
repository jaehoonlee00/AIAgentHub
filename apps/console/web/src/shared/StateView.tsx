import type { ReactNode } from "react";
import type { State } from "./states";
import { Untrusted } from "./Untrusted";

/** 상태의 이름만. 색은 거들 뿐이고 구분은 글이 한다. */
export function StateLabel({ state }: { state: State }) {
  return (
    <span className={`state ${state.tone}`}>
      {state.label}
      {state.value !== undefined && (
        <>
          : <Untrusted text={state.value} />
        </>
      )}
    </span>
  );
}

/** 상태와 알려 줄 글. children에는 할 수 있는 일(단추, 링크)을 둔다. */
export function StateView({ state, children }: { state: State; children?: ReactNode }) {
  return (
    <div className={`notice ${state.tone}`}>
      <StateLabel state={state} />
      {state.text && <p>{state.text}</p>}
      {children}
    </div>
  );
}
