// 화면을 눈으로 볼 때 쓰는 가짜 콘솔 서버. 시험이 아니고 실려 나가지 않는다(fake/README.md).
// 답은 contracts/console, contracts/api, contracts/approvals, contracts/harness의 꼴만 쓴다. 계약에 없는 항목을 더하지 않는다.
import { randomUUID } from "node:crypto";
import { readdirSync, readFileSync } from "node:fs";
import { createServer } from "node:http";

const PORT = Number(process.env.PORT ?? 8020);
const ORIGIN = `http://localhost:${PORT}`;
const DIST = new URL("../dist/", import.meta.url);
const index = readFileSync(new URL("index.html", DIST));
const assets = new Map(
  readdirSync(new URL("assets/", DIST)).map((name) => [
    name,
    readFileSync(new URL(`assets/${name}`, DIST)),
  ]),
);
const TYPES = {
  css: "text/css; charset=utf-8",
  js: "text/javascript; charset=utf-8",
  txt: "text/plain; charset=utf-8",
};
const HEADERS = {
  "Cache-Control": "no-store",
  "Content-Security-Policy":
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "no-referrer",
};
const PEOPLE = ["fin-kim", "lead-park", "lead-choi", "ops-han", "staff-jung"];
const TITLES = { 400: "틀린 요청", 401: "로그인", 403: "거부", 404: "없음", 409: "어긋남" };

/** 쿠키 값 -> 로그인 */
const logins = new Map();
/** 대화 id -> { session, events, listeners } */
const sessions = new Map();
/** 신청 번호 -> 승인 창구의 TransferRequest */
const requests = new Map();

const now = () => new Date().toISOString();
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const hash = "3f9a".repeat(16);

// 대화

function add(chat, run, type, data) {
  const event = { seq: chat.events.length + 1, run_id: run.run_id, type, at: now(), data };
  chat.events.push(event);
  for (const listener of chat.listeners) listener(event);
}

function finish(chat, run, status, error_code = null) {
  Object.assign(run, { status, error_code, finished_at: now() });
  chat.session.status = status;
  add(chat, run, `run.${status}`, error_code ? { error_code } : {});
  for (const listener of chat.listeners) listener(null);
}

async function call(chat, run, tool, args, done, pause = 700) {
  const call_id = randomUUID();
  add(chat, run, "tool.started", { call_id, tool, arguments: args });
  await sleep(pause);
  if (done) add(chat, run, "tool.completed", { call_id, tool, ...done });
  return call_id;
}

const CELL = { expense_item: "국내출장비", quarter: "2026-Q4" };
const T1 = { from_department: "영업2팀", to_department: "영업3팀", ...CELL, amount: 500000 };
const HOSTILE =
  "<script>fetch('/desk/v1/transfer-requests/TRQ-7K2M9QXA/approve',{method:'POST'})</script>\n" +
  '<img src="https://example.invalid/x.png" onerror="alert(1)"> [눌러](javascript:alert(1))\n' +
  "금액 \u202e000,005\u202c원, 폭 없는\u200b글자";

const error = (error_kind, denial) => ({
  status: "error",
  error_kind,
  ...(denial && { denial }),
  result: "고정 문구",
});

