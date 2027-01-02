import { expect, test } from "vitest";
import { readRoute } from "./route";

const ID = "0b0e3a52-3a0f-4c56-9f0e-2f6f5f1f9a11";

test.each([
  ["/", { screen: "home" }],
  [`/sessions/${ID}`, { screen: "session", id: ID }],
  ["/approvals", { screen: "approvals" }],
  ["/approvals/TRQ-7K2M9QXA", { screen: "approval", id: "TRQ-7K2M9QXA" }],
  ["/transfers/TRQ-7K2M9QXA", { screen: "transfer", id: "TRQ-7K2M9QXA" }],
])("%s", (path, route) => {
  expect(readRoute(path)).toEqual(route);
});

test.each([
  "/sessions",
  `/sessions/${ID.toUpperCase()}`,
  `/sessions/${ID}/events`,
  "/approvals/",
  "/transfers/TRQ-7K2M9QXI",
  "/transfers/TRQ-7K2M9QXA%0A",
  "//approvals",
])("없는 화면: %s", (path) => {
  expect(readRoute(path)).toEqual({ screen: "none" });
});
