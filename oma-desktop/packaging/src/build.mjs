/**
 * Builds the Mac app from one revision of the source: build/dist/Open-Marketing-Agency-<version>-arm64.dmg. README.md has the details.
 *
 *   npm run build -- --source <branch, tag or commit>      default: HEAD
 *   npm run build -- --source <...> --until payload        stops after a step: source, agent, console, app, payload or dmg
 *   npm run build -- --source <...> --test-keys <file>     a test build: its keys are in this private file in the home folder
 *
 * It works in its own copy of the source (build/source), so nothing in this folder's branch changes and nothing that isn't
 * committed gets into the app. A step whose source didn't change is skipped.
 */
import { existsSync, mkdirSync, writeFileSync } from 'node:fs';
import { delimiter, dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';

import { audit, summary, table } from './audit.mjs';
import { forgetBuilt, madeDmg, noteBuilt } from './built.mjs';
import { run } from './files.mjs';
import { buildPayload } from './payload.mjs';
import { missingFrom, otherFiles } from './shipped.mjs';
import { versionIn, whenChanged } from './steps.mjs';
import { testKeysFile } from './test-keys.mjs';

const here = dirname(dirname(fileURLToPath(import.meta.url))), build = join(here, 'build');
const source = join(build, 'source'), payload = join(build, 'payload'), cache = join(build, 'cache');
const { values } = parseArgs({ options: { source: { type: 'string', default: 'HEAD' }, until: { type: 'string', default: 'dmg' }, 'test-keys': { type: 'string' } } });
const testKeys = values['test-keys'] && testKeysFile(values['test-keys']);
const say = text => process.stdout.write(`${text}\n`);
const show = { onOutput: text => process.stdout.write(text) };
const environment = { ...process.env, NEXT_TELEMETRY_DISABLED: '1', CSC_IDENTITY_AUTO_DISCOVERY: 'false' };
const git = async (...args) => (await run('git', args, { cwd: here })).trim();
const at = (...path) => join(source, ...path);
const inSource = (folder, program, args, env = {}) => run(program, args, { cwd: at(folder), env: { ...environment, ...env }, ...show });
const npmCi = folder => inSource(folder, 'npm', ['ci', '--ignore-scripts', '--no-audit', '--no-fund']);

if (process.platform !== 'darwin' || process.arch !== 'arm64') throw new Error('Build the Mac app on a Mac with Apple silicon.');
const revision = await git('rev-parse', '--verify', `${values.source}^{commit}`);
/** One text for the state of these files in the source: a step with the same text has nothing to do. */
const stateOf = async (...paths) => (await Promise.all(paths.map(path => git('rev-parse', `${revision}:${path}`)))).join(' ');
const missing = await missingFrom(here, revision, ['oma-desktop/package.json', 'oma-desktop/packaging', 'oma-cli', 'oma-console', 'oma-captcha', 'oma-agent/plugins/oma_session_sandbox/desktop', 'oma/images/session', 'oma/versions.yaml']);
if (missing.length) throw new Error(`${values.source} has no ${missing.join(', ')}. Take a revision that has the whole desktop app: the app itself, its command sandbox and its session files.`);
// This folder's scripts, lists of downloads and settings are in the app too, or decide what is in it.
const other = await otherFiles(here, revision);
if (other.length) throw new Error(`The app is made from one revision, but these files of oma-desktop/packaging are not the ones of ${values.source}. Commit them, or check out that revision:\n${other.join('\n')}`);
const version = versionIn(await git('show', `${revision}:oma/versions.yaml`), revision);

/** `makes`: what the step fills in the source without emptying it. */
const step = (name, state, makes, action) => whenChanged({ name, state, mark: join(build, 'done', name), makes: makes.map(path => at(path)), say }, action);

const agents = join(build, 'agent'), archive = join(agents, `oma-agent-v${version}-darwin-arm64.tar.gz`);
const steps = {
  async source() {
    if (!existsSync(source)) {
      mkdirSync(build, { recursive: true });
      await git('clone', '--quiet', '--shared', '--no-checkout', await git('rev-parse', '--show-toplevel'), source);
    }
    await run('git', ['checkout', '--quiet', '--force', '--detach', revision], { cwd: source });
    // Of what the steps make, only this folder of the Console is not in a .gitignore.
    await run('git', ['clean', '-fdq', '-e', '.owner-bootstrap'], { cwd: source });
  },
  agent: async () => step('agent', `${version} ${await stateOf('oma-agent', 'oma-captcha', 'oma/build-native-agent.sh')}`, [], () =>
    run(at('oma', 'build-native-agent.sh'), [version, agents], { cwd: source, env: { ...environment, UV_CACHE_DIR: join(cache, 'uv') }, ...show })),
  console: async () => step('console', await stateOf('oma-console'), ['oma-console/.owner-bootstrap'], async () => {
    await npmCi('oma-console');
    await inSource('oma-console', 'npm', ['run', 'build'], { OMA_DESKTOP: '1' });
    await inSource('oma-console', at('oma-console', 'node_modules', '.bin', 'tsc'), ['--project', 'tsconfig.owner-bootstrap.json', '--outDir', '.owner-bootstrap']);
  }),
  app: async () => step('app', await stateOf('oma-desktop', 'oma-cli', 'oma-captcha'), ['oma-desktop/dist', 'oma-desktop/resources/helper'], async () => {
    await npmCi('oma-desktop');
    await inSource('oma-cli', 'bun', ['install', '--frozen-lockfile']);
    await inSource('oma-desktop', 'npm', ['run', 'build']);
    await inSource('oma-desktop', 'npm', ['run', 'helper']);
    if (!existsSync(at('oma-desktop', 'browser'))) return;
    await npmCi('oma-desktop/browser');
    await inSource('oma-desktop/browser', process.execPath, ['scripts/prepare.mjs']);
  }),
  async payload() {
    await buildPayload({ source, revision, archive, out: payload, cache, say });
    const { found, problems } = await audit(payload);
    writeFileSync(join(build, 'programs.tsv'), table(found));
    say(summary(found));
    if (problems.length) throw new Error(`These programs can't be in the app:\n${problems.join('\n')}`);
  },
  async dmg() {
    const begin = Date.now();
    await run(process.execPath, [join(here, 'node_modules', 'electron-builder', 'cli.js'), '--mac', 'dmg', '--arm64', '--config', join(here, 'electron-builder.config.cjs')],
      { cwd: here, env: { ...environment, OMA_DESKTOP_APP: at('oma-desktop'), OMA_DESKTOP_VERSION: version, OMA_DESKTOP_TEST_KEYS: testKeys || '' }, ...show });
    const file = madeDmg(join(build, 'dist'), `-${version}-arm64${testKeys ? '-test' : ''}.dmg`, begin);
    const built = await noteBuilt(build, file, revision);
    say(`\n${file}\n${(built.size / 1e6).toFixed(0)} MB, sha256 ${built.sha256}\nMade from ${revision}`);
    if (testKeys) say(`A TEST BUILD, for this Mac only: it has no keys in it and reads ~/${testKeys}. Don't give it to anybody.`);
  },
};
if (!Object.hasOwn(steps, values.until)) throw new Error(`There is no step ${values.until}: ${Object.keys(steps).join(', ')}.`);
environment.PATH = [dirname(process.execPath), process.env.PATH].join(delimiter); // npm's scripts get this Node too
forgetBuilt(build);
for (const [name, action] of Object.entries(steps)) {
  await action();
  if (name === values.until) break;
}
