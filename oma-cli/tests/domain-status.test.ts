import { afterEach, expect, test } from 'bun:test';
import { chmod, mkdir, mkdtemp, readFile, realpath, rm, writeFile } from 'node:fs/promises';
import { randomUUID } from 'node:crypto';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { parse } from 'yaml';
import { Context } from '../src/app-manager/core/context';
import { writeJson } from '../src/app-manager/core/fs';
import { dnsReader, type DomainDns, type Lookups } from '../src/app-manager/apps/domain-dns';
import { askAddress, domainsStatus, runDomainCertificates, type AskAddress } from '../src/app-manager/apps/domain-status';
import { confirmDomainAccess, listDomains, publicAppProbes } from '../src/app-manager/apps/domains';
import { renderRoutes } from '../src/app-manager/routing';
import { Manifest } from '../src/app-manager/schemas';
import { managedConnectorStatePath } from '../src/managed-tunnel-peer';

const dirs: string[] = [];
afterEach(async () => { for (const dir of dirs.splice(0)) await rm(dir, { recursive: true, force: true }); });

const SERVER = 'console.example.test', SERVER_IP = '192.0.2.10', HOST = 'blog.customer.test';
type Hosting = 'direct' | 'external' | 'tunnel' | 'oma-tunnel' | 'controller' | 'public-http' | 'local';

/** An installation in one hosting mode, with an app that has `domains`. */
async function installation(hosting: Hosting, domains = [HOST]) {
  const root = await realpath(await mkdtemp(join(tmpdir(), 'oma-domain-status-')));
  dirs.push(root);
  const oma = join(root, '.oma'), home = join(oma, 'catalog-apps');
  await mkdir(home, { recursive: true });
  await chmod(oma, 0o700);
  const dockerBinary = join(home, 'docker-fixture');
  await writeFile(dockerBinary, `#!/bin/sh
case "$1 $2" in
  'volume inspect') printf '[{"Options":{"device":"%s/volumes/traefik_dynamic","type":"none","o":"bind"}}]\\n' "\${0%/*}";;
  'run --rm') /bin/cat > /dev/null; echo synced >> "\${0%/*}/syncs";;
esac
`, { mode: 0o700 });
  const ctx = new Context({ home, dockerBinary, quiet: true });
  await ctx.saveConfig({
    instance_id: 'inst_status', base_domain: 'localhost',
    ingress: { http_port: hosting === 'direct' ? 80 : 8080, https_port: 443, private_port: 8090, console_port: 3000,
      ...(hosting === 'direct' ? { tls: 'acme', acme_email: 'owner@example.test', bind_address: '0.0.0.0' }
        : { tls: 'off', acme_email: null, bind_address: '127.0.0.1' }),
      ...(hosting === 'public-http' ? { public_console_port: 8000 } : {}) },
    channel: 'pinned', release_url: 'https://example.test', updates: 'off',
    backup: { repository: null, policy: 'self-managed', nightly_window: '01:00-05:00' }, heartbeat: { url: null },
  } as Parameters<Context['saveConfig']>[0]);
  const tunnel = ['tunnel', 'oma-tunnel', 'controller'].includes(hosting), peer = '10.0.0.10';
  await writeJson(ctx.p('system', 'traefik', 'console-host.json'), {
    host: hosting === 'public-http' ? SERVER_IP : hosting === 'local' ? 'localhost' : SERVER,
    ...(hosting === 'public-http' ? { app_alias_entrypoint: 'public-console' } : {}),
    ...(hosting === 'external' || tunnel ? { external_https: true, trusted_peers: [tunnel ? peer : '192.0.2.9'] } : {}),
    ...(hosting === 'tunnel' || hosting === 'controller' ? { app_alias_entrypoint: 'oma-tunnel' } : {}),
  });
  if (tunnel) {
    const file = managedConnectorStatePath(oma);
    await mkdir(join(file, '..'), { recursive: true, mode: 0o700 });
    await writeFile(file, JSON.stringify({ version: 1, owner: randomUUID(), enabled: true, peer,
      ...(hosting === 'tunnel' ? { mode: 'own', activation: 'active', consoleUrl: `https://${SERVER}` } : {}),
      ...(hosting === 'controller' ? { mode: 'cloud', installationId: 'inst_a', provisioningUrl: 'https://hosting.example.test' } : {}) }), { mode: 0o600 });
  }
  const hook = { service: 'wordpress', script: 'hooks/verify.sh' };
  await ctx.saveApp({
    id: 'wordpress', deployment_id: randomUUID(), version: '1', catalog: 'fixture', fingerprint: 'fixture',
    manifest: Manifest.parse({ id: 'wordpress', name: 'WordPress', version: '1', description: '', main_service: 'wordpress',
      resources: { memory_mb: 0, disk_mb: 0 }, routes: [{ name: 'web', service: 'wordpress', host: '{appId}.{base_domain}', port: 8080 }],
      hooks: { setup: hook, verify: hook } }),
    desired_state: 'running', state: 'running', links: {}, domains: { web: domains }, outputs: [], installed_at: '2026-01-01T00:00:00.000Z', updated_at: '',
    last_verify: { ok: true, at: 'before' }, last_backup: null,
  });
  return { ctx, oma, docker: { dockerBinary }, syncs: async () => (await readFile(join(home, 'syncs'), 'utf8').catch(() => '')).split('\n').filter(Boolean).length };
}

