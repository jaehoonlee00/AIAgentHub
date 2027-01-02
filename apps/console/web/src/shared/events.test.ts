import { expect, test, vi } from "vitest";
import type { Session, SessionEvent } from "./contract";
import { EventReader, follow, merge, type Trouble } from "./events";
import type { Answer, Server } from "./server";

const event = (seq: number, type = "tool.started", run_id = "r1"): SessionEvent => ({
  seq,
  run_id,
  type,
  at: "2027-01-02T00:00:00.000Z",
  data: {},
});
const line = (each: SessionEvent) =>
  `id: ${each.seq}\nevent: ${each.type}\ndata: ${JSON.stringify(each)}\n\n`;
const ok = <T>(body: T): Answer<T> => ({ kind: "ok", body });
const session = (status: string) => ok({ status, runs: [{ run_id: "r1" }] } as unknown as Session);

test("조각이 어디서 잘려도 같은 이벤트를 읽는다", () => {
  const text = `: keep-alive\n\n${line(event(1))}${line(event(2)).replaceAll("\n", "\r\n")}`;
  for (let cut = 0; cut <= text.length; cut += 1) {
    const reader = new EventReader();
    const read = [reader.push(text.slice(0, cut)), reader.push(text.slice(cut))].flat();
    expect(read).toEqual([event(1), event(2)]);
  }
});

test("다 오지 않은 이벤트는 주지 않고 꼴이 틀린 것은 알린다", () => {
  expect(new EventReader().push(line(event(1)).slice(0, -1))).toEqual([]);
  expect(new EventReader().push('data: {"seq":"1"}\n\n')).toBeNull();
  expect(new EventReader().push("data: {\n\n")).toBeNull();
});

test("같은 seq는 한 번만 둔다", () => {
  const known = [event(1), event(2)];
  expect(merge(known, [event(2), event(3), event(3)]).map((each) => each.seq)).toEqual([1, 2, 3]);
  expect(merge(known, [event(1)])).toBe(known);
});

/** 세션의 답과 스트림을 차례로 주는 서버. 스트림은 after보다 뒤의 것만 준다. */
async function run(
  sessions: Answer<Session>[],
  streams: (SessionEvent[] | Answer<null>)[],
  known: SessionEvent[] = [],
) {
  let events = known;
  const asked: number[] = [];
  const waits: number[] = [];
  const troubles: (Trouble | null)[] = [];
  const server = {
    session: vi.fn(async () => sessions.shift() ?? { kind: "ended" }),
    events: async (_id, after, _signal, onOpen, onEvents) => {
      asked.push(after);
      const stream = streams.shift() ?? [];
      if (!Array.isArray(stream)) return stream;
      onOpen();
      if (stream.length > 0) onEvents(stream);
      return { kind: "ok", body: null };
    },
  } as Pick<Server, "session" | "events">;
  await follow({
    server,
    id: "s",
    signal: new AbortController().signal,
    events: () => events,
    onEvents: (arrived) => {
      events = merge(events, arrived);
    },
    onSession: () => {},
    onTrouble: (trouble) => troubles.push(trouble),
    sleep: async (ms) => {
      waits.push(ms);
    },
  });
  return { seqs: events.map((each) => each.seq), asked, waits, troubles, server };
}

test("끊기면 받은 것 뒤부터 이어 읽어 빠지거나 겹치지 않는다", async () => {
  const end = event(4, "run.completed");
  const result = await run(
    [session("running"), session("running"), session("completed")],
    [
      [event(1), event(2)],
      [event(2), event(3), end],
    ],
  );
  expect(result.seqs).toEqual([1, 2, 3, 4]);
  expect(result.asked).toEqual([0, 2]);
  expect(result.troubles.at(-1)).toBeNull();
});

test("끊긴 사이에 실행이 끝났으면 남은 것을 마저 읽는다", async () => {
  const result = await run(
    [session("running"), session("completed"), session("completed")],
    [[event(1)], [event(2), event(3, "run.completed")]],
  );
  expect(result.seqs).toEqual([1, 2, 3]);
});

test("다 받은 대화는 스트림을 열지 않는다", async () => {
  const result = await run([session("completed")], [], [event(1, "run.completed")]);
  expect(result.asked).toEqual([]);
});

test("계속 못 이으면 기다리는 시간을 늘리고 15초를 넘지 않는다. 이벤트가 오면 되돌린다", async () => {
  const quiet = await run(Array(8).fill(session("running")), []);
  expect(quiet.waits).toEqual([1000, 2000, 4000, 8000, 15000, 15000, 15000]);
  const lively = await run(Array(4).fill(session("running")), [[], [], [event(1)]]);
  expect(lively.waits).toEqual([1000, 2000, 1000]);
});

test("조회가 503이면 다시 하고 404면 멈춘다", async () => {
  const down = { kind: "problem", status: 503, code: "service_unreachable" } as const;
  const gone = { kind: "problem", status: 404, code: "session_not_found" } as const;
  const result = await run([down, gone, session("running")], []);
  expect(result.troubles).toEqual([down, gone]);
  expect(result.server.session).toHaveBeenCalledTimes(2);
});
