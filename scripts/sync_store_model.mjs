import { readFile, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";

const source = fileURLToPath(new URL("../shared/store-model/store-model.js", import.meta.url));
const target = fileURLToPath(new URL("../wxapp/utils/store-model.js", import.meta.url));
const expected = await readFile(source);

if (process.argv.includes("--check")) {
  const actual = await readFile(target);
  if (!actual.equals(expected)) {
    throw new Error("wxapp/utils/store-model.js 与共享源码不一致；运行 node scripts/sync_store_model.mjs");
  }
  process.stdout.write("门店模型副本一致\n");
} else {
  await writeFile(target, expected);
  process.stdout.write("已同步门店模型到微信小程序\n");
}
