/** Compiles the app into dist/ and puts the welcome screen's files beside it. */
import { execFileSync } from "node:child_process";
import { cpSync, rmSync } from "node:fs";
import { join } from "node:path";

const root = join(import.meta.dirname, ".."), dist = join(root, "dist"), brand = join(root, "..", "oma-console", "public");
rmSync(dist, { recursive: true, force: true });
execFileSync(process.execPath, [join(root, "node_modules", "typescript", "bin", "tsc"), "-p", join(root, "tsconfig.build.json")], { stdio: "inherit" });
cpSync(join(root, "app", "welcome"), join(dist, "welcome"), { recursive: true });
cpSync(join(brand, "fonts", "figtree-latin.woff2"), join(dist, "welcome", "figtree-latin.woff2"));
cpSync(join(brand, "orca-mascot.webp"), join(dist, "welcome", "orca-mascot.webp"));