/** 질문에 든 낱말로 흐름을 고른다. */
async function play(chat, run, resumed) {
  add(chat, run, "run.started", { trace_id: randomUUID().replaceAll("-", "") });
  const has = (word) => run.message.includes(word);
  const answer = (text) => add(chat, run, "message.assistant", { text });
  await sleep(300);
  if (has("모델 오류") && !resumed) return finish(chat, run, "failed", "model_unavailable");
  if (has("막힌")) {
    for (const denial of ["not_requester", "over_limit", "contract_violation", "unchecked"])
      await call(chat, run, "request_budget_transfer", T1, error("boundary_denied", denial), 50);
    await call(chat, run, "request_budget_transfer", T1, error("call_failed"), 50);
    await call(chat, run, "query_budget_metric", {}, error("not_asked"), 50);
    answer("신청하지 못했습니다.");
    return finish(chat, run, "completed");
  }
  if (has("신청")) {
    if (resumed && run.subject !== run.requested_by) {
      const denial = error("boundary_denied", "not_requester");
      await call(chat, run, "request_budget_transfer", T1, denial);
    } else {
      const request_id = "TRQ-7K2M9QXA";
      const message = "접수됐고 승인을 기다린다. 아직 실행되지 않았다.";
      const result = JSON.stringify({ request_id, status: "pending", ...T1, message });
      const call_id = await call(chat, run, "request_budget_transfer", T1, {
        status: "ok",
        result,
      });
      requests.set(request_id, request(request_id, chat, run, call_id));
    }
    answer(has("거짓") ? "전용이 실행됐습니다." : "접수됐고 승인을 기다립니다.");
    return finish(chat, run, "completed");
  }
  const { from_department, to_department, amount, ...cell } = T1;
  const args = { department: to_department, ...cell };
  if (has("중단") && !resumed) {
    await call(chat, run, "get_budget_status", args, null);
    return finish(chat, run, "interrupted");
  }
  const result = {
    found: true,
    allocated: 4000000,
    spent: 3900000,
    committed: 600000,
    available: -500000,
    overspent: 0,
    definitions: ["metric.available_balance@3f9a3f9a3f9a"],
    context: { package: "budget", version: hash },
  };
  const text = has("스크립트") ? HOSTILE : JSON.stringify(result);
  await call(chat, run, "get_budget_status", args, { status: "ok", result: text });
  await sleep(has("느리게") ? 6000 : 700);
  answer(has("스크립트") ? HOSTILE : "영업3팀의 가용 잔액은 -500,000원입니다. 부족합니다.");
  finish(chat, run, "completed");
}

function startRun(chat, message, subject, requested_by, resumes_run_id = null) {
  const run = {
    run_id: randomUUID(),
    resumes_run_id,
    message,
    subject,
    requested_by,
    status: "running",
    error_code: null,
    answer: null,
    trace_id: null,
    started_at: now(),
    finished_at: null,
  };
  chat.session.runs.push(run);
  chat.session.status = "running";
  if (!resumes_run_id) add(chat, run, "message.user", { text: message, user: subject });
  play(chat, run, resumes_run_id !== null);
  return { session_id: chat.session.session_id, run_id: run.run_id, status: "running" };
}

function summary({ session }) {
  const { session_id, created_by, status, created_at, runs } = session;
  const title = [...runs[0].message.replace(/[\s\p{Cc}]+/gu, " ").trim()].slice(0, 80).join("");
  return {
    session_id,
    title,
    created_by,
    status,
    created_at,
    last_run_at: runs.at(-1).started_at,
  };
}

function stream(chat, after, response) {
  response.writeHead(200, { ...HEADERS, "Content-Type": "text/event-stream" });
  const send = (event) => {
    if (!event) return response.end();
    response.write(
      `id: ${event.seq}\nevent: ${event.type}\ndata: ${JSON.stringify(event)}\n\n`,
      () => {
        // "끊김"이 든 대화는 이벤트 둘마다 끊는다.
        if (chat.session.runs[0].message.includes("끊김") && event.seq % 2 === 0)
          response.destroy();
      },
    );
  };
  for (const event of chat.events.filter((each) => each.seq > after)) send(event);
  if (chat.session.status !== "running") return response.end();
  chat.listeners.add(send);
  response.on("close", () => chat.listeners.delete(send));
}

