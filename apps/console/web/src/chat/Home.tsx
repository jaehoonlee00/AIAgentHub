import { useState } from "react";
import type { SessionSummary } from "../shared/contract";
import { time } from "../shared/format";
import { Link } from "../shared/Link";
import { useOpen, useReading } from "../shared/open";
import { isSessionId, navigate } from "../shared/route";
import { StateLabel, StateView } from "../shared/StateView";
import { askProblem, readProblem, runState, type State } from "../shared/states";
import { Untrusted } from "../shared/Untrusted";
import { Ask } from "./Ask";

const CREATED_UNKNOWN: State = {
  label: "결과를 모름",
  text: "대화가 만들어졌는지 아직 모릅니다. 다시 보내지 말고 아래의 목록을 다시 읽어 확인해 주세요.",
  tone: "unsure",
};

/** 새 대화와 대화의 목록 */
export function Home() {
  const { server } = useOpen();
  const { body, problem, loading, reload } = useReading(server.sessions);
  const [notice, setNotice] = useState<State | null>(null);
  // 결과를 모르는 질문이 있으면 목록을 다시 읽을 때까지 보내지 않는다.
  const [unsure, setUnsure] = useState(false);

  const readAgain = async () => {
    if (await reload()) setUnsure(false);
  };

  const create = async (message: string) => {
    setNotice(null);
    const answer = await server.createSession(message);
    if (answer.kind === "ok" && isSessionId(answer.body.session_id)) {
      navigate(`/sessions/${answer.body.session_id}`);
      return true;
    }
    if (answer.kind === "problem") {
      setNotice(askProblem(answer));
    } else if (answer.kind !== "ended") {
      setNotice(CREATED_UNKNOWN);
      setUnsure(true);
      await readAgain();
    }
    return false;
  };

  return (
    <>
      <h1>대화</h1>
      <Ask
        label="새 대화"
        locked={unsure ? "목록을 다시 읽은 뒤에 보낼 수 있습니다." : null}
        onAsk={create}
      />
      {notice && <StateView state={notice} />}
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
              {time(session.last_run_at)}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}
