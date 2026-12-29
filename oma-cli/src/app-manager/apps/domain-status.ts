/**
 * How far each of an app's domains is, for the Console's Domains dialog: a state, what is in the way, and the DNS
 * record to add. OMA looks for itself. It reads where the domain leads and asks for the address like a visitor would;
 * only an answer that carries this installation's identity for that app counts as live.
 *
 * It changes one thing. Traefik asks for a certificate when a domain is added and, refused because its DNS record
 * wasn't there yet, never asks again. So once the record leads here, the domain's route is written again.
 */
import { randomUUID } from 'node:crypto';
import { isIP } from 'node:net';
import { join } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';
import { isolatedTunnelOrigin } from '../../managed-tunnel-peer';
import { probePinnedOrigin } from '../../public-access-verifier';
import { Context, type DockerOptions } from '../core/context';
import { now } from '../core/fs';
import { acquireLock } from '../core/lock';
import { appPublicIdentity, renderRoutes, syncRoutes } from '../routing';
import type { InstalledApp } from '../schemas';
import { dnsReader, looksBare, type DomainDns, type ReadDns } from './domain-dns';
import { appAliasTarget, listDomains, type AliasTarget } from './domains';

export type DomainState = 'live' | 'waiting' | 'connecting' | 'broken' | 'removing' | 'private';
/** What is in the way. The Console puts each into words; a hosting controller uses the same ones. */
export const domainProblems = ['record_missing', 'record_elsewhere', 'record_hidden', 'bare_domain', 'moving', 'certificate', 'caa',
  'app_missing', 'app_stopped', 'name_in_use', 'machine', 'service', 'not_reached', 'not_passed_on', 'not_published', 'not_connected', 'unknown'] as const;
export type DomainProblem = (typeof domainProblems)[number];
export type DomainRecord = { type: 'CNAME' | 'A'; name: string; value: string };
export type DomainStatus = {
  route: string; host: string; url?: string; state: DomainState; problem?: DomainProblem;
  /** Where the domain leads now, when that is the problem. */
  found?: string;
  /** What to add at the domain's DNS provider, as long as something is missing there. */
  records?: DomainRecord[];
  /** What confirming that it opens has to name. */
  revision?: string;
  /** The owner said it opens, though this host can't see that itself. */
  confirmed?: true;
  /** The address the hosting controller gave the app. */
  given?: true;
  /** Nobody is looking any more until someone asks. */
  paused?: true;
  /** From a hosting controller: what a connecting domain waits for, its certificate and then the app. */
  step?: 'certificate' | 'app';
  /** From a hosting controller: Cloudflare's proxy hides the record ("Proxied" instead of "DNS only"). */
  proxied?: true;
  /** From a hosting controller: seconds since it last looked, or that a look is due and nothing is known yet. */
  checkedAgo?: number;
  looking?: true;
};
export type DomainsStatus = {
  mode: 'cloud' | 'local' | AliasTarget['mode'];
  domains: DomainStatus[];
  /** The Console's own hostname, which this installation already answers on. */
  server?: string;
  /** Where a Cloudflare tunnel sends an app's traffic. */
  service?: string;
  /** Of a hosting controller: how many domains of their own the owner may have, and has. */
  own?: { limit: number; used: number };
};

type Answer = 'ours' | 'other' | 'certificate' | 'silent';
export type AskAddress = (url: string, addresses: string[], identity: string) => Promise<Answer>;

const TIMEOUT_MS = 5_000;
const DNS_TIMEOUT_MS = 7_000;
const isCertificateError = (error: unknown) =>
  /CERT|TLS|ISSUER|SIGNATURE|SELF_SIGNED/i.test(`${(error as NodeJS.ErrnoException)?.code ?? ''} ${error instanceof Error ? error.message : ''}`);

/** Ask each address the domain leads to; the best answer counts, as a visitor's browser tries them in turn too. */
export const askAddress: AskAddress = async (url, addresses, identity) => {
  const signal = AbortSignal.timeout(TIMEOUT_MS);
  const answers = await Promise.all(addresses.slice(0, 4).map(async (address): Promise<Answer> => {
    try { return (await probePinnedOrigin(new URL(`${url}/`), address, signal)).identity === identity ? 'ours' : 'other'; }
    catch (error) { return isCertificateError(error) ? 'certificate' : 'silent'; }
  }));
  return (['ours', 'certificate', 'other', 'silent'] as const).find(answer => answers.includes(answer)) ?? 'silent';
};