const dns = (records: Record<string, Partial<DomainDns> | undefined>) => async (host: string): Promise<DomainDns | undefined> =>
  host in records ? records[host] && { addresses: [], bare: false, ...records[host] } : { addresses: [], bare: false };
const answers = (answer: Awaited<ReturnType<AskAddress>>): AskAddress => async () => answer;
const one = async (ctx: Context, options: Parameters<typeof domainsStatus>[2]) => (await domainsStatus(ctx, 'wordpress', options)).domains[0];
const cname = { type: 'CNAME' as const, name: HOST, value: SERVER };
const server = { [SERVER]: { addresses: [SERVER_IP] } };

test('a domain counts as live only when its address answers with the identity of this app', async () => {
  const { ctx } = await installation('external');
  const [probe] = await publicAppProbes(ctx);
  const seen: unknown[] = [];
  const readDns = dns({ ...server, [HOST]: { cname: SERVER, addresses: [SERVER_IP] } });
  const result = await domainsStatus(ctx, 'wordpress', { readDns, ask: async (...input) => { seen.push(input); return 'ours'; } });
  expect(result).toEqual({ mode: 'external', server: SERVER, domains: [{ route: 'web', host: HOST, url: `https://${HOST}`, state: 'live' }] });
  expect(seen).toEqual([[`https://${HOST}`, [SERVER_IP], probe.identity]]);
});

test('a domain without a record gets the exact one to add: a CNAME to the server, an A record for a bare domain or a server without a name', async () => {
  for (const hosting of ['direct', 'external'] as const) {
    const { ctx } = await installation(hosting);
    expect(await one(ctx, { readDns: dns(server), ask: answers('silent') })).toMatchObject({ state: 'waiting', problem: 'record_missing', records: [cname] });
  }
  const bare = await installation('direct', ['customer.test']);
  expect(await one(bare.ctx, { readDns: dns({ [SERVER]: { addresses: [SERVER_IP, '2001:db8::1'] }, 'customer.test': { bare: true } }) }))
    .toMatchObject({ problem: 'record_missing', records: [{ type: 'A', name: 'customer.test', value: SERVER_IP }] });
  const plain = await installation('public-http');
  expect(await domainsStatus(plain.ctx, 'wordpress', { readDns: dns({}) })).toMatchObject({ mode: 'public-http', server: SERVER_IP,
    domains: [{ url: `http://${HOST}:8000`, problem: 'record_missing', records: [{ type: 'A', name: HOST, value: SERVER_IP }] }] });
});

test('a record that leads elsewhere says where, and one that leads here says what is missing on this side', async () => {
  const { ctx } = await installation('external');
  for (const answer of ['other', 'silent', 'certificate'] as const) {
    expect(await one(ctx, { readDns: dns({ ...server, [HOST]: { addresses: ['192.0.2.99'] } }), ask: answers(answer) }))
      .toMatchObject({ state: 'waiting', problem: 'record_elsewhere', found: '192.0.2.99', records: [cname] });
  }
  const here = dns({ ...server, [HOST]: { cname: SERVER, addresses: [SERVER_IP] } });
  expect(await one(ctx, { readDns: here, ask: answers('silent') })).toMatchObject({ state: 'waiting', problem: 'not_reached' });
  expect(await one(ctx, { readDns: here, ask: answers('other') })).toMatchObject({ state: 'waiting', problem: 'not_passed_on' });
  const certificate = await one(ctx, { readDns: here, ask: answers('certificate') });
  expect(certificate).toMatchObject({ state: 'waiting', problem: 'certificate', revision: (await listDomains(ctx, 'wordpress')).routes[0].public_access![0].revision });
  expect(certificate.records).toBeUndefined();
  // Nobody answered about the DNS: not a missing record.
  expect(await one(ctx, { readDns: dns({ ...server, [HOST]: undefined }) })).toMatchObject({ state: 'waiting', problem: 'unknown', records: [cname] });
});

