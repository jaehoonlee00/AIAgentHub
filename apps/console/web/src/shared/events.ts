import type { Session, SessionEvent } from "./contract";
import type { Problem, Server } from "./server";

/** 이벤트 스트림(SSE)의 글을 이벤트로 나눈다. 조각이 어디서 잘려도 된다. */
export class EventReader {
  #rest = "";
  #data: string[] = [];

  /** 이벤트의 꼴이 계약과 다르면 null이다. */
  push(chunk: string): SessionEvent[] | null {
    const lines = (this.#rest + chunk).split("\n");
    this.#rest = lines.pop() ?? "";
    const events: SessionEvent[] = [];
    for (const raw of lines) {
      const line = raw.endsWith("\r") ? raw.slice(0, -1) : raw;
      if (line.startsWith("data:")) {
        this.#data.push(line.slice(5).replace(/^ /, ""));
      } else if (line === "" && this.#data.length > 0) {
        const event = parse(this.#data.join("\n"));
        this.#data = [];
        if (!event) return null;
        events.push(event);
      }
    }
    return events;
  }
}

function parse(data: string): SessionEvent | null {
  try {
    const event = JSON.parse(data);
    const good =
      Number.isSafeInteger(event?.seq) &&
      typeof event.run_id === "string" &&
      typeof event.type === "string" &&
      typeof event.at === "string" &&
      typeof event.data === "object" &&
      event.data !== null;
    return good ? event : null;
  } catch {
    return null;
  }
}

/** 이미 가진 것에 새로 온 것을 더한다. 같은 seq는 한 번만 둔다. */
export function merge(known: SessionEvent[], arrived: SessionEvent[]): SessionEvent[] {
  const seen = new Set(known.map((event) => event.seq));
  const added = arrived.filter((event) => !seen.has(event.seq) && seen.add(event.seq));
  if (added.length === 0) return known;
  return [...known, ...added].sort((a, b) => a.seq - b.seq);
}

const ENDS = new Set(["run.completed", "run.failed", "run.interrupted"]);

export function endOf(events: SessionEvent[], runId: string): SessionEvent | undefined {
  return events.find((event) => event.run_id === runId && ENDS.has(event.type));
}

export type Trouble = { kind: "reconnecting" } | Problem;

type Following = {
  server: Pick<Server, "session" | "events">;
  id: string;
  signal: AbortSignal;
  /** 지금까지 가진 이벤트 */
  events: () => SessionEvent[];
  onEvents: (events: SessionEvent[]) => void;
  onSession: (session: Session) => void;
  /** 못 읽고 있는 까닭. 다시 이어지면 null */
  onTrouble: (trouble: Trouble | null) => void;
  sleep?: (ms: number, signal: AbortSignal) => Promise<void>;
};

/**
 * 대화의 지금 상태를 읽고, 도는 실행이 있거나 못 받은 이벤트가 있으면 다 받을 때까지 이어 읽는다.
 * 실행의 끝은 상태와 이벤트가 함께 저장되므로, 마지막 실행의 끝 이벤트를 받았으면 빠진 것이 없다.
 */
export async function follow(options: Following): Promise<void> {
  const { server, id, signal, events, onEvents, onSession, onTrouble, sleep = rest } = options;
  let wait = 1000;
  for (let first = true; ; first = false) {
    const session = await server.session(id);
    if (signal.aborted || session.kind === "ended" || session.kind === "unknown") return;
    if (session.kind === "problem") {
      onTrouble(session);
      if (session.status < 500) return;
    } else {
      onSession(session.body);
      const last = session.body.runs.at(-1);
      if (session.body.status !== "running" && (!last || endOf(events(), last.run_id))) {
        onTrouble(null);
        return;
      }
      if (!first) onTrouble({ kind: "reconnecting" });
    }
    if (!first || session.kind === "problem") {
      await sleep(wait, signal);
      if (signal.aborted) return;
      wait = Math.min(wait * 2, 15_000);
    }
    if (session.kind === "problem") continue;
    const stream = await server.events(
      id,
      events().at(-1)?.seq ?? 0,
      signal,
      () => onTrouble(null),
      (arrived) => {
        wait = 1000;
        onEvents(arrived);
      },
    );
    if (signal.aborted || stream.kind === "ended") return;
    if (stream.kind === "problem") {
      onTrouble(stream);
      if (stream.status >= 400 && stream.status < 500) return;
    }
  }
}

function rest(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve) => {
    const timer = setTimeout(resolve, ms);
    signal.addEventListener("abort", () => {
      clearTimeout(timer);
      resolve();
    });
  });
}
