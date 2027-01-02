import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";
import { licenses } from "./licenses.ts";

// 만든 파일의 꼴은 contracts/console/README.md의 "화면의 파일"이 정한다. 검사는 scripts/check_console_web.py가 한다.
export default defineConfig({
  plugins: [react(), licenses()],
  build: {
    // CSP가 data: 주소를 막는다. 작은 파일도 글 안에 넣지 않는다.
    assetsInlineLimit: 0,
    modulePreload: { polyfill: false },
  },
  test: { include: ["src/**/*.test.{ts,tsx}"] },
});
