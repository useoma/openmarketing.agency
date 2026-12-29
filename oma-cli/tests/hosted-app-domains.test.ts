import { afterEach, expect, test } from 'bun:test';
import { chmod, mkdir, mkdtemp, realpath, rm, writeFile } from 'node:fs/promises';
import { randomUUID } from 'node:crypto';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { Context } from '../src/app-manager/core/context';
import { writeJson } from '../src/app-manager/core/fs';
import { Manifest } from '../src/app-manager/schemas';
import { serveHostAppManager } from '../src/host-app-manager';
import { hostedDomains, type HostedRequest } from '../src/hosted-app-domains';
import { enrollHosting, HostingRefusal, hostingRequest } from '../src/hosting-enrollment';
import { createNativeAppBackend } from '../src/native-app-manager';

const dirs: string[] = [];
const realFetch = globalThis.fetch;
afterEach(async () => {
  globalThis.fetch = realFetch;
  for (const dir of dirs.splice(0)) await rm(dir, { recursive: true, force: true });
});

const ADDRESS = 'wordpress-k3x9.apps.example.test', BLOG = 'blog.customer.test', CONTROLLER = 'https://hosting.example.test';
const installedAt = '2026-01-01T00:00:00.000Z';

async function enrolled(domains = [ADDRESS]) {
  const root = await realpath(await mkdtemp(join(tmpdir(), 'oma-hosted-domains-')));
  dirs.push(root);
  const oma = join(root, '.oma'), home = join(oma, 'catalog-apps');
  await mkdir(home, { recursive: true });
  await chmod(oma, 0o700);
  const dockerBinary = join(home, 'docker-fixture');
  await writeFile(dockerBinary, `#!/bin/sh
case "$1 $2" in
  'volume inspect') printf '[{"Options":{"device":"%s/volumes/traefik_dynamic","type":"none","o":"bind"}}]\\n' "\${0%/*}";;
  'run --rm') /bin/cat > /dev/null;;
esac
`, { mode: 0o700 });
  const ctx = new Context({ home, dockerBinary, quiet: true });
  await ctx.saveConfig({
    instance_id: 'inst_hosted', base_domain: 'localhost',
    ingress: { http_port: 18080, https_port: 18443, private_port: 18090, tls: 'off', acme_email: null },
    channel: 'pinned', release_url: 'https://example.test', updates: 'off',
    backup: { repository: null, policy: 'self-managed', nightly_window: '01:00-05:00' }, heartbeat: { url: null },
  });
  await enrollHosting(oma, CONTROLLER, 'inst_a', 'fixture-bootstrap', (async () => Response.json(
    { installationId: 'inst_a', installationToken: 'fixture-installation', connectorToken: 'fixture-connector' })) as unknown as typeof fetch);
  const hook = { service: 'wordpress', script: 'hooks/verify.sh' };
  await ctx.saveApp({
    id: 'wordpress', deployment_id: randomUUID(), version: '1', catalog: 'fixture', fingerprint: 'fixture',
    manifest: Manifest.parse({ id: 'wordpress', name: 'WordPress', version: '1', description: '', main_service: 'wordpress', resources: { memory_mb: 0, disk_mb: 0 },
      routes: [{ name: 'web', service: 'wordpress', host: '{appId}.{base_domain}', port: 8080 }], hooks: { setup: hook, verify: hook } }),
    desired_state: 'running', state: 'running', links: {}, domains: { web: domains }, outputs: [], installed_at: installedAt, updated_at: '',
    last_verify: { ok: true, at: 'before' }, last_backup: null,
  });
  return { oma, ctx };
}

const listed = (domains: object[] = [], extra = {}) => ({ address: ADDRESS, limit: 3, used: domains.length, domains, ...extra });
const blog = (extra: object) => ({ hostname: BLOG, target: ADDRESS, state: 'waiting', problem: 'record_missing', detail: null, ...extra });
/** A controller that answers with `reply` or refuses. */
function controller(reply: unknown) {
  const asked: Parameters<HostedRequest>[0][] = [];
  const request: HostedRequest = async body => { asked.push(body); if (reply instanceof Error) throw reply; return reply; };
  return { asked, request };
}

