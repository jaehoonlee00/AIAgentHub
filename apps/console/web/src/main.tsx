import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { Login } from "./shared/login";
import "./style.css";

const root = document.getElementById("root");
if (!root) throw new Error("index.html에 root가 없다");

const tabs = new BroadcastChannel("console");
const login = new Login({
  fetch: (path, init) => fetch(path, init),
  path: () => window.location.pathname,
  goTo: (address) => window.location.replace(address),
  tellTabs: () => tabs.postMessage("logout"),
});
tabs.addEventListener("message", () => login.toldByTab());
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible") login.check();
});
window.addEventListener("pageshow", (event) => {
  if (event.persisted) login.start();
});
login.start();

createRoot(root).render(
  <StrictMode>
    <App login={login} />
  </StrictMode>,
);