test('a Cloudflare tunnel needs no DNS record of the owner, and names the service to send the domain to', async () => {
  const own = await installation('tunnel');
  const missing = await domainsStatus(own.ctx, 'wordpress', { readDns: dns({}) });
  expect(missing).toMatchObject({ mode: 'tunnel', service: 'http://oma-tunnel-origin:8093', domains: [{ state: 'waiting', problem: 'record_missing' }] });
  expect(missing.domains[0].records).toBeUndefined();
  expect(await one(own.ctx, { readDns: dns({ [HOST]: { addresses: ['192.0.2.50'] } }), ask: answers('other') })).toMatchObject({ problem: 'not_passed_on' });
  const managed = await domainsStatus((await installation('oma-tunnel')).ctx, 'wordpress', { readDns: dns({}) });
  expect(managed).toMatchObject({ mode: 'oma-tunnel', domains: [{ problem: 'record_missing' }] });
  expect(managed.service).toBeUndefined();
  expect(await domainsStatus((await installation('controller')).ctx, 'wordpress', { readDns: dns({}) }))
    .toMatchObject({ mode: 'controller', domains: [{ state: 'waiting', problem: 'not_published' }] });
});

test('private hosting and names only the host knows are saved, not checked', async () => {
  const never = async () => { throw new Error('looked anyway'); };
  expect(await domainsStatus((await installation('local')).ctx, 'wordpress', { readDns: never, ask: never }))
    .toEqual({ mode: 'local', domains: [{ route: 'web', host: HOST, state: 'private' }] });
  const { ctx } = await installation('direct', ['blog.localhost']);
  expect(await one(ctx, { readDns: dns(server), ask: never })).toEqual({ route: 'web', host: 'blog.localhost', state: 'private' });
});

test('what the owner confirmed stays live and says so while the host cannot see it itself', async () => {
  const { ctx } = await installation('external');
  const alias = (await listDomains(ctx, 'wordpress')).routes[0].public_access![0];
  await confirmDomainAccess(ctx, 'wordpress', { action: 'confirm-public-access', route: 'web', host: HOST, revision: alias.revision });
  expect(await one(ctx, { readDns: dns(server) })).toEqual({ route: 'web', host: HOST, url: `https://${HOST}`, state: 'live', confirmed: true });
  expect(await one(ctx, { readDns: dns({ ...server, [HOST]: { addresses: [SERVER_IP] } }), ask: answers('ours') })).toEqual({ route: 'web', host: HOST, url: `https://${HOST}`, state: 'live' });
});

test('once the record leads here, the certificate is asked for again, less and less often', async () => {
  const { ctx, syncs } = await installation('direct');
  const route = () => readFile(ctx.p('system', 'traefik', 'dynamic', 'wordpress.yml'), 'utf8');
  let time = 0;
  const look = (options = {}) => one(ctx, { readDns: dns({ ...server, [HOST]: { cname: SERVER, addresses: [SERVER_IP] } }), ask: answers('certificate'), clock: () => time, ...options });
  const minutes = (count: number) => { time += count * 60_000; };

  // A record that isn't there yet, or leads elsewhere, would only use up Let's Encrypt's patience.
  await one(ctx, { readDns: dns(server), ask: answers('certificate') });
  await one(ctx, { readDns: dns({ ...server, [HOST]: { addresses: ['192.0.2.99'] } }), ask: answers('certificate') });
  expect(await syncs()).toBe(0);

  expect(await look()).toMatchObject({ state: 'connecting' });
  expect(await syncs()).toBe(1);
  const first = await route();
  minutes(1);
  expect(await look()).toEqual({ route: 'web', host: HOST, url: `https://${HOST}`, state: 'connecting' });
  expect(await syncs()).toBe(1);
  // Soon once more, in case Traefik was still busy with a try from before the record was there.
  minutes(1);
  expect(await look()).toMatchObject({ state: 'connecting' });
  expect(await syncs()).toBe(2);
  minutes(4);
  expect(await look()).toMatchObject({ state: 'connecting', problem: 'certificate' });
  expect(await syncs()).toBe(2);
  minutes(6);
  await look();
  expect(await syncs()).toBe(3);
  // Traefik asks again only for a route that changed.
  expect(await route()).not.toBe(first);
  minutes(3);
  await look();
  expect(await syncs()).toBe(3);
  await look({ now: HOST });
  expect(await syncs()).toBe(4);
  minutes(1);
  await look({ now: HOST });
  expect(await syncs()).toBe(4);
  expect((await ctx.app('wordpress')).domains).toEqual({ web: [HOST] });
});

