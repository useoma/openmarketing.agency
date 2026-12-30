/**
 * Puts what the app runs into resources/: the Console built from oma-console/, the agent archive that
 * oma/build-native-agent.sh makes, and the agent setup script the CLI uses.
 *
 *   npm run collect                        the Console and the setup script
 *   npm run collect -- <agent .tar.gz>     the agent too
 */
import { execFileSync } from "node:child_process";
import { cpSync, existsSync, mkdirSync, renameSync, rmSync } from "node:fs";
import { join, resolve } from "node:path";

const root = join(import.meta.dirname, ".."), repo = join(root, ".."), resources = join(root, "resources");
const source = join(repo, "oma-console"), target = join(resources, "console");
const archive = process.argv[2];
mkdirSync(resources, { recursive: true });

// The same files oma-console/Dockerfile copies into its image.
const run = (command: string, ...args: string[]) =>
  execFileSync(command, args, { cwd: source, stdio: "inherit", env: { ...process.env, NEXT_TELEMETRY_DISABLED: "1" } });
if (!existsSync(join(source, "node_modules"))) run("npm", "ci", "--no-audit", "--no-fund");
run("npm", "run", "build");
rmSync(target, { recursive: true, force: true });
cpSync(join(source, ".next", "standalone"), target, { recursive: true, verbatimSymlinks: true });
cpSync(join(source, ".next", "static"), join(target, ".next", "static"), { recursive: true });
cpSync(join(source, "public"), join(target, "public"), { recursive: true });
for (const file of ["compose-startup.cjs", "browser-screen-relay.cjs"]) cpSync(join(source, "scripts", file), join(target, file));
run(join("node_modules", ".bin", "tsc"), "--project", "tsconfig.owner-bootstrap.json", "--outDir", join(target, ".owner-bootstrap"));
for (const name of ["bcryptjs", "zod"]) cpSync(join(source, "node_modules", name), join(target, "node_modules", name), { recursive: true });

cpSync(join(repo, "oma-cli", "runtime", "bootstrap.py"), join(resources, "bootstrap.py"));

if (archive) {
  const agent = join(resources, "agent"), staged = `${agent}.new`;
  rmSync(staged, { recursive: true, force: true });
  mkdirSync(staged);
  execFileSync("tar", ["-xzf", resolve(archive), "-C", staged], { stdio: "inherit" });
  rmSync(agent, { recursive: true, force: true });
  renameSync(staged, agent);
}