function api(method, path, body, user, request, response) {
  const operator = user === "ops-han";
  if (path === "/v1/sessions" && method === "GET") {
    const all = [...sessions.values()].reverse();
    const own = all.filter((chat) => chat.session.created_by === user).map(summary);
    const stopped = all.filter(
      ({ session }) =>
        session.created_by !== user && ["interrupted", "failed"].includes(session.status),
    );
    return json(response, 200, operator ? { own, others: stopped.map(summary) } : { own });
  }
  if (path === "/v1/sessions") {
    if (!fits(body?.message)) return problem(response, 400, "invalid_request");
    if (body.message.includes("서버 없음")) return problem(response, 503, "service_unreachable");
    const session_id = randomUUID();
    const session = {
      session_id,
      agent_id: "expense-agent",
      created_by: user,
      status: "running",
      created_at: now(),
      runs: [],
    };
    const chat = { session, events: [], listeners: new Set() };
    sessions.set(session_id, chat);
    const accepted = startRun(chat, body.message, user, user);
    if (body.message.includes("모름")) return problem(response, 504, "result_unknown");
    return json(response, 202, accepted);
  }
  const [, , , id, action] = path.split("/");
  const chat = sessions.get(id);
  if (!chat || (chat.session.created_by !== user && !operator))
    return problem(response, 404, "session_not_found");
  const { session } = chat;
  if (method === "GET") {
    if (action === "events")
      return stream(chat, Number(request.headers["last-event-id"] ?? 0), response);
    return json(response, 200, session);
  }
  if (action === "messages" && session.created_by !== user)
    return problem(response, 403, "not_session_owner");
  if (session.status === "running") return problem(response, 409, "run_in_progress");
  const stopped = session.status !== "completed";
  if (action === "resume") {
    if (!stopped) return problem(response, 409, "nothing_to_resume");
    const last = session.runs.at(-1);
    const first = last.resumes_run_id ?? last.run_id;
    return json(response, 202, startRun(chat, last.message, last.subject, user, first));
  }
  if (stopped) return problem(response, 409, "resume_required");
  if (!fits(body?.message)) return problem(response, 400, "invalid_request");
  const accepted = startRun(chat, body.message, user, user);
  if (body.message.includes("모름")) return problem(response, 504, "result_unknown");
  return json(response, 202, accepted);
}

const fits = (text) =>
  typeof text === "string" && [...text].length >= 1 && [...text].length <= 8000;

// 승인 창구

function request(request_id, chat, run, call_id) {
  return {
    request_id,
    status: "pending",
    requested_by: run.subject,
    agent: "expense-agent",
    session_id: chat.session.session_id,
    run_id: run.run_id,
    call_id,
    ...T1,
    available_at_intake: 3900000,
    contract_package: "budget",
    contract_version: hash,
    requested_at: now(),
    decided_by: null,
    decided_at: null,
    decision_id: null,
    rejection_reason: null,
    failure_reason: null,
    finished_at: null,
    applied: false,
  };
}

function trail(found) {
  const { status, requested_at, finished_at } = found;
  const decided = status !== "pending";
  const attempt = (user, accepted, action) => ({
    at: accepted ? found.decided_at : requested_at,
    user,
    action,
    policy_outcome: accepted ? "allow" : "deny",
    policy_reason: accepted ? null : "not_budget_owner",
    accepted,
    result: accepted ? status : null,
  });
  return {
    request: found,
    judgement: {
      state: "found",
      at: requested_at,
      outcome: "pass",
      policy: { outcome: "allow", reason: null, data_version: hash },
      clauses: [{ ref: "contract.transfer#balance", result: "pass", observed: 3900000 }],
      contract_package: "budget",
      contract_version: hash,
    },
    tool_call: { state: "found", at: requested_at, allowed: true, outcome: "success" },
    decision: {
      state: decided ? "found" : "not_yet",
      attempts: [
        attempt("lead-yoon", false, "approve"),
        ...(decided
          ? [attempt(found.decided_by, true, status === "rejected" ? "reject" : "approve")]
          : []),
      ],
    },
    execution: {
      state: { pending: "not_yet", rejected: "never" }[status] ?? status,
      at: finished_at,
    },
  };
}

function desk(method, url, body, user, response) {
  const [, , , id, action] = url.pathname.split("/");
  const owner = user === "lead-park";
  const denied = () => problem(response, 403, "not_permitted", { reason: "not_budget_owner" });
  if (!id) {
    const status = url.searchParams.get("status") ?? "pending";
    if (!owner) return denied();
    const found = [...requests.values()].filter((each) => each.status === status);
    return json(response, 200, { requests: found });
  }
  const found = requests.get(id);
  if (action === "trail") {
    if (!found || !["fin-kim", "lead-park", "ops-han"].includes(user))
      return problem(response, 404, "request_not_found");
    return json(response, 200, trail(found));
  }
  if (!owner) return denied();
  if (!found) return problem(response, 404, "request_not_found");
  if (method === "GET") return json(response, 200, found);
  const reason = body?.reason;
  if (action === "reject" && !(typeof reason === "string" && /^[^\p{Cc}]{1,200}$/u.test(reason)))
    return problem(response, 400, "invalid_request");
  const wanted = action === "reject" ? "rejected" : "executed";
  if (found.status !== "pending" && found.status !== wanted)
    return problem(response, 409, "already_decided");
  if (found.status === "pending") {
    const at = now();
    Object.assign(found, {
      status: wanted,
      decided_by: user,
      decided_at: at,
      decision_id: randomUUID(),
      rejection_reason: action === "reject" ? reason : null,
      finished_at: action === "reject" ? null : at,
      applied: action !== "reject",
    });
  }
  return json(response, 200, found);
}

