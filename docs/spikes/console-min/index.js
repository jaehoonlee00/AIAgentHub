// 버릴 코드. 쿠키로 부르고, 이벤트 스트림을 fetch로 읽는다. drive.cjs가 window.spike를 부른다.

// 이벤트마다 부른다. 끊기면 마지막 번호를 돌려준다.
export async function events(url, after, headers, seen, signal) {
  let last = after;
  const sent = after ? { ...headers, "Last-Event-ID": String(after) } : headers;
  const answer = await fetch(url, { headers: sent, signal });
  if (!answer.ok) throw new Error(`HTTP ${answer.status}`);
  const reader = answer.body.pipeThrough(new TextDecoderStream()).getReader();
  let rest = "";
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      const blocks = (rest + value).split("\n\n");
      rest = blocks.pop();
      for (const block of blocks) {
        const data = block.split("\n").find((line) => line.startsWith("data: "));
        if (!data) continue; // : keep-alive
        const event = JSON.parse(data.slice(6));
        last = event.seq;
        seen({ seq: event.seq, type: event.type, at: event.at, came: Date.now() });
      }
    }
  } catch (error) {
    if (error.name !== "AbortError") throw error;
  }
  return last;
}

export async function call(method, url, body, headers) {
  const sent = { "Content-Type": "application/json", ...headers };
  const answer = await fetch(url, { method, headers: sent, body: body && JSON.stringify(body) });
  return { status: answer.status, body: await answer.json().catch(() => null) };
}

window.spike = { events, call };
