// 버릴 코드. 토큰 둘을 이 모듈의 변수에만 둔다. 새로고침하면 사라지고, 로그인이 살아 있으면 조용히 다시 받는다.
import { call, events } from "/index.js";

const ISSUER = `http://127.0.0.1:${new URLSearchParams(location.search).get("kc") ?? sessionStorage.kc}/realms/aiagenthub`;
const CLIENTS = { api: "aiagenthub-chat", desk: "aiagenthub-desk" };
const BACK = `${location.origin}/browser`;
const held = {};

const base64url = (bytes) =>
  btoa(String.fromCharCode(...new Uint8Array(bytes))).replace(/[+]/g, "-").replace(/[/]/g, "_").replace(/=+$/, "");

async function go(name, prompt) {
  const verifier = base64url(crypto.getRandomValues(new Uint8Array(48)));
  const state = base64url(crypto.getRandomValues(new Uint8Array(24)));
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier));
  // 페이지를 옮기면 메모리가 비므로 verifier와 먼저 받은 토큰을 잠깐 sessionStorage에 맡겨야 한다.
  sessionStorage.flow = JSON.stringify({ name, verifier, state, held });
  const query = new URLSearchParams({
    response_type: "code", client_id: CLIENTS[name], redirect_uri: BACK, scope: "openid",
    state, code_challenge_method: "S256", code_challenge: base64url(digest), ...(prompt && { prompt }),
  });
  location.assign(`${ISSUER}/protocol/openid-connect/auth?${query}`);
}

async function token(name, form) {
  const body = new URLSearchParams({ client_id: CLIENTS[name], ...form });
  const answer = await fetch(`${ISSUER}/protocol/openid-connect/token`, { method: "POST", body });
  if (!answer.ok) throw new Error(`token ${answer.status}`);
  held[name] = await answer.json();
}

const query = new URLSearchParams(location.search);
if (query.get("kc")) sessionStorage.kc = query.get("kc");
if (query.get("code")) {
  const flow = JSON.parse(sessionStorage.flow);
  sessionStorage.removeItem("flow");
  history.replaceState(null, "", "/browser");
  if (flow.state !== query.get("state")) throw new Error("state");
  Object.assign(held, flow.held);
  const code = query.get("code");
  await token(flow.name, { grant_type: "authorization_code", code, redirect_uri: BACK, code_verifier: flow.verifier });
  if (!held.desk) await go("desk", "none");
  else document.querySelector("#out").textContent = "ready";
}
const bearer = (name) => ({ Authorization: `Bearer ${held[name].access_token}` });
window.spike = {
  login: () => go("api"),
  refresh: (name) => token(name, { grant_type: "refresh_token", refresh_token: held[name].refresh_token }),
  call: (name, method, url, body) => call(method, url, body, bearer(name)),
  events: (url, after, seen) => events(url, after, bearer("api"), seen),
  // 이 페이지에서 도는 어떤 스크립트든 이만큼은 가져갈 수 있다는 것을 보이는 값이다. 토큰은 내지 않는다.
  held: () => Object.fromEntries(Object.entries(held).map(([k, v]) => [k, Object.keys(v)])),
};
