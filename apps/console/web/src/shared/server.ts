import type {
  Me,
  RunAccepted,
  Session,
  SessionEvent,
  SessionList,
  Trail,
  TransferRequest,
} from "./contract";
import { EventReader } from "./events";

/** 서버가 거절했거나 되지 않았다. 바꾸는 요청이면 **바뀐 것이 없다**는 것까지 안다. */
export type Problem = { kind: "problem"; status: number; code: string; reason?: string };

export type Answer<T> =
  | { kind: "ok"; body: T }
  | Problem
  /** 바꾸는 요청의 결과를 모른다. 반영됐을 수 있다. 다시 보내지 말고 지금의 상태를 읽는다. */
  | { kind: "unknown" }
  /** 로그인이 끝났거나 바뀌었다. 화면은 이미 지워지고 있으므로 부른 쪽은 아무것도 그리지 않는다. */
  | { kind: "ended" };

export type Ended = "login" | "outdated";

/** 로그인이 끝날 때 보내던 것의 운명. refused: 받아들여지지 않았다. unknown: 답을 받지 못해 모른다. */
export type Fate = "refused" | "unknown" | undefined;

// 바꾸는 요청의 503 가운데 바뀐 것이 없다고 계약이 말하는 것. 나머지 5xx는 결과를 모르는 것으로 본다.
const UNCHANGED = new Set([
  "credentials_unavailable",
  "identity_unavailable",
  "ledger_unavailable",
  "policy_unavailable",
  "record_failed",
  "service_unreachable",
]);

const UNREACHABLE: Problem = { kind: "problem", status: 503, code: "service_unreachable" };

/** 답의 뼈대가 계약과 같은지. 다르면 아는 답으로 보지 않는다. */
type Check = (body: Record<string, unknown>) => boolean;

const hasSession: Check = (body) => typeof body.session_id === "string";
const isRequest: Check = (body) =>
  typeof body.request_id === "string" && typeof body.status === "string";

type Fetch = (path: string, init: RequestInit) => Promise<Response>;

/** 로그인한 사람을 묻는다. 확인값 없이 부르는 단 하나의 조회다. */
export async function askMe(send: Fetch): Promise<Me | "login" | "unavailable"> {
  try {
    const response = await send("/me", { cache: "no-store", redirect: "error" });
    if (response.status === 401) return "login";
    const body = await response.json();
    const good =
      response.ok && typeof body?.user === "string" && typeof body?.page_key === "string";
    return good ? { user: body.user, page_key: body.page_key } : "unavailable";
  } catch {
    return "unavailable";
  }
}

/**
 * 콘솔의 서버를 부른다. 로그인 하나에 하나이고 확인값은 여기(메모리)에만 있다.
 * 로그인이 끝났다는 답을 받으면 onEnded를 한 번 부르고, 그 뒤의 답은 모두 ended다.
 */
export class Server {
  #life = new AbortController();
  #send: Fetch;
  #pageKey: string;
  #onEnded: (why: Ended, fate: Fate) => void;
  #posting = 0;

  constructor(send: Fetch, pageKey: string, onEnded: (why: Ended, fate: Fate) => void) {
    this.#send = send;
    this.#pageKey = pageKey;
    this.#onEnded = onEnded;
  }

  /** 가고 있는 요청을 끊고, 늦게 온 답을 버린다. */
  close() {
    this.#life.abort();
  }

  /** 답을 기다리는 바꾸는 요청이 있는지 */
  get fate(): Fate {
    return this.#posting > 0 ? "unknown" : undefined;
  }

