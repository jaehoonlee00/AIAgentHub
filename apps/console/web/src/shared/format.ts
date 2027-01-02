const TIME = new Intl.DateTimeFormat("ko-KR", {
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hourCycle: "h23",
});

/** 이 컴퓨터의 시간대로 적는다. 시각이 아니면 온 글을 그대로 준다. 그릴 때는 Time을 쓴다. */
export function time(at: string): string {
  const date = new Date(at);
  return Number.isNaN(date.getTime()) ? at : TIME.format(date);
}

export function won(amount: number): string {
  return `${amount.toLocaleString("ko-KR")}원`;
}

/** JSON이면 줄을 나누고 들여쓴다. 빈칸 말고는 한 글자도 바꾸지 않는다(큰 수도 그대로다). */
export function indentJson(text: string): string {
  try {
    const value = JSON.parse(text);
    if (typeof value !== "object" || value === null) return text;
  } catch {
    return text;
  }
  const tokens = text.match(/"(?:[^"\\]|\\.)*"|[{}[\],:]|[^\s"{}[\],:]+/g) ?? [];
  let depth = 0;
  let out = "";
  tokens.forEach((token, index) => {
    const next = tokens[index + 1] ?? "";
    if (token === "{" || token === "[") {
      if (next === "}" || next === "]") {
        out += token;
      } else {
        depth += 1;
        out += `${token}\n${"  ".repeat(depth)}`;
      }
    } else if (token === "}" || token === "]") {
      const before = tokens[index - 1];
      if (before !== "{" && before !== "[") {
        depth -= 1;
        out += `\n${"  ".repeat(depth)}`;
      }
      out += token;
    } else if (token === ",") {
      out += `,\n${"  ".repeat(depth)}`;
    } else {
      out += token === ":" ? ": " : token;
    }
  });
  return out;
}