test('each domain gets a certificate of its own, so one without its record doesn’t hold up the others', async () => {
  const { ctx } = await installation('direct', [HOST, 'www.customer.test']);
  await renderRoutes(ctx, await ctx.app('wordpress'));
  const { routers } = parse(await readFile(ctx.p('system', 'traefik', 'dynamic', 'wordpress.yml'), 'utf8')).http;
  const secure = Object.values(routers as Record<string, { rule: string; tls?: object }>).filter(({ tls }) => tls);
  expect(secure.map(({ rule }) => rule)).toEqual([`Host(\`${HOST}\`)`, 'Host(`www.customer.test`)']);
});

test('a live domain stays live while Traefik still loads what another domain needed', async () => {
  const other = 'www.customer.test', { ctx } = await installation('direct', [HOST, other]);
  const records = { ...server, [HOST]: { cname: SERVER, addresses: [SERVER_IP] }, [other]: { cname: SERVER, addresses: [SERVER_IP] } };
  let loaded = '', asks = 0;
  const ask: AskAddress = async (url, _addresses, identity) => {
    if (url.includes(other)) return 'certificate';
    // The first answers after the change still carry the identity from before it.
    if (!loaded || ++asks > 1) loaded = identity;
    return loaded === identity ? 'ours' : 'other';
  };
  const look = async () => (await domainsStatus(ctx, 'wordpress', { readDns: dns(records), ask })).domains.map(({ state }) => state);
  expect(await look()).toEqual(['live', 'connecting']);
  expect(await look()).toEqual(['live', 'connecting']);
  expect(asks).toBe(2);
});

test('a server that can’t reach its own address asks for the certificate when the owner presses Check now', async () => {
  const { ctx, syncs } = await installation('direct');
  let time = 0;
  const look = (options = {}) => one(ctx, { readDns: dns({ ...server, [HOST]: { cname: SERVER, addresses: [SERVER_IP] } }), ask: answers('silent'), clock: () => time, ...options });
  time += 24 * 60 * 60_000;
  expect(await look()).toMatchObject({ state: 'waiting', problem: 'not_reached' });
  expect(await syncs()).toBe(0);
  const asked = await look({ now: HOST });
  expect(asked).toMatchObject({ state: 'waiting', problem: 'not_reached' });
  expect(await syncs()).toBe(1);
  // Confirming has to name the domain as it is now, not as it was before that.
  expect(asked.revision).toBeUndefined();
  expect((await look()).revision).toMatch(/^[a-f0-9]{64}$/);
  time += 60_000;
  await look({ now: HOST });
  expect(await syncs()).toBe(1);
});

test('the background look covers only installations that get their own certificates, and stops once a domain is live', async () => {
  const looks: string[] = [];
  let state: 'connecting' | 'live' = 'connecting';
  const run = async (hosting: Hosting, until: () => boolean) => {
    const { oma, docker } = await installation(hosting);
    const stop = new AbortController();
    const work = runDomainCertificates({ oma, docker, signal: stop.signal, blocked: () => false, intervalMs: 5,
      look: async (_ctx, id) => { looks.push(id); return { mode: 'direct', domains: [{ route: 'web', host: HOST, state }] }; } });
    for (let i = 0; i < 100 && !until(); i++) await Bun.sleep(5);
    stop.abort();
    await work;
  };
  let passes = 0;
  await run('external', () => ++passes > 10);
  expect(looks).toEqual([]);
  await run('direct', () => { if (looks.length === 2) state = 'live'; return looks.length > 3; });
  expect(looks).toHaveLength(3);
});