  sessions = () =>
    this.#get<SessionList>(
      "/api/v1/sessions",
      (body) =>
        Array.isArray(body.own) && (body.others === undefined || Array.isArray(body.others)),
    );
  session = (id: string) =>
    this.#get<Session>(`/api/v1/sessions/${id}`, (body) => Array.isArray(body.runs));
  createSession = (message: string) =>
    this.#post<RunAccepted>("/api/v1/sessions", hasSession, { message });
  sendMessage = (id: string, message: string) =>
    this.#post<RunAccepted>(`/api/v1/sessions/${id}/messages`, hasSession, { message });
  resumeSession = (id: string) =>
    this.#post<RunAccepted>(`/api/v1/sessions/${id}/resume`, hasSession);

  /** status를 빼면 기다리는 신청만 온다. */
  transferRequests = (status?: string) =>
    this.#get<{ requests: TransferRequest[] }>(
      `/desk/v1/transfer-requests${status ? `?${new URLSearchParams({ status })}` : ""}`,
      (body) => Array.isArray(body.requests),
    );
  transferRequest = (id: string) =>
    this.#get<TransferRequest>(`/desk/v1/transfer-requests/${id}`, isRequest);
  trail = (id: string) =>
    this.#get<Trail>(`/desk/v1/transfer-requests/${id}/trail`, (body) =>
      ["request", "judgement", "tool_call", "decision", "execution"].every(
        (stage) => typeof body[stage] === "object" && body[stage] !== null,
      ),
    );
  approve = (id: string) =>
    this.#post<TransferRequest>(`/desk/v1/transfer-requests/${id}/approve`, isRequest);
  reject = (id: string, reason: string) =>
    this.#post<TransferRequest>(`/desk/v1/transfer-requests/${id}/reject`, isRequest, { reason });

  /** 다른 요청을 모두 끊고 로그아웃한다. */
  async logout(): Promise<Answer<{ keycloak: string }>> {
    this.close();
    this.#life = new AbortController();
    const answer = await this.#post<{ keycloak: string }>(
      "/logout",
      (body) => typeof body.keycloak === "string",
    );
    this.close();
    return answer;
  }

  /**
   * after보다 뒤의 이벤트를 읽는다. 스트림이 닫히면 ok로 끝난다.
   * 끝까지 와서 닫힌 것인지 끊긴 것인지는 여기서 알 수 없다(follow가 세션을 조회해 가린다).
   */
  async events(
    id: string,
    after: number,
    signal: AbortSignal,
    onOpen: () => void,
    onEvents: (events: SessionEvent[]) => void,
  ): Promise<Answer<null>> {
    const life = AbortSignal.any([this.#life.signal, signal]);
    const headers: Record<string, string> = { Accept: "text/event-stream" };
    if (after > 0) headers["Last-Event-ID"] = String(after);
    const response = await this.#fetch(`/api/v1/sessions/${id}/events`, { headers, signal: life });
    if (life.aborted) return { kind: "ended" };
    if (!response) return UNREACHABLE;
    if (!response.ok) return this.#refused(response);
    if (!response.body || !response.headers.get("Content-Type")?.startsWith("text/event-stream"))
      return malformed(response.status);
    onOpen();
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    const events = new EventReader();
    while (true) {
      let text: string;
      try {
        const { done, value } = await reader.read();
        if (life.aborted) return { kind: "ended" };
        if (done) return { kind: "ok", body: null };
        text = decoder.decode(value, { stream: true });
      } catch {
        return life.aborted ? { kind: "ended" } : { kind: "ok", body: null };
      }
      const read = events.push(text);
      if (!read) {
        reader.cancel().catch(() => {});
        return malformed(response.status);
      }
      if (read.length > 0) onEvents(read);
    }
  }

  async #get<T>(path: string, good: Check): Promise<Answer<T>> {
    const life = this.#life.signal;
    const response = await this.#fetch(path, { signal: life });
    if (life.aborted) return { kind: "ended" };
    if (!response) return UNREACHABLE;
    if (!response.ok) return this.#refused(response);
    const body = await json(response);
    if (life.aborted) return { kind: "ended" };
    return body && good(body) ? { kind: "ok", body: body as T } : malformed(response.status);
  }

  async #post<T>(path: string, good: Check, body?: object): Promise<Answer<T>> {
    const life = this.#life.signal;
    const init: RequestInit = { method: "POST", signal: life };
    if (body) {
      init.body = JSON.stringify(body);
      init.headers = { "Content-Type": "application/json" };
    }
    this.#posting += 1;
    const response = await this.#fetch(path, init);
    this.#posting -= 1;
    if (life.aborted) return { kind: "ended" };
    if (!response) return { kind: "unknown" };
    if (response.ok) {
      const answer = await json(response);
      if (life.aborted) return { kind: "ended" };
      return answer && good(answer) ? { kind: "ok", body: answer as T } : { kind: "unknown" };
    }
    const refused = await this.#refused(response, "refused");
    if (refused.kind !== "problem" || refused.status < 500) return refused;
    return refused.status === 503 && UNCHANGED.has(refused.code) ? refused : { kind: "unknown" };
  }

  /** 답의 첫머리까지 받는다. 닿지 못했거나 끊겼으면 null이다. */
  async #fetch(path: string, init: RequestInit): Promise<Response | null> {
    try {
      return await this.#send(path, {
        ...init,
        headers: { ...init.headers, "X-Console": this.#pageKey },
        cache: "no-store",
        redirect: "error",
      });
    } catch {
      return null;
    }
  }

  async #refused(response: Response, fate?: Fate): Promise<Problem | { kind: "ended" }> {
    const life = this.#life.signal;
    // 서비스가 준 401도 로그인이 끝난 것과 같이 다룬다.
    if (response.status === 401) return this.#end("login", fate);
    const body = await json(response);
    if (life.aborted) return { kind: "ended" };
    const code = typeof body?.code === "string" ? body.code : `HTTP ${response.status}`;
    if (code === "page_outdated") return this.#end("outdated", fate);
    const problem: Problem = { kind: "problem", status: response.status, code };
    if (typeof body?.reason === "string") problem.reason = body.reason;
    return problem;
  }

  #end(why: Ended, fate: Fate): { kind: "ended" } {
    if (!this.#life.signal.aborted) {
      this.close();
      this.#onEnded(why, this.fate ?? fate);
    }
    return { kind: "ended" };
  }
}

function malformed(status: number): Problem {
  return { kind: "problem", status, code: "malformed_answer" };
}

/** 본문이 JSON 객체일 때만 준다. */
async function json(response: Response): Promise<Record<string, unknown> | null> {
  try {
    const body = await response.json();
    return typeof body === "object" && body !== null && !Array.isArray(body) ? body : null;
  } catch {
    return null;
  }
}
