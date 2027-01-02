import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import type { Answer, Problem, Server } from "./server";

/** 로그인한 사람과, 그 사람의 이름으로 부르는 서버. 로그인 안의 화면에만 있다. */
export type Open = { user: string; server: Server };

export const OpenContext = createContext<Open | null>(null);

export function useOpen(): Open {
  const open = useContext(OpenContext);
  if (!open) throw new Error("로그인 안의 화면에서만 쓴다");
  return open;
}

export type Reading<T> = {
  /** 마지막으로 읽은 것. 다시 읽다 실패해도 둔다 */
  body: T | null;
  problem: Problem | null;
  loading: boolean;
  /** 다시 읽는다. 읽었으면 true */
  reload: () => Promise<boolean>;
};

/**
 * 조회 하나를 읽어 둔다. read는 server의 것을 그대로 주거나 useCallback으로 감싼다.
 * 번호가 바뀌면 앞의 것이 남지 않게 부품에 key를 준다.
 */
export function useReading<T>(read: () => Promise<Answer<T>>): Reading<T> {
  const [state, setState] = useState<Omit<Reading<T>, "reload">>({
    body: null,
    problem: null,
    loading: true,
  });
  const turn = useRef(0);
  const reload = useCallback(async () => {
    const mine = ++turn.current;
    setState((before) => ({ ...before, loading: true }));
    const answer = await read();
    // 늦게 온 앞의 답이 나중 것을 덮지 않게 한다.
    if (mine !== turn.current) return false;
    if (answer.kind === "ok") setState({ body: answer.body, problem: null, loading: false });
    if (answer.kind === "problem")
      setState((before) => ({ ...before, problem: answer, loading: false }));
    return answer.kind === "ok";
  }, [read]);
  useEffect(() => {
    reload();
    return () => {
      turn.current += 1;
    };
  }, [reload]);
  return { ...state, reload };
}
