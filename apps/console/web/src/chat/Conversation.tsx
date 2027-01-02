import { useEffect, useState } from "react";
import type { RunAccepted, Session } from "../shared/contract";
import { Link } from "../shared/Link";
import { useOpen } from "../shared/open";
import { StateLabel, StateView } from "../shared/StateView";
import type { Answer } from "../shared/server";
import {
  askProblem,
  canResume,
  RESUMED_BY_OPERATOR,
  RUN_STILL_UNKNOWN,
  RUN_UNKNOWN,
  readProblem,
  runState,
  type State,
} from "../shared/states";
import { Untrusted } from "../shared/Untrusted";
import { Ask } from "./Ask";
import { RunSteps } from "./RunSteps";
import { timeline } from "./timeline";
import { useConversation } from "./useConversation";

/** 답을 받지 못한 요청이 그사이 실행을 만들었는지. 앞에 알던 실행에 없고 보낸 것과 같은 실행을 찾는다. */
export function startedSince(
  known: Session,
  now: Session,
  user: string,
  message: string | null,
): boolean {
  const before = new Set(known.runs.map((run) => run.run_id));
  return now.runs.some(
    (run) =>
      !before.has(run.run_id) &&
      run.requested_by === user &&
      (message === null
        ? run.resumes_run_id !== null
        : run.resumes_run_id === null && run.message === message),
  );
}

/** 보냈고 그 실행을 아직 보지 못한 요청. known은 보낼 때의 대화, accepted는 받아들였다는 답을 받았는지,
 * read는 답이 온 뒤에 시작한 조회로 대화를 읽었는지다. 보내기 전에 시작한 조회는 늦게 와도 세지 않는다. */
type Pending = { known: Session; message: string | null; accepted: boolean; read: boolean };

export function Conversation({ id }: { id: string }) {
  const { user, server } = useOpen();
  const { session, events, trouble, refresh } = useConversation(id);
  const [notice, setNotice] = useState<State | null>(null);
  const [busy, setBusy] = useState(false);
  const [text, setText] = useState("");
  const [pending, setPending] = useState<Pending | null>(null);

  const seen =
    pending !== null &&
    session !== null &&
    startedSince(pending.known, session, user, pending.message);
  // 언제 읽은 것이든 보낸 것의 실행이 보이면 받아들여진 것이다. 그때 적은 글을 비운다.
  useEffect(() => {
    if (!seen || !pending) return;
    setText((now) => (now === pending.message ? "" : now));
    setPending(null);
  }, [seen, pending]);

  /** 앞의 조회를 끊고 새로 읽는다. */
  const readAgain = async () => {
    if (await refresh()) setPending((now) => now && { ...now, read: true });
  };

  /** 질문이나 재개(message가 null)를 보내고 대화를 다시 읽는다. */
  const start = async (send: () => Promise<Answer<RunAccepted>>, message: string | null) => {
    if (!session) return;
    setBusy(true);
    setNotice(null);
    setPending(null);
    const answer = await send();
    if (answer.kind === "ended") return;
    if (answer.kind === "problem") setNotice(askProblem(answer));
    else setPending({ known: session, message, accepted: answer.kind === "ok", read: false });
    if (answer.kind === "ok" && message !== null) setText("");
    await readAgain();
    setBusy(false);
  };

  if (!session) {
    if (trouble?.kind !== "problem") return <p role="status">대화를 읽는 중입니다.</p>;
    return (
      <StateView state={readProblem(trouble, "session")}>
        <Link to="/">대화 목록으로</Link>
      </StateView>
    );
  }

  const views = timeline(session.runs, events);
  const last = views.at(-1);
  const status = last?.status ?? session.status;
  const waiting = seen ? null : pending;
  // 결과를 모르는 요청이 있으면 대화를 다시 읽을 때까지 보내지 않는다.
  const unsure = waiting !== null && !waiting.read;
  const mine = session.created_by === user;
  const locked =
    status === "completed"
      ? null
      : canResume(status)
        ? "먼저 재개해야 질문할 수 있습니다."
        : "답이 끝난 뒤에 질문할 수 있습니다.";

  return (
    <>
      <h1>
        대화 <StateLabel state={runState(status)} />
      </h1>
      {!mine && (
        <p>
          이 대화를 만든 사람: <Untrusted text={session.created_by} />
        </p>
      )}
      {views.map((view) => (
        <RunSteps key={view.id} view={view} />
      ))}
      {trouble?.kind === "reconnecting" && (
        <p role="status">연결이 끊겨 이어서 읽는 중입니다. 답은 계속 진행되고 있을 수 있습니다.</p>
      )}
      {trouble?.kind === "problem" && <StateView state={readProblem(trouble, "session")} />}
      {notice && <StateView state={notice} />}
      {waiting && !waiting.accepted && !busy && (
        <StateView state={unsure ? RUN_UNKNOWN : RUN_STILL_UNKNOWN} />
      )}
      {canResume(status) && (
        <p>
          <button
            type="button"
            disabled={busy || unsure}
            onClick={() => start(() => server.resumeSession(id), null)}
          >
            재개
          </button>
          {!mine && <span className="why"> {RESUMED_BY_OPERATOR}</span>}
        </p>
      )}
      <p>
        <button
          type="button"
          disabled={busy}
          onClick={() => {
            setNotice(null);
            readAgain();
          }}
        >
          대화 다시 읽기
        </button>
      </p>
      {mine && (
        <Ask
          label="이어서 질문하기"
          text={text}
          onText={setText}
          locked={
            unsure
              ? "대화를 다시 읽은 뒤에 보낼 수 있습니다."
              : busy
                ? "기다리는 중입니다."
                : locked
          }
          onAsk={(message) => start(() => server.sendMessage(id, message), message)}
        />
      )}
    </>
  );
}