/**
 * Let's Encrypt refuses a name for an hour after 5 failures, so the waits between tries grow quickly. The second one
 * comes soon: Traefik ignores the first while it is still busy with the try from before the record was there.
 */
const CERTIFICATE_WAITS = [0, 2, 10, 20, 40, 60].map(minutes => minutes * 60_000);
const ASKED_AGAIN_MS = 2 * 60_000;
/** Until Traefik has the changed route, the app's addresses still answer with the identity from before. */
const SETTLING_MS = 10_000;
const asked = new Map<string, { at: number; tries: number }>();

/** Have Traefik ask for the domain's certificate again. Writing the same route back changes nothing for it; a new identity does. */
async function askForCertificate(ctx: Context, id: string, route: string, host: string) {
  const release = await acquireLock(ctx.home, { pid: process.pid, opId: randomUUID(), command: 'domain certificate', started_at: now() },
    Number(ctx.opts.lockTimeout ?? 5) * 1000);
  try {
    const app = await ctx.app(id);
    if (!app.domains[route]?.includes(host)) return false;
    const next: InstalledApp = { ...app, domain_access: [
      ...(app.domain_access ?? []).filter(item => item.route !== route || item.host !== host), { route, host, generation: randomUUID() }] };
    try {
      await renderRoutes(ctx, next);
      await syncRoutes(ctx, false);
      await ctx.saveApp(next);
    } catch (error) {
      await renderRoutes(ctx, app).then(() => syncRoutes(ctx, false)).catch(() => {});
      throw error;
    }
    return true;
  } finally { await release(); }
}

type Options = {
  readDns?: ReadDns; ask?: AskAddress;
  /** Someone pressed "Check now" on this domain. */
  now?: string;
  clock?: () => number;
};

/** The addresses the domain has to lead to, and how. */
function recordsFor(host: string, dns: DomainDns | undefined, server: string, serverAddresses: string[]): DomainRecord[] | undefined {
  if (isIP(server)) return [{ type: 'A', name: host, value: server }];
  if (!(dns?.bare ?? looksBare(host))) return [{ type: 'CNAME', name: host, value: server }];
  const four = serverAddresses.filter(address => isIP(address) === 4);
  return four.length ? four.map(value => ({ type: 'A', name: host, value })) : undefined;
}

