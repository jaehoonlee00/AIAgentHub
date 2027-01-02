import { indentJson } from "../shared/format";
import { StateLabel, StateView } from "../shared/StateView";
import { runState, toolState, unknownState } from "../shared/states";
import { Time } from "../shared/Time";
import { Untrusted } from "../shared/Untrusted";
import { TransferCard, transferState } from "./TransferCard";
import { type Call, type RunView, transferOf } from "./timeline";

/** 실행 하나. 질문, 도구 호출, 답이 일어난 차례대로 나온다. */
export function RunSteps({ view }: { view: RunView }) {
  const { run, question, steps } = view;
  const state = runState(view.status, view.errorCode);
  return (
    <article>
      {question !== undefined ? (
        <div className="question">
          <h2>질문</h2>
          <Untrusted text={question} block />
        </div>
      ) : (
        <h2>
          이어서 한 실행
          {run && (
            <>
              {" "}
              (재개한 사람: <Untrusted text={run.requested_by} />)
            </>
          )}
        </h2>
      )}
      {run && (
        <p className="when">
          <Time at={run.started_at} /> 시작
        </p>
      )}
      {steps.map((step) => {
        switch (step.kind) {
          case "call":
            return <CallView key={step.seq} call={step.call} view={view} />;
          case "answer":
            return (
              <div key={step.seq} className="answer">
                <h2>답</h2>
                <Untrusted text={step.text} block />
              </div>
            );
          case "unknown":
            return <StateView key={step.seq} state={unknownState(step.type)} />;
        }
        return null;
      })}
      <StateView state={state} />
    </article>
  );
}

function CallView({ call, view }: { call: Call; view: RunView }) {
  const transfer = transferOf(call);
  const state =
    transfer === undefined
      ? toolState(call, { ...view.run, status: view.status })
      : transferState(transfer);
  return (
    <div className="call">
      <details>
        <summary>
          도구 <Untrusted text={call.tool} /> <StateLabel state={state} />
        </summary>
        <h3>입력</h3>
        <Untrusted text={JSON.stringify(call.arguments, null, 2) ?? "받지 못함"} block />
        <h3>결과</h3>
        <Untrusted text={call.result === undefined ? "아직 없음" : indentJson(call.result)} block />
      </details>
      {transfer ? (
        <TransferCard transfer={transfer} />
      ) : (
        state.text && <p className="why">{state.text}</p>
      )}
    </div>
  );
}
