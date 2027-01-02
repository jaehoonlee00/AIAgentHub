// package-lock.json의 모든 패키지를 라이선스마다 모은다. 플랫폼마다 다른 실행 파일의 패키지도 모두 센다.
//   node docs/spikes/console-min/materials/licenses.cjs
const { packages } = require("./package-lock.json");
const found = {};
for (const [path, entry] of Object.entries(packages)) {
  if (!path) continue;
  const key = `${entry.dev ? "만들 때만" : "실려 나감"} | ${entry.license ?? "없음"}`;
  (found[key] ??= new Set()).add(`${path.replace(/.*node_modules\//, "")}@${entry.version}`);
}
for (const key of Object.keys(found).sort()) console.log(`${key} | ${found[key].size} | ${[...found[key]].join(", ")}`);
