/**
 * The domains of an app on an enrolled installation. Only the hosting controller can put a name on this machine, so it
 * keeps the list: the owner's own domains are added, checked and removed there, and it tells what each still needs.
 * This machine gets a domain once it works. A controller that doesn't offer this leaves everything as it was.
 */
import { join } from 'node:path';
import { z } from 'zod';
import { domainProblems, domainsStatus, type DomainsStatus, type DomainStatus } from './app-manager/apps/domain-status';
import { listDomains } from './app-manager/apps/domains';
import type { Context } from './app-manager/core/context';
import { AppBridgeError } from './host-app-manager';
import { hadHostedAddress } from './hosted-app-addresses';
import { HostingRefusal, hostingRequest, readHostingEnrollment } from './hosting-enrollment';

const hostname = z.string().max(253).regex(/^[a-z0-9-]{1,63}(\.[a-z0-9-]{1,63})+$/);
const reply = z.object({
  /** The address the controller gave this app. */
  address: hostname.nullable(),
  limit: z.number().int().min(0), used: z.number().int().min(0),
  domains: z.array(z.object({
    hostname, target: hostname, state: z.enum(['waiting', 'connecting', 'live', 'broken', 'removing']),
    problem: z.enum(domainProblems).nullable().catch('service'), detail: z.string().nullable().catch(null), paused: z.boolean().optional(),
    // Newer than the rest: a controller may leave them out, and one that says something else is no reason to show nothing.
    step: z.enum(['certificate', 'app']).nullish().catch(null), proxied: z.boolean().optional().catch(undefined),
    checkedAgo: z.number().min(0).transform(Math.round).nullable().optional().catch(undefined),
  })).max(128),
});
type HostedDomains = z.infer<typeof reply>;
export type HostedRequest = (body: { app: string; action?: 'add' | 'check' | 'remove'; hostname?: string }) => Promise<unknown>;

/** A controller's refusals, in the owner's words. */
const REFUSED: Record<string, string> = {
  invalid_hostname: 'That isn’t a domain name. Enter one like blog.example.com.',
  bare_domain: 'Put a name in front of it, such as www.example.com or blog.example.com.',
  hostname_reserved: 'That address belongs to your hosting. Enter a domain of your own.',
  domain_exists: 'That domain is already in your workspace, or still being removed.',
  app_not_published: 'This app is still getting its web address. Try again in a minute.',
  too_many_domains: 'You are using all of your domains. Remove one first.',
  custom_domains_off: 'Your hosting doesn’t offer your own domains yet.',
  domain_not_found: 'That domain was already removed.',
};
/** With these, what the controller saw in the DNS helps the owner; anything else it says is for its operator. */
const RECORD_PROBLEMS = new Set(['record_elsewhere', 'record_hidden']);

export function hostedDomains(oma: string, request: HostedRequest = body => hostingRequest(oma, 'app-domains', body)) {
  /** Undefined when this controller has no such list. */
  async function ask(body: Parameters<HostedRequest>[0]): Promise<HostedDomains | undefined> {
    let answer: unknown;
    try { answer = await request(body); }
    catch (error) {
      if (!(error instanceof HostingRefusal)) throw new AppBridgeError('hostingUnreachable');
      if (error.code && REFUSED[error.code]) throw new AppBridgeError('domainRefused', REFUSED[error.code]);
      if (error.status === 404 || error.status === 405) return undefined;
      throw new AppBridgeError('hostingUnreachable');
    }
    const parsed = reply.safeParse(answer);
    if (!parsed.success) throw new AppBridgeError('hostingUnreachable');
    return parsed.data;
  }

  return {
    /** Whether the controller took the change; false leaves it to this machine. */
    async change(ctx: Context, id: string, input: { action: 'add' | 'remove'; route: string; host: string }): Promise<boolean> {
      // The controller knows an app by its first public route.
      if ((await listDomains(ctx, id)).routes[0]?.name !== input.route) return false;
      if (input.action === 'add') return !!await ask({ app: id, action: 'add', hostname: input.host });
      const known = await ask({ app: id });
      if (!known?.domains.some(domain => domain.hostname === input.host)) return false;
      await ask({ app: id, action: 'remove', hostname: input.host });
      return true;
    },

    async status(ctx: Context, id: string, check?: { host: string }, look = domainsStatus): Promise<DomainsStatus> {
      let known = await ask({ app: id });
      if (!known) return look(ctx, id);
      if (check && known.domains.some(domain => domain.hostname === check.host)) known = await ask({ app: id, action: 'check', hostname: check.host }) ?? known;
      const { address, limit, used, domains } = known;
      const [app, { routes }] = await Promise.all([ctx.app(id), listDomains(ctx, id)]);
      const route = routes[0]!.name;
      const owned = domains.map(({ hostname: host, target, state, problem, detail, paused, step, proxied, checkedAgo }): DomainStatus => ({
        route, host, url: `https://${host}`, state,
        ...(problem ? { problem } : {}), ...(paused ? { paused: true as const } : {}),
        ...(state === 'connecting' && step ? { step } : {}), ...(problem === 'record_hidden' && proxied ? { proxied: true as const } : {}),
        ...(typeof checkedAgo === 'number' ? { checkedAgo } : checkedAgo === null ? { looking: true as const } : {}),
        ...(problem && detail && RECORD_PROBLEMS.has(problem) && /^[a-z0-9.:-]{1,253}$/.test(detail) ? { found: detail } : {}),
        ...(state !== 'live' && state !== 'removing' && problem !== 'bare_domain' ? { records: [{ type: 'CNAME' as const, name: host, value: target }] } : {}),
      }));
      const names = new Set(owned.map(({ host }) => host));
      const here = routes.flatMap(({ name, domains: hosts }) => hosts.map(host => ({ route: name, host })));
      const given: DomainStatus[] = !address ? []
        : here.some(({ host }) => host === address) ? [{ route, host: address, url: `https://${address}`, state: 'live', given: true }]
        : await hadHostedAddress(oma, app) ? [] : [{ route, host: address, url: `https://${address}`, state: 'connecting', given: true }];
      const unknown = here.filter(({ host }) => host !== address && !names.has(host))
        .map((item): DomainStatus => ({ ...item, state: 'broken', problem: 'not_connected' }));
      return { mode: 'cloud', domains: [...given, ...owned, ...unknown], own: { limit, used } };
    },
  };
}

/** The hosting controller's list for an enrolled installation. */
export function enrolledDomains(ctx: Context) {
  if (!ctx.namespace) return undefined;
  const oma = join(ctx.home, '..');
  return readHostingEnrollment(oma) ? hostedDomains(oma) : undefined;
}
