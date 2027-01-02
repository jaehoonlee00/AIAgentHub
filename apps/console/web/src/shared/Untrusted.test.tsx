import { renderToStaticMarkup } from "react-dom/server";
import { expect, test } from "vitest";
import { reveal, Untrusted } from "./Untrusted";

test.each([
  ["<script>alert(1)</script>", "&lt;script&gt;alert(1)&lt;/script&gt;"],
  ['<img src="https://a.invalid/x">', "&lt;img src=&quot;https://a.invalid/x&quot;&gt;"],
  ["[눌러](javascript:alert(1))", "[눌러](javascript:alert(1))"],
  ["https://a.invalid/", "https://a.invalid/"],
])("글자로만 그린다: %s", (text, shown) => {
  expect(renderToStaticMarkup(<Untrusted text={text} />)).toBe(
    `<bdi dir="ltr" class="untrusted">${shown}</bdi>`,
  );
});

test.each([
  ["\u202e000,005\u202c원", "\\u202e000,005\\u202c원"],
  ["가\u200b나\ufeff\u00ad", "가\\u200b나\\ufeff\\u00ad"],
  ["가\u2028나\u2029", "가\\u2028나\\u2029"],
  ["\u0000\u001b[31m\u007f\u0085\r", "\\u0000\\u001b[31m\\u007f\\u0085\\u000d"],
  ["\u{e0041}", "\\u{e0041}"],
  ["첫 줄\n\t둘째 줄 500,000원", "첫 줄\n\t둘째 줄 500,000원"],
])("보이지 않는 글자를 푼다: %j", (text, shown) => {
  expect(reveal(text)).toBe(shown);
});
