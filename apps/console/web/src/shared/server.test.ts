import { expect, test, vi } from "vitest";
import { askMe, Server } from "./server";

const ID = "0b0e3a52-3a0f-4c56-9f0e-2f6f5f1f9a11";
const reply = (status: number, body: unknown = {}) =>
  new Response(typeof body === "string" ? body : JSON.stringify(body), { status });
const code = (status: number, name: string, more = {}) =>
  reply(status, { type: "about:blank", title: "", status, code: name, ...more });

function open(...answers: (Response | Error)[]) {
  const send = vi.fn(async (_path: string, _init: RequestInit) => {
    const answer = answers.shift();
    if (answer instanceof Response) return answer;
    throw answer ?? new Error("답이 모자란다");
  });
  const onEnded = vi.fn();
  return { server: new Server(send, "key-1", onEnded), send, onEnded };
}

test("모든 요청에 확인값을 싣고 질문은 본문에 그대로 싣는다", async () => {
  const { server, send } = open(
    reply(200, { own: [] }),
    reply(202, { session_id: ID, run_id: ID, status: "running" }),
  );
  await server.sessions();
  await server.sendMessage(ID, "얼마 남았어?");
  for (const [, init] of send.mock.calls)
    expect(init).toMatchObject({ headers: { "X-Console": "key-1" }, redirect: "error" });
  expect(send.mock.calls[1]?.[0]).toBe(`/api/v1/sessions/${ID}/messages`);
  expect(send.mock.calls[1]?.[1]).toMatchObject({
    method: "POST",
    body: JSON.stringify({ message: "얼마 남았어?" }),
  });
});

test.each([
  ["login_required", code(401, "login_required"), "login"],
  ["서비스의 401", code(401, "invalid_token"), "login"],
  ["page_outdated", code(403, "page_outdated"), "outdated"],
])("%s면 로그인이 끝난 것이고 그 뒤의 답은 버린다", async (_name, answer, why) => {
  const { server, onEnded } = open(answer, reply(200, { own: [] }));
  expect(await server.sendMessage(ID, "질문")).toEqual({ kind: "ended" });
  expect(onEnded.mock.calls).toEqual([[why, "refused"]]);
  expect(await server.sessions()).toEqual({ kind: "ended" });
  expect(onEnded).toHaveBeenCalledTimes(1);
});

test("조회가 401일 때 답을 기다리던 질문은 받아들여졌는지 모른다", async () => {
  let arrive = (_: Response) => {};
  const slow = new Promise<Response>((resolve) => {
    arrive = resolve;
  });
  const send = vi.fn((path: string) =>
    path.endsWith("/messages") ? slow : Promise.resolve(code(401, "login_required")),
  );
  const onEnded = vi.fn();
  const server = new Server(send, "key-1", onEnded);
  const asked = server.sendMessage(ID, "질문");
  await server.sessions();
  expect(onEnded.mock.calls).toEqual([["login", "unknown"]]);
  arrive(reply(202, { session_id: ID }));
  expect(await asked).toEqual({ kind: "ended" });
});

test.each([
  ["끊김", new Error("끊김")],
  ["504 result_unknown", code(504, "result_unknown")],
  ["503 execution_unknown", code(503, "execution_unknown")],
  ["500 internal_error", code(500, "internal_error")],
  ["모르는 503", code(503, "melted")],
  ["글이 깨진 502", reply(502, "<html>")],
  ["글이 깨진 200", reply(200, "{")],
  ["꼴이 다른 200", reply(200, { ok: true })],
])("바꾸는 요청의 결과를 모른다: %s", async (_name, answer) => {
  const { server, onEnded } = open(answer);
  expect(await server.approve("TRQ-7K2M9QXA")).toEqual({ kind: "unknown" });
  expect(onEnded).not.toHaveBeenCalled();
});

test.each([
  "credentials_unavailable",
  "identity_unavailable",
  "ledger_unavailable",
  "policy_unavailable",
  "record_failed",
  "service_unreachable",
])("바꾸는 요청의 503 %s는 바뀐 것이 없다", async (name) => {
  const { server } = open(code(503, name));
  const answer = await server.reject("TRQ-7K2M9QXA", "사유");
  expect(answer).toEqual({ kind: "problem", status: 503, code: name });
});

test("거절된 까닭을 옮긴다", async () => {
  const { server } = open(code(403, "not_permitted", { reason: "self_approval" }));
  const answer = await server.approve("TRQ-7K2M9QXA");
  expect(answer).toMatchObject({ code: "not_permitted", reason: "self_approval" });
});

test("조회에는 결과를 모르는 것이 없다", async () => {
  const { server } = open(new Error("끊김"), reply(200, { requests: "아님" }), reply(502, "x"));
  expect(await server.sessions()).toMatchObject({ status: 503, code: "service_unreachable" });
  expect(await server.transferRequests()).toMatchObject({ code: "malformed_answer" });
  expect(await server.session(ID)).toMatchObject({ status: 502, code: "HTTP 502" });
});

test("이벤트를 조각으로 받아 넘기고, 이어 읽을 자리를 싣는다", async () => {
  const event = { seq: 3, run_id: "r", type: "run.completed", at: "a", data: { 글: "한글" } };
  const bytes = new TextEncoder().encode(`data: ${JSON.stringify(event)}\n\n`);
  const body = new ReadableStream({
    start(controller) {
      // 한글의 가운데에서도 잘린다.
      for (const byte of bytes) controller.enqueue(new Uint8Array([byte]));
      controller.close();
    },
  });
  const { server, send } = open(
    new Response(body, { headers: { "Content-Type": "text/event-stream; charset=utf-8" } }),
  );
  const seen: unknown[] = [];
  const answer = await server.events(
    ID,
    2,
    new AbortController().signal,
    () => seen.push("open"),
    (events) => seen.push(...events),
  );
  expect(answer.kind).toBe("ok");
  expect(seen).toEqual(["open", event]);
  expect(send.mock.calls[0]?.[1].headers).toMatchObject({
    "Last-Event-ID": "2",
    "X-Console": "key-1",
  });
});

test("로그인한 사람을 묻는다", async () => {
  const me = { user: "fin-kim", page_key: "k" };
  expect(await askMe(async () => reply(200, me))).toEqual(me);
  expect(await askMe(async () => code(401, "login_required"))).toBe("login");
  expect(await askMe(async () => code(503, "identity_unavailable"))).toBe("unavailable");
  expect(await askMe(async () => reply(200, { user: "fin-kim" }))).toBe("unavailable");
  expect(await askMe(() => Promise.reject(new Error("끊김")))).toBe("unavailable");
});
