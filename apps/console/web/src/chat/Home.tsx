import { useEffect, useRef, useState } from "react";
import type { SessionList, SessionSummary } from "../shared/contract";
import { Link } from "../shared/Link";
import { useOpen, useReading } from "../shared/open";
import { isSessionId, navigate } from "../shared/route";
import { StateLabel, StateView } from "../shared/StateView";
import { askProblem, readProblem, runState, type State } from "../shared/states";
import { Time } from "../shared/Time";
import { Untrusted } from "../shared/Untrusted";
import { Ask } from "./Ask";

const CREATED_UNKNOWN: State = {
  label: "결과를 모름",
  text: "대화가 만들어졌는지 아직 모릅니다. 다시 보내지 말고 아래의 목록을 다시 읽어 확인해 주세요.",
  tone: "unsure",
};

const CREATED: State = {
  label: "대화가 만들어짐",
  text: "보낸 질문으로 만들어진 대화가 아래의 목록에 있습니다.",
  tone: "good",
};

/** 만들어졌는지 모르는 대화. known은 보낼 때의 목록, read는 답이 온 뒤에 시작한 조회로 목록을 읽었는지다. */
type Pending = { known: SessionList | null; message: string; read: boolean };

/** 질문에서 대화의 이름을 만드는 규칙. contracts/api/openapi.yaml의 title과 같다. */
function titleOf(message: string): string {
  return [...message.replace(/[\s\p{Cc}]+/gu, " ").trim()].slice(0, 80).join("");
}

/** 보낼 때의 목록에 없던 대화 가운데 그 질문의 이름을 가진 것이 있는지 */
export function createdSince(
  { known, message }: Omit<Pending, "read">,
  now: SessionSummary[],
): boolean {
  if (!known) return false;
  const before = new Set(known.own.map((session) => session.session_id));
  const name = titleOf(message);
  return now.some(
    ({ session_id, title }) => name !== "" && title === name && !before.has(session_id),
  );
}

/** 새 대화와 대화의 목록 */
export function Home() {
  const { server } = useOpen();
  const { body, problem, loading, reload } = useReading(server.sessions);
  const [notice, setNotice] = useState<State | null>(null);
  const [text, setText] = useState("");
  const [pending, setPending] = useState<Pending | null>(null);
  const here = useRef(false);
  useEffect(() => {
    here.current = true;
    return () => {
      here.current = false;
    };
  }, []);

  // 결과를 모르던 질문의 대화가 목록에 보이면 받아들여진 것이다. 그때 적은 글을 비운다.
  const seen = pending !== null && body !== null && createdSince(pending, body.own);
  useEffect(() => {
    if (!seen || !pending) return;
    setText((now) => (now === pending.message ? "" : now));
    setPending(null);
    setNotice(CREATED);
  }, [seen, pending]);
  // 목록을 다시 읽을 때까지 보내지 않는다.
  const unsure = pending !== null && !pending.read;

  /** 앞의 조회를 버리고 새로 읽는다. */
  const readAgain = async () => {
    if (await reload()) setPending((now) => now && { ...now, read: true });
  };

  const create = async (message: string) => {
    setNotice(null);
    setPending(null);
    const answer = await server.createSession(message);
    // 기다리는 사이 다른 화면으로 갔으면 그 화면을 빼앗지 않는다. 대화는 목록에 있다.
    if (!here.current || answer.kind === "ended") return;
    if (answer.kind === "ok" && isSessionId(answer.body.session_id)) {
      navigate(`/sessions/${answer.body.session_id}`);
    } else if (answer.kind === "problem") {
      setNotice(askProblem(answer));
    } else {
      setPending({ known: body, message, read: false });
      await readAgain();
    }
  };

  return (
    <>
      <h1>대화</h1>
      <Ask
        label="새 대화"
        text={text}
        onText={setText}
        locked={unsure ? "목록을 다시 읽은 뒤에 보낼 수 있습니다." : null}
        onAsk={create}
      />
      {notice && <StateView state={notice} />}
      {pending && !seen && <StateView state={CREATED_UNKNOWN} />}
      <p>
        <button type="button" disabled={loading} onClick={readAgain}>
          목록 다시 읽기
        </button>
      </p>
      {problem && <StateView state={readProblem(problem, "sessions")} />}
      {body && <Sessions title="내 대화" sessions={body.own} empty="아직 대화가 없습니다." />}
      {body?.others && (
        <Sessions
          title="다른 사람의 중단된 대화"
          sessions={body.others}
          empty="중단되거나 실패한 대화가 없습니다."
          withOwner
        />
      )}
    </>
  );
}

function Sessions({
  title,
  sessions,
  empty,
  withOwner = false,
}: {
  title: string;
  sessions: SessionSummary[];
  empty: string;
  withOwner?: boolean;
}) {
  return (
    <section>
      <h2>{title}</h2>
      {sessions.length === 0 && <p>{empty}</p>}
      <ul className="sessions">
        {sessions.map((session) => (
          <li key={session.session_id}>
            {isSessionId(session.session_id) && (
              <Link to={`/sessions/${session.session_id}`}>
                <Untrusted text={session.title || "(제목 없음)"} />
              </Link>
            )}{" "}
            <StateLabel state={runState(session.status)} />
            <span className="when">
              {withOwner && (
                <>
                  <Untrusted text={session.created_by} />,{" "}
                </>
              )}
              <Time at={session.last_run_at} />
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}