export async function domainsStatus(ctx: Context, id: string, { readDns = dnsReader(), ask = askAddress, now: pressed, clock = Date.now }: Options = {}): Promise<DomainsStatus> {
  const [{ routes }, target, app, { instance_id }] = await Promise.all([listDomains(ctx, id), appAliasTarget(ctx), ctx.app(id), ctx.config()]);
  if (!target) {
    return { mode: 'local', domains: routes.flatMap(route => route.domains.map(host => ({ route: route.name, host, state: 'private' as const }))) };
  }
  const { mode, host: server } = target;
  const tunnel = mode === 'tunnel' || mode === 'oma-tunnel' || mode === 'controller';
  const read: ReadDns = hostname => Promise.race([readDns(hostname), delay(DNS_TIMEOUT_MS, undefined, { ref: false })]);
  const serverDns = tunnel || isIP(server) ? undefined : read(server);

  const domains = await Promise.all(routes.flatMap(route => route.domains.map(async (host): Promise<DomainStatus> => {
    const alias = route.public_access?.find(item => item.host === host);
    const base = { route: route.name, host };
    // A name only this machine or its own network knows.
    if (!alias) return { ...base, state: 'private' };
    const at = { ...base, url: alias.url };
    const definition = app.manifest.routes.find(item => item.name === route.name)!;
    const [dns, serverAddresses] = await Promise.all([read(host), serverDns?.then(found => found?.addresses ?? []) ?? (isIP(server) ? [server] : [])]);
    const answers = async (current: InstalledApp) => dns?.addresses.length ? ask(alias.url, dns.addresses, appPublicIdentity(instance_id, current, definition)) : 'silent';
    let answer = await answers(app);
    for (let tries = 0; answer === 'other' && tries < 5 && [...asked.values()].some(({ at }) => clock() - at < SETTLING_MS); tries++) {
      await delay(1_000);
      answer = await answers(await ctx.app(id));
    }
    if (answer === 'ours') return { ...at, state: 'live' };
    if (alias.confirmed_at) return { ...at, state: 'live', confirmed: true };

    const waiting = (problem: DomainProblem, extra: Partial<DomainStatus> = {}): DomainStatus => ({ ...at, revision: alias.revision, state: 'waiting', problem, ...extra });
    if (mode === 'controller') return waiting('not_published');
    const records = tunnel ? undefined : recordsFor(host, dns, server, serverAddresses);
    const add = records ? { records } : {};
    if (!dns) return alias.verified_at ? { ...at, state: 'live' } : waiting('unknown', add);
    if (!dns.cname && !dns.addresses.length) return waiting('record_missing', add);
    if (tunnel) return waiting('not_passed_on');
    const leadsHere = dns.cname === server || dns.addresses.some(address => serverAddresses.includes(address));
    if (!leadsHere && serverAddresses.length) return waiting('record_elsewhere', { ...add, found: dns.cname ?? dns.addresses[0] });
    // A server behind a router often can't reach its own public address. Asked to look, it tries for a certificate all the same.
    const unseen = answer === 'silent';
    if (unseen && (alias.verified_at || mode !== 'direct' || pressed !== host)) return alias.verified_at ? { ...at, state: 'live' } : waiting('not_reached');
    if (answer === 'other') return waiting('not_passed_on');
    if (mode !== 'direct') return waiting('certificate');

    const key = `${ctx.home}/${host}`, last = asked.get(key), time = clock();
    const wait = last ? pressed === host ? ASKED_AGAIN_MS : CERTIFICATE_WAITS[Math.min(last.tries, CERTIFICATE_WAITS.length - 1)] : 0;
    const again = (!last || time - last.at >= wait) && await askForCertificate(ctx, id, route.name, host).catch(() => false); // Busy: the next look tries again.
    if (again) asked.set(key, { at: time, tries: (last?.tries ?? 0) + 1 });
    if (unseen) return waiting('not_reached', again ? { revision: undefined } : {});
    return again || last && time - last.at < ASKED_AGAIN_MS ? { ...at, state: 'connecting' } : { ...at, revision: alias.revision, state: 'connecting', problem: 'certificate' };
  })));
  return { mode, domains, server, ...(mode === 'tunnel' ? { service: isolatedTunnelOrigin } : {}) };
}

/**
 * The same look without anyone watching, for installations that get their own certificates: a domain whose DNS record
 * arrives later still goes live. Stops looking at a domain once it is.
 */
export async function runDomainCertificates({ oma, docker, signal, blocked, intervalMs = 2 * 60_000, look = domainsStatus }: {
  oma: string; docker?: DockerOptions; signal: AbortSignal; blocked: () => boolean; intervalMs?: number; look?: typeof domainsStatus;
}) {
  const live = new Set<string>();
  while (!signal.aborted) {
    await delay(intervalMs, undefined, { signal, ref: false }).catch(() => {});
    if (signal.aborted || blocked()) continue;
    try {
      const ctx = new Context({ home: join(oma, 'catalog-apps'), ...docker, quiet: true, lockTimeout: '0' });
      if ((await appAliasTarget(ctx))?.mode !== 'direct') continue;
      for (const app of await ctx.apps()) {
        const names = Object.values(app.domains).flat();
        if (signal.aborted || app.id === 'traefik' || app.desired_state !== 'running' || names.every(host => live.has(`${app.installed_at}/${host}`))) continue;
        for (const { host, state } of (await look(ctx, app.id)).domains) if (state === 'live' || state === 'private') live.add(`${app.installed_at}/${host}`);
        for (const known of live) if (known.startsWith(`${app.installed_at}/`) && !names.includes(known.slice(app.installed_at.length + 1))) live.delete(known);
      }
    } catch { /* Not set up yet, or changing right now: the next pass looks again. */ }
  }
}
