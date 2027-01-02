import { askMe, type Ended, type Fate, Server } from "./server";

/** 화면을 지운 까닭 */
export type Gone =
  Ended | "elsewhere" | "logged_out" | "logged_out_keycloak_unknown" | "logout_unknown";

export type View =
  | { kind: "checking" }
  | { kind: "unavailable" }
  | { kind: "open"; user: string; pageKey: string; server: Server }
  | { kind: "leaving" }
  | { kind: "gone"; why: Gone; fate?: Fate };

export type Browser = {
  fetch: (path: string, init: RequestInit) => Promise<Response>;
  /** 지금의 주소(경로만) */
  path: () => string;
  goTo: (address: string) => void;
  /** 같은 출처의 다른 탭에 로그아웃을 알린다 */
  tellTabs: () => void;
};

export function loginAddress(path: string): string {
  return `/login?${new URLSearchParams({ next: path })}`;
}

/**
 * 이 탭이 누구의 것인지를 쥔다. 내용을 그리는 화면은 open일 때만 있고, 로그인마다 새로 세운다(App).
 * 그래서 open을 벗어나면 화면의 내용과 메모리의 것이 함께 사라진다.
 */
export class Login {
  view: View = { kind: "checking" };
  #browser: Browser;
  #listeners = new Set<() => void>();
  #asked = 0;

  constructor(browser: Browser) {
    this.#browser = browser;
  }

  subscribe = (listener: () => void) => {
    this.#listeners.add(listener);
    return () => this.#listeners.delete(listener);
  };

  current = () => this.view;

  /** 처음 열 때와 뒤로 가기로 되살아났을 때. 가진 것을 지우고 처음부터 본다. */
  async start() {
    this.#show({ kind: "checking" });
    await this.check();
  }

  /** 탭이 다시 보일 때. 사람이나 확인값이 그대로면 아무것도 바꾸지 않는다. */
  async check() {
    const before = this.view;
    if (before.kind !== "checking" && before.kind !== "open") return;
    const turn = ++this.#asked;
    const me = await askMe(this.#browser.fetch);
    if (turn !== this.#asked || this.view !== before) return;
    if (me === "login") {
      if (before.kind === "open")
        return this.#show({ kind: "gone", why: "login", fate: before.server.fate });
      return this.#browser.goTo(loginAddress(this.#browser.path()));
    }
    if (me === "unavailable") {
      if (before.kind === "checking") this.#show({ kind: "unavailable" });
      return;
    }
    if (before.kind === "open" && before.user === me.user && before.pageKey === me.page_key) return;
    const server: Server = new Server(this.#browser.fetch, me.page_key, (why, fate) => {
      if (this.view.kind === "open" && this.view.server === server)
        this.#show({ kind: "gone", why, fate });
    });
    this.#show({ kind: "open", user: me.user, pageKey: me.page_key, server });
  }

  /** 누르는 순간 내용을 지운다. 답을 기다리는 동안 남의 눈에 남기지 않는다. */
  async logOut() {
    if (this.view.kind !== "open") return;
    const { server } = this.view;
    const { fate } = server;
    this.#show({ kind: "leaving" });
    const answer = await server.logout();
    this.#browser.tellTabs();
    if (answer.kind === "ended") return this.#show({ kind: "gone", why: "login", fate });
    if (answer.kind !== "ok") return this.#show({ kind: "gone", why: "logout_unknown", fate });
    const why = answer.body.keycloak === "ended" ? "logged_out" : "logged_out_keycloak_unknown";
    this.#show({ kind: "gone", why, fate });
  }

  /** 다른 탭이 로그아웃했다. */
  toldByTab() {
    if (this.view.kind === "leaving" || this.view.kind === "gone") return;
    const fate = this.view.kind === "open" ? this.view.server.fate : undefined;
    this.#show({ kind: "gone", why: "elsewhere", fate });
  }

  #show(view: View) {
    if (this.view.kind === "open" && view.kind !== "leaving") this.view.server.close();
    this.view = view;
    for (const listener of this.#listeners) listener();
  }
}