test('the dialog shows the address the app was given, the owner’s own domains with their record, and what leads nowhere', async () => {
  const { oma, ctx } = await enrolled(['www.customer.test', ADDRESS, 'old.customer.test']);
  const { request, asked } = controller(listed([blog({}), blog({ hostname: 'www.customer.test', state: 'live', problem: null })]));
  expect(await hostedDomains(oma, request).status(ctx, 'wordpress')).toEqual({
    mode: 'cloud', own: { limit: 3, used: 2 }, domains: [
      { route: 'web', host: ADDRESS, url: `https://${ADDRESS}`, state: 'live', given: true },
      { route: 'web', host: BLOG, url: `https://${BLOG}`, state: 'waiting', problem: 'record_missing', records: [{ type: 'CNAME', name: BLOG, value: ADDRESS }] },
      { route: 'web', host: 'www.customer.test', url: 'https://www.customer.test', state: 'live' },
      { route: 'web', host: 'old.customer.test', state: 'broken', problem: 'not_connected' },
    ] });
  expect(asked).toEqual([{ app: 'wordpress' }]);
});

test('only what the controller saw in the DNS reaches the owner, and a problem it doesn’t know becomes a general one', async () => {
  const { oma, ctx } = await enrolled();
  const status = async (domain: object) => (await hostedDomains(oma, controller(listed([blog(domain)])).request).status(ctx, 'wordpress')).domains[1];
  expect(await status({ problem: 'record_elsewhere', detail: '192.0.2.99' })).toMatchObject({ problem: 'record_elsewhere', found: '192.0.2.99' });
  expect(await status({ problem: 'record_elsewhere', detail: '<b>elsewhere</b>' })).not.toHaveProperty('found');
  expect(await status({ state: 'broken', problem: 'machine', detail: 'ssh: exit 1' })).not.toHaveProperty('found');
  expect(await status({ state: 'connecting', problem: 'service', detail: 'node-7.internal' })).not.toHaveProperty('found');
  expect(await status({ state: 'broken', problem: 'something_new' })).toMatchObject({ state: 'broken', problem: 'service' });
  expect(await status({ problem: 'bare_domain' })).not.toHaveProperty('records');
  expect(await status({ paused: true })).toMatchObject({ paused: true });
});

test('how far a domain is and when it was looked at reach the owner, from a controller that says so', async () => {
  const { oma, ctx } = await enrolled();
  const status = async (domain: object) => (await hostedDomains(oma, controller(listed([blog(domain)])).request).status(ctx, 'wordpress')).domains[1]!;
  expect(await status({ state: 'connecting', problem: null, step: 'certificate', proxied: false, checkedAgo: 4 })).toMatchObject({ step: 'certificate', checkedAgo: 4 });
  expect(await status({ problem: 'record_hidden', detail: '104.21.3.4', proxied: true, checkedAgo: null })).toMatchObject({ proxied: true, looking: true, found: '104.21.3.4' });
  expect(await status({ checkedAgo: 4.7 })).toMatchObject({ checkedAgo: 5 });
  // An older controller leaves them out, and one that says something else doesn't cost the owner the list.
  for (const domain of [{}, { step: 'dns', proxied: 'yes', checkedAgo: 'soon' }]) {
    const known = await status(domain);
    expect(known).toMatchObject({ state: 'waiting', problem: 'record_missing' });
    for (const field of ['step', 'proxied', 'checkedAgo', 'looking']) expect(known).not.toHaveProperty(field);
  }
});

test('an app still getting its address says so, unless its owner took the address away', async () => {
  const { oma, ctx } = await enrolled([]);
  const { request } = controller(listed());
  expect((await hostedDomains(oma, request).status(ctx, 'wordpress')).domains).toEqual([{ route: 'web', host: ADDRESS, url: `https://${ADDRESS}`, state: 'connecting', given: true }]);
  await writeJson(join(oma, 'cloud', 'app-addresses.json'), { version: 1, apps: { wordpress: installedAt } }, 0o600);
  expect((await hostedDomains(oma, request).status(ctx, 'wordpress')).domains).toEqual([]);
});

test('"Check now" asks the controller to look again, for a domain it has', async () => {
  const { oma, ctx } = await enrolled();
  const { request, asked } = controller(listed([blog({})]));
  await hostedDomains(oma, request).status(ctx, 'wordpress', { host: BLOG });
  await hostedDomains(oma, request).status(ctx, 'wordpress', { host: ADDRESS });
  expect(asked).toEqual([{ app: 'wordpress' }, { app: 'wordpress', action: 'check', hostname: BLOG }, { app: 'wordpress' }]);
});

