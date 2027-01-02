import { existsSync, readdirSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import type { Plugin } from "vite";

/** 화면에 실려 나가는 꾸러미의 고지문을 assets/에 함께 낸다. 고지문이 없는 꾸러미가 들면 만들기가 실패한다. */
export function licenses(): Plugin {
  return {
    name: "licenses",
    apply: "build",
    generateBundle(_, bundle) {
      const notices = new Map<string, string>();
      for (const output of Object.values(bundle)) {
        if (output.type !== "chunk") continue;
        for (const id of output.moduleIds) {
          const root = packageRoot(id);
          if (!root || notices.has(root)) continue;
          const { name, version, license } = JSON.parse(
            readFileSync(join(root, "package.json"), "utf-8"),
          );
          const file = readdirSync(root).find((entry) => /^licen[cs]e(\.|$)/i.test(entry));
          if (!file) this.error(`${name}에 고지문이 없다`);
          const text = readFileSync(join(root, file), "utf-8").trim();
          notices.set(root, `${name} ${version} (${license})\n\n${text}\n`);
        }
      }
      this.emitFile({
        type: "asset",
        name: "licenses.txt",
        source: [...notices.values()].sort().join(`\n${"-".repeat(72)}\n\n`),
      });
    },
  };
}

/** node_modules 안의 파일이면 그 꾸러미의 디렉터리. 이름이 없는 package.json(형식만 적은 것)은 지나친다. */
function packageRoot(id: string): string | undefined {
  const path = id.replace(/^\0/, "").replace(/\?.*$/, "");
  if (!path.includes("/node_modules/")) return undefined;
  for (let at = dirname(path); at.includes("/node_modules/"); at = dirname(at)) {
    const manifest = join(at, "package.json");
    if (existsSync(manifest) && JSON.parse(readFileSync(manifest, "utf-8")).name) return at;
  }
  throw new Error(`꾸러미를 찾지 못했다: ${path}`);
}
