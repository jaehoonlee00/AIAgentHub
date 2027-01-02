import { useCallback, useEffect, useRef, useState } from "react";
import type { Session, SessionEvent } from "../shared/contract";
import { follow, merge, type Trouble } from "../shared/events";
import { useOpen } from "../shared/open";

/**
 * 대화 하나를 읽고 도는 실행을 따라간다. 부품은 대화마다 새로 선다(App의 key).
 * refresh는 처음부터 다시 조회해 따라간다. 세션을 한 번 읽었으면 그것을, 읽지 못했으면 null을 준다.
 */
export function useConversation(id: string) {
  const { server } = useOpen();
  const [session, setSession] = useState<Session | null>(null);
  const [events, setEvents] = useState<SessionEvent[]>([]);
  const [trouble, setTrouble] = useState<Trouble | null>(null);
  // 그린 것이 아니라 받은 것을 기준으로 이어 읽는다.
  const received = useRef<SessionEvent[]>([]);
  const following = useRef<AbortController | null>(null);
  const here = useRef(false);

  const refresh = useCallback(() => {
    following.current?.abort();
    // 답을 기다리다 떠난 화면이 이벤트를 새로 읽지 않게 한다.
    if (!here.current) return Promise.resolve(null);
    const controller = new AbortController();
    following.current = controller;
    return new Promise<Session | null>((resolve) => {
      follow({
        server,
        id,
        signal: controller.signal,
        events: () => received.current,
        onEvents: (arrived) => {
          received.current = merge(received.current, arrived);
          setEvents(received.current);
        },
        onSession: (read) => {
          setSession(read);
          resolve(read);
        },
        onTrouble: (now) => {
          setTrouble(now);
          if (now?.kind === "problem") resolve(null);
        },
      }).finally(() => resolve(null));
    });
  }, [server, id]);

  useEffect(() => {
    here.current = true;
    refresh();
    return () => {
      here.current = false;
      following.current?.abort();
    };
  }, [refresh]);

  return { session, events, trouble, refresh };
}