test('a refusal carries only the controller’s status and fixed code', async () => {
  const { oma } = await enrolled();
  const answer = (body: unknown, status: number) => (async () => Response.json(body, { status })) as unknown as typeof fetch;
  const refusal = async (transport: typeof fetch) => hostingRequest(oma, 'app-domains', { app: 'wordpress' }, transport).catch(error => error);
  const known = await refusal(answer({ error: { code: 'too_many_domains', message: 'secret detail' } }, 409));
  expect(known).toBeInstanceOf(HostingRefusal);
  expect(known).toMatchObject({ status: 409, code: 'too_many_domains', message: 'Hosting provisioning request was refused.' });
  expect(await refusal(answer({ error: { code: 'Not a <code>' } }, 400))).toMatchObject({ status: 400, code: undefined });
  expect(await refusal((async () => new Response('<html>', { status: 502 })) as unknown as typeof fetch)).toMatchObject({ status: 502, code: undefined });
});

test('the Console’s add, check and remove go to the controller, and its refusals come back as plain sentences', async () => {
  const { ctx } = await enrolled([ADDRESS, 'old.customer.test']);
  const operatorKey = 'a'.repeat(64);
  const server = serveHostAppManager({ port: 0, operatorKey, inventoryKey: 'b'.repeat(64), provisionKey: 'c'.repeat(64),
    adapter: createNativeAppBackend(ctx.home, async () => { throw new Error('Unexpected Workspace lookup'); }, ctx.opts) });
  const sent: unknown[] = [];
  let answer = () => Response.json(listed([blog({})]));
  globalThis.fetch = (async (input: string, options: RequestInit) => {
    if (!String(input).startsWith(CONTROLLER)) return realFetch(input, options);
    expect(String(input)).toBe(`${CONTROLLER}/v1/installations/inst_a/apps/domains`);
    expect(new Headers(options.headers).get('authorization')).toBe('Bearer fixture-installation');
    sent.push(JSON.parse(String(options.body)));
    return answer();
  }) as typeof fetch;
  const call = async (path: string, data?: unknown, key = operatorKey) => {
    const response = await realFetch(`http://127.0.0.1:${server.port}/apps/wordpress/${path}`, { method: data === undefined ? 'GET' : 'POST',
      headers: { 'Content-Type': 'application/json', authorization: `Bearer ${key}` }, ...(data === undefined ? {} : { body: JSON.stringify(data) }) });
    return { status: response.status, body: await response.json() as any };
  };
  const aliases = async () => (await ctx.app('wordpress')).domains.web;
  try {
    expect((await call('domains/status')).body).toMatchObject({ mode: 'cloud', own: { limit: 3, used: 1 } });
    expect((await call('domains/status', undefined, 'b'.repeat(64))).status).toBe(403);
    sent.length = 0;

    // The machine gets the domain from the controller once it works, never from here.
    expect((await call('domains', { action: 'add', route: 'web', host: BLOG })).status).toBe(200);
    expect(sent.splice(0)).toEqual([{ app: 'wordpress', action: 'add', hostname: BLOG }]);
    expect(await aliases()).toEqual([ADDRESS, 'old.customer.test']);
    expect((await call('domains', { action: 'check', route: 'web', host: BLOG })).body.domains[1]).toMatchObject({ host: BLOG, state: 'waiting' });
    expect(sent.splice(0)).toEqual([{ app: 'wordpress' }, { app: 'wordpress', action: 'check', hostname: BLOG }]);
    await call('domains', { action: 'remove', route: 'web', host: BLOG });
    expect(sent.splice(0)).toEqual([{ app: 'wordpress' }, { app: 'wordpress', action: 'remove', hostname: BLOG }]);
    // One the controller doesn't know exists only on this machine.
    await call('domains', { action: 'remove', route: 'web', host: 'old.customer.test' });
    expect(sent.splice(0)).toEqual([{ app: 'wordpress' }]);
    expect(await aliases()).toEqual([ADDRESS]);

    answer = () => Response.json({ error: { code: 'too_many_domains' } }, { status: 409 });
    expect(await call('domains', { action: 'add', route: 'web', host: BLOG })).toEqual({ status: 422, body: { error: 'You are using all of your domains. Remove one first.' } });
    answer = () => new Response('down', { status: 503 });
    expect(await call('domains', { action: 'add', route: 'web', host: BLOG })).toMatchObject({ status: 424 });
    expect(await call('domains/status')).toMatchObject({ status: 424 });
    expect(await aliases()).toEqual([ADDRESS]);

    // A controller without this list leaves domains to the machine, as before.
    answer = () => Response.json({ error: { code: 'not_found' } }, { status: 404 });
    expect((await call('domains', { action: 'add', route: 'web', host: BLOG })).status).toBe(200);
    expect(await aliases()).toEqual([ADDRESS, BLOG]);
    expect((await call('domains/status')).body).toMatchObject({ mode: 'local', domains: [{ host: ADDRESS, state: 'private' }, { host: BLOG, state: 'private' }] });
  } finally { await server.close(); }
});
