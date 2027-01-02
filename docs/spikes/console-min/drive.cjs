// 버릴 코드. 진짜 브라우저로 두 방식을 돌리고 본 것을 한 줄씩 찍는다. 토큰과 비밀번호는 찍지 않는다.
//   SPIKE_DIR=/tmp node docs/spikes/console-min/drive.cjs
const { chromium } = require("playwright");
const http = require("node:http");
const fs = require("node:fs");

const ORIGIN = "http://127.0.0.1:18020";
const KC = "18081";
const people = JSON.parse(fs.readFileSync(`${process.env.SPIKE_DIR ?? "/tmp"}/console-people.json`));
const show = (name, value) => console.log(`${name}: ${typeof value === "string" ? value : JSON.stringify(value)}`);

async function signIn(page, user) {
  await page.fill("#username", user);
  await page.fill("#password", people[user]);
  await page.click("#kc-login");
}

// 로그인 화면이 몇 번 떴는지도 센다.
async function person(browser, user, start) {
  const context = await browser.newContext();
  const page = await context.newPage();
  const hops = [];
  page.on("request", (r) => r.isNavigationRequest() && hops.push(new URL(r.url()).pathname));
  page.on("pageerror", (e) => show(`${user} 페이지 오류`, String(e)));
  await start(page);
  await signIn(page, user);
  return { context, page, hops };
}

// 페이지가 처음 부를 때 /me에서 자기 값을 받아 두고 계속 쓴다.
const act = (page, method, path, body) =>
  page.evaluate(
    async ([m, p, b]) => {
      window.mine ??= (await (await fetch("/me")).json()).page;
      return window.spike.call(m, p, b, { "X-Console": window.mine });
    },
    [method, path, body],
  );

const listen = (page, url, after, stopAt, headers = {}) =>
  page.evaluate(
    async ([u, a, stop, h]) => {
      const seen = [];
      const cut = new AbortController();
      const last = await window.spike.events(u, a, h, (e) => {
        seen.push(e);
        if (e.seq === stop) cut.abort();
      }, cut.signal);
      return { seen, last };
    },
    [url, after, stopAt, headers],
  );
// 서버가 적은 시각과 브라우저에 온 시각의 차이 가운데 가장 큰 것. 같은 컴퓨터의 시계다.
const late = (seen) => Math.max(...seen.map((e) => e.came - Date.parse(e.at)));
const types = (seen) => seen.map((e) => `${e.seq}:${e.type}`).join(" ");

