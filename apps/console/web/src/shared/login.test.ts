import { expect, test, vi } from "vitest";
import { Login } from "./login";

type Step = () => Response | Promise<Response>;
const reply = (status: number, body: object) => new Response(JSON.stringify(body), { status });
const me =
  (user: string, page_key = `${user}-key`): Step =>
  () =>
    reply(200, { user, page_key });
const refused: Step = () => reply(401, { code: "login_required" });
const down: Step = () => Promise.reject(new Error("끊김"));

function tab(...steps: Step[]) {
  const browser = {
    fetch: vi.fn(async (_path: string, _init: RequestInit) => (steps.shift() ?? down)()),
    path: () => "/approvals",
    goTo: vi.fn(),
    tellTabs: vi.fn(),
  };
  return { login: new Login(browser), browser };
}

async function opened(...steps: Step[]) {
  const made = tab(me("fin-kim"), ...steps);
  await made.login.start();
  const { view } = made.login;
  if (view.kind !== "open") throw new Error(view.kind);
  return { ...made, server: view.server };
}

test("로그인하지 않았으면 지금의 주소를 들고 로그인으로 간다", async () => {
  const { login, browser } = tab(refused);
  await login.start();
  expect(browser.goTo).toHaveBeenCalledWith("/login?next=%2Fapprovals");
  expect(login.view.kind).toBe("checking");
});

test("확인하지 못하면 다시 해 볼 수 있다", async () => {
  const { login } = tab(down, me("fin-kim"));
  await login.start();
  expect(login.view.kind).toBe("unavailable");
  await login.start();
  expect(login.view).toMatchObject({ kind: "open", user: "fin-kim" });
});

test("탭이 다시 보일 때 그대로면 아무것도 바꾸지 않는다", async () => {
  const { login } = await opened(me("fin-kim"), down);
  const before = login.view;
  await login.check();
  await login.check();
  expect(login.view).toBe(before);
});

test.each([
  ["사람", me("lead-choi")],
  ["확인값", me("fin-kim", "new-key")],
])("%s이 바뀌었으면 앞의 서버를 끊고 새로 시작한다", async (_what, step) => {
  const { login, server } = await opened(step);
  await login.check();
  expect(login.view).toMatchObject({ kind: "open" });
  expect(login.view).not.toHaveProperty("server", server);
  expect(await server.sessions()).toEqual({ kind: "ended" });
});

test("보내던 것이 있는데 로그인이 바뀌었으면 결과를 모른다고 알린다", async () => {
  const never: Step = () => new Promise(() => {});
  const { login, server } = await opened(never, me("fin-kim", "new-key"));
  server.approve("TRQ-7K2M9QXA");
  await login.check();
  expect(login.view).toEqual({ kind: "gone", why: "outdated", fate: "unknown" });
});

test("탭이 다시 보일 때 로그인이 끝났으면 지운다", async () => {
  const { login, browser } = await opened(refused);
  await login.check();
  expect(login.view).toMatchObject({ kind: "gone", why: "login" });
  expect(browser.goTo).not.toHaveBeenCalled();
});

test("요청이 page_outdated를 받으면 지운다. 앞 로그인의 늦은 답은 새 화면을 지우지 않는다", async () => {
  const { login, server } = await opened(() => reply(403, { code: "page_outdated" }));
  await server.approve("TRQ-7K2M9QXA");
  expect(login.view).toEqual({ kind: "gone", why: "outdated", fate: "refused" });

  const second = await opened(me("lead-choi"), refused);
  await second.login.check();
  await second.server.sessions();
  expect(second.login.view).toMatchObject({ kind: "open", user: "lead-choi" });
});

test("로그아웃은 답을 기다리지 않고 지우고, 다른 탭에 알린다", async () => {
  const { login, browser } = await opened(() => reply(200, { keycloak: "ended" }));
  const leaving = login.logOut();
  expect(login.view.kind).toBe("leaving");
  await leaving;
  expect(browser.tellTabs).toHaveBeenCalledTimes(1);
  expect(login.view).toMatchObject({ kind: "gone", why: "logged_out" });
});

test.each([
  [() => reply(200, { keycloak: "unknown" }), "logged_out_keycloak_unknown"],
  [down, "logout_unknown"],
  [refused, "login"],
  [() => reply(403, { code: "page_outdated" }), "logout_refused", 0],
  [() => reply(403, { code: "not_from_console" }), "logout_refused", 0],
] as [Step, string, number?][])("로그아웃의 답(%#)", async (step, why, told = 1) => {
  const { login, browser } = await opened(step);
  await login.logOut();
  expect(login.view).toMatchObject({ kind: "gone", why });
  expect(browser.tellTabs).toHaveBeenCalledTimes(told);
});

test("다른 탭이 로그아웃했으면 지우고, 묻고 있던 답으로 되살리지 않는다", async () => {
  const { login, server } = await opened(me("fin-kim", "late"));
  const late = login.check();
  login.toldByTab();
  await late;
  expect(login.view).toMatchObject({ kind: "gone", why: "elsewhere" });
  expect(await server.sessions()).toEqual({ kind: "ended" });
});
