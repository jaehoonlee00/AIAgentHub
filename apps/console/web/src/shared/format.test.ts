import { expect, test } from "vitest";
import { indentJson, time, won } from "./format";

test("JSON의 줄을 나누되 글자는 바꾸지 않는다", () => {
  const text = '{"a": [1, -5e2, {}], "b":"x, {y}: \\"z\\"", "n":12345678901234567890,"e":[]}';
  const shown = indentJson(text);
  expect(shown.replace(/\n\s*/g, "").replaceAll(": ", ":")).toBe(
    '{"a":[1,-5e2,{}],"b":"x, {y}:\\"z\\"","n":12345678901234567890,"e":[]}',
  );
  expect(shown).toContain('"n": 12345678901234567890');
  expect(shown).toContain('"b": "x, {y}: \\"z\\""');
});

test.each(["고정 문구", "500", "{깨짐", ""])("JSON 객체가 아니면 그대로: %j", (text) => {
  expect(indentJson(text)).toBe(text);
});

test("금액과 시각", () => {
  expect(won(-500000)).toBe("-500,000원");
  expect(time("2027-01-02T00:00:00.000Z")).toMatch(/202[67]\. /);
  expect(time("어제")).toBe("어제");
});
