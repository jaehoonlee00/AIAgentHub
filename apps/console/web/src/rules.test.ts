import { expect, test } from "vitest";

// 믿지 않는 글이 HTML이 되거나 내용이 브라우저에 남는 길. 린트는 dangerouslySetInnerHTML만 잡는다.
const FORBIDDEN =
  /dangerouslySetInnerHTML|innerHTML|outerHTML|insertAdjacentHTML|setHTML|parseHTML|DOMParser|createContextualFragment|srcdoc|document\.write|\beval\b|new Function|localStorage|sessionStorage|indexedDB|document\.cookie|window\.open|\bcaches\b/i;

const sources = import.meta.glob<string>(["/src/**/*.{ts,tsx}", "!/src/rules.test.ts"], {
  query: "?raw",
  import: "default",
  eager: true,
});

test("글을 HTML로 넣거나 브라우저의 저장소를 쓰는 코드가 없다", () => {
  expect(Object.keys(sources)).toContain("/src/shared/Untrusted.tsx");
  const found = Object.entries(sources).flatMap(([path, source]) =>
    source
      .split("\n")
      .flatMap((line, at) => (FORBIDDEN.test(line) ? [`${path}:${at + 1}: ${line.trim()}`] : [])),
  );
  expect(found).toEqual([]);
});

test.each([
  "node.innerHTML = text",
  'node["outerHTML"] = text',
  "<p dangerouslySetInnerHTML={{ __html: text }} />",
  "node.insertAdjacentHTML('beforeend', text)",
  "localStorage.setItem('a', text)",
  "document.cookie = text",
])("막는 꼴: %s", (line) => {
  expect(FORBIDDEN.test(line)).toBe(true);
});