test('an address is asked like a browser would: a wrong certificate is not silence', async () => {
  const plain = Bun.serve({ port: 0, hostname: '127.0.0.1', fetch: request => new Response(null, { headers: { 'X-OMA-Public-Identity': request.headers.get('host')!.startsWith('ours') ? 'mine' : 'theirs' } }) });
  try {
    expect(await askAddress(`http://ours.test:${plain.port}`, ['127.0.0.1'], 'mine')).toBe('ours');
    expect(await askAddress(`http://other.test:${plain.port}`, ['127.0.0.1'], 'mine')).toBe('other');
    // One address of several that works is enough. ::1 refuses at once on every system; a Mac has no 127.0.0.2 and would wait.
    expect(await askAddress(`http://ours.test:${plain.port}`, ['::1', '127.0.0.1'], 'mine')).toBe('ours');
  } finally { await plain.stop(true); }
  expect(await askAddress(`http://ours.test:${plain.port}`, ['127.0.0.1'], 'mine')).toBe('silent');

  // What Traefik serves until it has a certificate: one it made itself.
  const dir = await mkdtemp(join(tmpdir(), 'oma-domain-certificate-'));
  dirs.push(dir);
  const made = Bun.spawnSync(['openssl', 'req', '-x509', '-newkey', 'ec', '-pkeyopt', 'ec_paramgen_curve:prime256v1', '-pkeyopt', 'ec_param_enc:named_curve', '-nodes', '-days', '1', // a Mac's own openssl needs the encoding named
    '-subj', '/CN=TRAEFIK DEFAULT CERT', '-keyout', join(dir, 'key.pem'), '-out', join(dir, 'cert.pem')]);
  expect(made.exitCode).toBe(0);
  const secure = Bun.serve({ port: 0, hostname: '127.0.0.1', tls: { cert: Bun.file(join(dir, 'cert.pem')), key: Bun.file(join(dir, 'key.pem')) },
    fetch: () => new Response(null, { headers: { 'X-OMA-Public-Identity': 'mine' } }) });
  try { expect(await askAddress(`https://ours.test:${secure.port}`, ['127.0.0.1'], 'mine')).toBe('certificate'); }
  finally { await secure.stop(true); }
});

const missing = () => Object.assign(new Error('none'), { code: 'ENOTFOUND' });
/** DNS servers by address; each knows some records. The host's own is ''. */
function servers(known: Record<string, Partial<Record<'NS' | 'CNAME' | 'A' | 'AAAA', Record<string, string[]>>>>) {
  const asked: string[] = [];
  const make = (addresses?: string[]): Lookups => {
    const server = addresses?.[0] ?? '';
    const ask = (kind: 'NS' | 'CNAME' | 'A' | 'AAAA') => async (host: string) => {
      asked.push(`${server || 'host'} ${kind} ${host}`);
      if (!known[server]) throw Object.assign(new Error('timeout'), { code: 'ETIMEOUT' });
      const found = known[server][kind]?.[host];
      if (!found) throw missing();
      return found;
    };
    return { resolveNs: ask('NS'), resolveCname: ask('CNAME'), resolve4: ask('A'), resolve6: ask('AAAA') } as unknown as Lookups;
  };
  return { asked, make };
}

test('the DNS question goes to the domain’s own servers, so a record added a moment ago is seen', async () => {
  const host = { NS: { 'customer.test': ['ns.dns.test'], 'customer.co.uk': ['ns.dns.test'], 'co.uk': ['ns.uk.test'] },
    A: { 'ns.dns.test': ['192.0.2.53'], 'ns.uk.test': ['192.0.2.54'], [SERVER]: [SERVER_IP] } };
  const own: { CNAME: Record<string, string[]>; A: Record<string, string[]> } = { CNAME: {}, A: { 'customer.test': ['192.0.2.7'] } };
  const { asked, make } = servers({ '': host, '192.0.2.53': own, '192.0.2.54': {} });
  const read = dnsReader(make, async () => { throw new Error('asked the host'); });
  expect(await read(HOST)).toEqual({ addresses: [], bare: false });
  own.CNAME[HOST] = [`${SERVER.toUpperCase()}.`];
  expect(await read(HOST)).toEqual({ cname: SERVER, addresses: [SERVER_IP], bare: false });
  // The host's resolver would remember that the name wasn't there.
  expect(asked.filter(line => line.startsWith('host') && line.endsWith(HOST))).toEqual([]);
  expect(await read('customer.test')).toEqual({ addresses: ['192.0.2.7'], bare: true });
  expect(await read('customer.co.uk')).toEqual({ addresses: [], bare: true });
});

test('the host’s resolver answers when a domain’s own servers can’t be asked', async () => {
  const { make } = servers({ '': { NS: { 'customer.test': ['ns.dns.test'] }, A: { 'ns.dns.test': ['192.0.2.53'] } } });
  expect(await dnsReader(make, async () => ['192.0.2.8'])(HOST)).toEqual({ addresses: ['192.0.2.8'], bare: false });
  expect(await dnsReader(make, async () => { throw missing(); })(HOST)).toEqual({ addresses: [], bare: false });
  expect(await dnsReader(make, async () => { throw Object.assign(new Error('again'), { code: 'EAI_AGAIN' }); })(HOST)).toBeUndefined();
});
