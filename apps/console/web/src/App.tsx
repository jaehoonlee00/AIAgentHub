import { Component, type ReactNode, useSyncExternalStore } from "react";
import { Approvals } from "./approvals/Approvals";
import { Conversation } from "./chat/Conversation";
import { Home } from "./chat/Home";
import { Link } from "./shared/Link";
import { type Gone, type Login, loginAddress } from "./shared/login";
import { OpenContext } from "./shared/open";
import { readRoute, usePath } from "./shared/route";
import type { Fate } from "./shared/server";
import { Untrusted } from "./shared/Untrusted";
import { Trail } from "./trail/Trail";

export function App({ login }: { login: Login }) {
  const view = useSyncExternalStore(login.subscribe, login.current);
  const path = usePath();
  switch (view.kind) {
    case "checking":
      return <Plain>로그인을 확인하는 중입니다.</Plain>;
    case "leaving":
      return <Plain>로그아웃하는 중입니다.</Plain>;
    case "unavailable":
      return (
        <Plain>
          지금은 로그인을 확인할 수 없습니다.{" "}
          <button type="button" onClick={() => login.start()}>
            다시 하기
          </button>
        </Plain>
      );
    case "gone":
      return <GoneView why={view.why} fate={view.fate} path={path} />;
    case "open":
      // key가 로그인마다 다르므로 사람이나 로그인이 바뀌면 앞의 화면이 쥔 것이 모두 버려진다.
      return (
        <OpenContext key={view.pageKey} value={view}>
          <header>
            <nav>
              <Link to="/">대화</Link>
              <Link to="/approvals">승인함</Link>
            </nav>
            <span className="person">
              <Untrusted text={view.user} />
              <button type="button" onClick={() => login.logOut()}>
                로그아웃
              </button>
            </span>
          </header>
          <main>
            <Broken key={path}>
              <Screen path={path} />
            </Broken>
          </main>
        </OpenContext>
      );
  }
}

function Screen({ path }: { path: string }) {
  const route = readRoute(path);
  switch (route.screen) {
    case "home":
      return <Home />;
    case "session":
      return <Conversation id={route.id} />;
    case "approvals":
      return <Approvals />;
    case "approval":
      return <Approvals requestId={route.id} />;
    case "transfer":
      return <Trail requestId={route.id} />;
    case "none":
      return (
        <p>
          그런 화면이 없습니다. <Link to="/">처음으로</Link>
        </p>
      );
  }
}

const GONE: Record<Gone, string> = {
  login: "로그인이 끝났습니다. 로그인이 필요합니다.",
  outdated: "이 화면을 연 뒤에 로그인이 바뀌었습니다. 이 화면으로는 로그인이 필요합니다.",
  elsewhere: "다른 탭에서 로그아웃을 눌러 이 화면을 지웠습니다. 계속하려면 로그인이 필요합니다.",
  logged_out: "로그아웃했습니다.",
  logged_out_keycloak_unknown:
    "콘솔에서는 로그아웃했습니다. 로그인 서버에서도 끝났는지는 모릅니다. 이 브라우저에서 다시 로그인하면 비밀번호 없이 들어갈 수 있습니다.",
  logout_refused:
    "로그아웃되지 않았습니다. 이 브라우저의 로그인은 살아 있습니다. 아래를 눌러 다시 열고 로그아웃해 주세요.",
  logout_unknown:
    "로그아웃이 끝났는지 모릅니다. 아래를 눌러 다시 열었을 때 이름이 보이면 한 번 더 로그아웃해 주세요.",
};

const FATE = {
  refused: "방금 보낸 것은 받아들여지지 않았습니다.",
  unknown: "방금 보낸 것이 받아들여졌는지는 모릅니다. 다시 들어와 지금의 상태를 확인해 주세요.",
};

/** 내용을 지운 뒤의 화면. 링크는 모두 페이지를 새로 연다. */
function GoneView({ why, fate, path }: { why: Gone; fate: Fate; path: string }) {
  // 로그인이 살아 있을 수 있는 것은 그 로그인으로 다시 연다. 새 로그인은 다른 탭의 화면을 끊는다.
  const reopen = ["outdated", "logout_refused", "logout_unknown"].includes(why);
  return (
    <Plain>
      {GONE[why]} {fate && FATE[fate]}{" "}
      <a href={reopen ? path : loginAddress(path)}>{reopen ? "다시 열기" : "로그인"}</a>
    </Plain>
  );
}

function Plain({ children }: { children: ReactNode }) {
  return (
    <main>
      <h1>AIAgentHub 콘솔</h1>
      <p role="status">{children}</p>
    </main>
  );
}

/** 그리다 오류가 난 화면을 빈 화면으로 두지 않는다. */
class Broken extends Component<{ children: ReactNode }, { broken: boolean }> {
  override state = { broken: false };

  static getDerivedStateFromError() {
    return { broken: true };
  }

  override render() {
    if (!this.state.broken) return this.props.children;
    return <p role="alert">이 화면을 그리지 못했습니다. 새로 고쳐 지금의 상태를 확인해 주세요.</p>;
  }
}
