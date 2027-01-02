import { renderToStaticMarkup } from "react-dom/server";
import { expect, test } from "vitest";
import { App } from "./App";

test("빈 화면에 이름이 보인다", () => {
  expect(renderToStaticMarkup(<App />)).toContain("<h1>AIAgentHub 콘솔</h1>");
});
