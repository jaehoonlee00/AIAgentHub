import { type FormEvent, useId, useState } from "react";
import { StateView } from "../shared/StateView";
import { QUESTION_RULE, questionFits, type State } from "../shared/states";

/** 질문을 적는 칸. 비우는 것은 부른 쪽이 받아들여진 것을 안 뒤에 한다. 그 전에는 적은 글이 남아 보낸 것처럼 보이지 않는다. */
export function Ask({
  label,
  text,
  onText,
  locked,
  onAsk,
}: {
  label: string;
  text: string;
  onText: (text: string) => void;
  /** 지금 보낼 수 없는 까닭. 보낼 수 있으면 null */
  locked: string | null;
  onAsk: (message: string) => Promise<void>;
}) {
  const [sending, setSending] = useState(false);
  const [wrong, setWrong] = useState<State | null>(null);
  const id = useId();

  const ask = async (event: FormEvent) => {
    event.preventDefault();
    if (locked !== null || sending) return;
    if (!questionFits(text)) {
      setWrong({ label: "고칠 것", text: QUESTION_RULE, tone: "blocked" });
      return;
    }
    setWrong(null);
    setSending(true);
    await onAsk(text);
    setSending(false);
  };

  return (
    <form onSubmit={ask}>
      <label htmlFor={id}>{label}</label>
      <textarea
        id={id}
        rows={3}
        value={text}
        readOnly={sending}
        onChange={(event) => onText(event.target.value)}
      />
      {wrong && <StateView state={wrong} />}
      <button type="submit" disabled={locked !== null || sending}>
        {sending ? "보내는 중" : "보내기"}
      </button>
      {locked !== null && <span className="why"> {locked}</span>}
    </form>
  );
}