async function main() {
  const browser = await chromium.launch();
  const cookieOn = {};
  // 다른 사이트의 몫. 폼을 저절로 보내는 페이지를 준다.
  const other = http.createServer((request, answer) => {
    cookieOn[request.headers.host] = (request.headers.cookie ?? "").includes("console_session");
    answer.setHeader("content-type", "text/html");
    const [, kind, id] = request.url.split("/");
    if (kind === "frame") return answer.end(`<iframe src="${ORIGIN}/"></iframe>`);
    answer.end(`<form method="post" action="${ORIGIN}/desk/v1/transfer-requests/${id}/${kind}"></form>
      <script>document.forms[0].submit()</script>`);
  });
  await new Promise((done) => other.listen(18099, "0.0.0.0", done));

  // --- 가. 토큰을 서버에
  const fin = await person(browser, "fin-kim", async (page) => {
    await page.goto(`${ORIGIN}/`);
    await page.click("#login");
  });
  await fin.page.waitForURL(`${ORIGIN}/`);
  show("가 로그인의 이동", fin.hops.join(" -> "));
  show("가 두 토큰", await fin.page.evaluate(() => fetch("/me").then((r) => r.json()).then(({ page, ...rest }) => rest)));
  show("가 스크립트에서 보이는 쿠키", JSON.stringify(await fin.page.evaluate(() => document.cookie)));

  const made = await act(fin.page, "POST", "/api/v1/sessions", { message: "영업3팀 2026년 4분기 국내출장비 얼마나 남았어?" });
  show("가 세션 만들기", made.status);
  const session = `/api/v1/sessions/${made.body.session_id}`;
  const whole = await listen(fin.page, `${session}/events`, 0);
  show("가 이벤트", types(whole.seen));
  show("가 이벤트 사이(ms)", whole.seen.slice(1).map((e, i) => e.came - whole.seen[i].came));
  show("가 가장 늦게 온 것(ms)", late(whole.seen));
  show("가 쿠키만으로 EventSource", await fin.page.evaluate((u) => new Promise((done) => {
    const source = new EventSource(u);
    let n = 0;
    const count = () => (n += 1);
    for (const t of ["message.user", "run.started", "message.assistant"]) source.addEventListener(t, count);
    source.onerror = () => { source.close(); done(`이름 셋의 이벤트 ${n}개`); };
  }), `${session}/events`));

  await act(fin.page, "POST", `${session}/messages`, { message: "영업2팀 같은 비목에서 500,000원을 전용 신청해 줘." });
  const first = await listen(fin.page, `${session}/events`, whole.last, whole.last + 3);
  const rest = await listen(fin.page, `${session}/events`, first.last);
  show("가 끊기 전", types(first.seen));
  show("가 다시 붙은 뒤", types(rest.seen));
  const view = await act(fin.page, "GET", session);
  const [request] = view.body.submitted_requests;
  show("가 접수된 신청", request.status_at_submission);
  show("가 fin-kim이 승인 창구의 목록을 부름", await act(fin.page, "GET", "/desk/v1/transfer-requests"));

  const lead = await person(browser, "lead-park", (page) => page.goto(`${ORIGIN}/login`));
  await lead.page.waitForURL(`${ORIGIN}/`);
  const path = `/desk/v1/transfer-requests/${request.request_id}`;
  show("가 lead-park의 목록", (await act(lead.page, "GET", "/desk/v1/transfer-requests")).body.requests.length);
  show("가 lead-park이 남의 세션을 봄", (await act(lead.page, "GET", session)).status);
  // 승인하는 사람의 브라우저에서 다른 페이지가 승인을 시킨다.
  for (const host of ["127.0.0.1", "localhost"]) {
    const bad = await lead.context.newPage();
    await bad.goto(`http://${host}:18099/approve/${request.request_id}`, { waitUntil: "commit" });
    await bad.waitForURL(`${ORIGIN}/**`);
    show(`가 ${host}:18099의 폼이 시킨 승인`, await bad.textContent("body"));
    show(`가 ${host}:18099에 콘솔의 쿠키가 감`, cookieOn[`${host}:18099`]);
    await bad.close();
  }
  show("가 헤더 없는 승인", await lead.page.evaluate((u) => fetch(u, { method: "POST" }).then((r) => r.status), `${path}/approve`));
  const framing = await lead.context.newPage();
  await framing.goto("http://127.0.0.1:18099/frame");
  show("가 끼워 넣은 콘솔의 주소와 글", [framing.frames()[1]?.url(), await framing.frames()[1]?.evaluate(() => document.title)]);
  await framing.close();
  // 다른 탭에서 로그아웃하고 다른 책임자로 로그인한다. 앞의 탭은 그대로 열려 있다.
  const tab = await lead.context.newPage();
  await tab.goto(`${ORIGIN}/`);
  await act(tab, "POST", "/logout");
  await tab.goto(`${ORIGIN}/login`);
  await signIn(tab, "lead-choi");
  await tab.waitForURL(`${ORIGIN}/`);
  show("가 사람이 바뀐 뒤 앞의 탭에서 누른 승인", await act(lead.page, "POST", `${path}/approve`));
  show("가 그때 쿠키의 사람", await lead.page.evaluate(() => fetch("/me").then((r) => r.json()).then((m) => m.desk.preferred_username)));
  await act(tab, "POST", "/logout");
  await tab.close();
  await lead.page.goto(`${ORIGIN}/login`);
  await signIn(lead.page, "lead-park");
  await lead.page.waitForURL(`${ORIGIN}/`);
  const approved = await act(lead.page, "POST", `${path}/approve`);
  show("가 승인", [approved.status, approved.body.status, approved.body.applied]);

  show("가 로그아웃", await act(lead.page, "POST", "/logout"));
  show("가 로그아웃한 뒤 /me", await lead.page.evaluate(() => fetch("/me").then((r) => r.status)));
  await lead.page.goto(`${ORIGIN}/login`);
  show("가 다시 로그인하면 비밀번호를 묻는가", await lead.page.locator("#password").isVisible());

  // --- 나. 토큰을 브라우저에
  const own = await person(browser, "lead-park", async (page) => {
    await page.goto(`${ORIGIN}/browser?kc=${KC}`);
    await page.evaluate(() => window.spike.login());
    await page.waitForSelector("#username");
  });
  await own.page.waitForFunction(() => document.querySelector("#out")?.textContent === "ready");
  show("나 로그인의 이동", own.hops.join(" -> "));
  show("나 스크립트가 가진 것", await own.page.evaluate(() => window.spike.held()));
  const via = (name, where, method = "GET", body) =>
    own.page.evaluate(([n, m, u, b]) => window.spike.call(n, m, u, b).catch((e) => String(e)), [name, method, where, body]);
  show("나 승인 창구(같은 출처의 중계)", (await via("desk", "/relay/desk/v1/transfer-requests?status=executed")).status);
  show("나 승인 창구(18010을 바로)", await via("desk", "http://127.0.0.1:18010/v1/transfer-requests"));
  show("나 진입 API의 토큰으로 승인 창구", (await via("api", "/relay/desk/v1/transfer-requests")).body.code);
  show("나 승인 창구의 토큰으로 진입 API", (await via("desk", "/relay/api/v1/sessions", "POST", { message: "안녕" })).body.code);
  show("나 갱신", await own.page.evaluate(() => window.spike.refresh("desk").then(() => "됨", String)));
  const mine = await via("api", "/relay/api/v1/sessions", "POST", { message: "영업3팀 2026년 4분기 국내출장비 얼마나 남았어?" });
  const heard = await own.page.evaluate(async (u) => {
    const seen = [];
    await window.spike.events(u, 0, (e) => seen.push(e));
    return seen;
  }, `/relay/api/v1/sessions/${mine.body.session_id}/events`);
  show("나 이벤트", `${types(heard)}, 가장 늦게 온 것 ${late(heard)}ms`);
  await own.page.reload();
  show("나 새로고침 뒤 가진 것", await own.page.evaluate(() => window.spike.held()));

  const stranger = await (await browser.newContext()).newPage();
  const asked = new URL((await fetch(`${ORIGIN}/login`, { redirect: "manual" })).headers.get("location"));
  asked.searchParams.set("prompt", "none");
  asked.searchParams.set("redirect_uri", `${ORIGIN}/browser`);
  await stranger.goto(asked.href);
  show("로그인이 없을 때 prompt=none", new URL(stranger.url()).searchParams.get("error"));

  await browser.close();
  other.close();
}
main().catch((error) => {
  console.error(error);
  process.exit(1);
});
