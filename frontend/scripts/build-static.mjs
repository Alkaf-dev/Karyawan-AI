import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";

const nextBin = path.join("node_modules", "next", "dist", "bin", "next");
const result = spawnSync(process.execPath, [nextBin, "build"], {
  stdio: "inherit",
  env: { ...process.env, STATIC_EXPORT: "1" },
});

if ((result.status ?? 1) === 0) {
  const htaccess = path.join("scripts", "cpanel.htaccess");
  if (fs.existsSync(htaccess)) {
    fs.copyFileSync(htaccess, path.join("out", ".htaccess"));
  }
}

process.exit(result.status ?? 1);
