import { useSyncExternalStore } from "react";

/** 화면의 주소 다섯(contracts/console/README.md의 "화면의 주소") */
export type Route =
  | { screen: "home" }
  | { screen: "session"; id: string }
  | { screen: "approvals" }
  | { screen: "approval"; id: string }
  | { screen: "transfer"; id: string }
  | { screen: "none" };

const SESSION_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const REQUEST_ID = /^TRQ-[0-9A-HJKMNP-TV-Z]{8}$/;

/** 주소에 넣어도 되는 번호인지. 서비스나 도구가 준 번호도 주소를 만들기 전에 본다. */
export const isSessionId = (id: string) => SESSION_ID.test(id);
export const isRequestId = (id: string) => REQUEST_ID.test(id);

export function readRoute(path: string): Route {
  const [, screen, id, ...more] = path.split("/");
  if (path === "/") return { screen: "home" };
  if (path === "/approvals") return { screen: "approvals" };
  if (id !== undefined && more.length === 0) {
    if (screen === "sessions" && isSessionId(id)) return { screen: "session", id };
    if (screen === "approvals" && isRequestId(id)) return { screen: "approval", id };
    if (screen === "transfers" && isRequestId(id)) return { screen: "transfer", id };
  }
  return { screen: "none" };
}

const listeners = new Set<() => void>();

function subscribe(listener: () => void) {
  listeners.add(listener);
  window.addEventListener("popstate", listener);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("popstate", listener);
  };
}

export function navigate(path: string) {
  window.history.pushState(null, "", path);
  for (const listener of listeners) listener();
  window.scrollTo(0, 0);
}

export function usePath(): string {
  return useSyncExternalStore(subscribe, () => window.location.pathname);
}