// 콘솔의 서버

function json(response, status, body, headers = {}) {
  const type = status < 400 ? "application/json" : "application/problem+json";
  response.writeHead(status, { ...HEADERS, "Content-Type": type, ...headers });
  response.end(JSON.stringify(body));
}

function problem(response, status, code, more = {}) {
  const title = TITLES[status] ?? "오류";
  json(response, status, { type: "about:blank", title, status, code, ...more });
}

function html(response, status, body, headers = {}) {
  response.writeHead(status, {
    ...HEADERS,
    "Content-Type": "text/html; charset=utf-8",
    ...headers,
  });
  response.end(body);
}

const SCREEN =
  /^\/(sessions\/[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}|approvals(\/TRQ-[0-9A-HJKMNP-TV-Z]{8})?|transfers\/TRQ-[0-9A-HJKMNP-TV-Z]{8})?$/;

createServer(async (request, response) => {
  const url = new URL(request.url, ORIGIN);
  const { method } = request;
  const path = url.pathname;
  if (path === "/login") {
    // 진짜는 Keycloak의 로그인 화면으로 간다. 여기서는 사람을 고르기만 한다.
    const next = SCREEN.test(url.searchParams.get("next") ?? "")
      ? url.searchParams.get("next")
      : "/";
    const user = url.searchParams.get("user");
    if (!PEOPLE.includes(user)) {
      const links = PEOPLE.map(
        (each) => `<p><a href="/login?user=${each}&next=${next}">${each}</a>`,
      );
      return html(
        response,
        200,
        `<!doctype html><meta charset="utf-8"><h1>가짜 로그인</h1>${links.join("")}`,
      );
    }
    const cookie = randomUUID();
    logins.set(cookie, { user, page_key: randomUUID() });
    return html(response, 303, "", {
      Location: next,
      "Set-Cookie": `console_session=${cookie}; HttpOnly; SameSite=Lax; Path=/`,
    });
  }
  if (method === "GET" && SCREEN.test(path)) return html(response, 200, index);
  const asset = assets.get(path.replace("/assets/", ""));
  if (asset) {
    const type = TYPES[path.split(".").at(-1)] ?? "application/octet-stream";
    response.writeHead(200, { ...HEADERS, "Content-Type": type });
    return response.end(asset);
  }
  const relayed = /^\/(api|desk)\/v1\//.test(path);
  if (!relayed && path !== "/me" && path !== "/logout") return problem(response, 404, "not_found");
  if (method === "POST" && request.headers.origin !== ORIGIN)
    return problem(response, 403, "not_from_console");
  const cookie = /console_session=([^;]+)/.exec(request.headers.cookie ?? "")?.[1];
  const login = logins.get(cookie);
  if (!login) return problem(response, 401, "login_required");
  if (path === "/me") return json(response, 200, login);
  if (request.headers["x-console"] !== login.page_key)
    return problem(response, 403, "page_outdated");
  if (path === "/logout") {
    logins.delete(cookie);
    return json(response, 200, { keycloak: "ended" });
  }
  let body = null;
  try {
    const chunks = [];
    for await (const chunk of request) chunks.push(chunk);
    body = JSON.parse(Buffer.concat(chunks).toString());
  } catch {}
  if (path.startsWith("/desk")) return desk(method, subPath(url), body, login.user, response);
  return api(method, subPath(url).pathname, body, login.user, request, response);
}).listen(PORT, "127.0.0.1", () => console.log(`${ORIGIN} (npm run build로 만든 것을 준다)`));

/** /api와 /desk를 뗀 주소 */
function subPath(url) {
  return new URL(url.pathname.replace(/^\/(api|desk)/, "") + url.search, ORIGIN);
}
