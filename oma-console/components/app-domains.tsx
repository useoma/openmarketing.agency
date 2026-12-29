/**
 * An app's web addresses (Settings → Apps → Domains): each domain with how far it is, the one thing its owner still
 * has to do, and a field to add another. The same dialog serves a self-hosted OMA and one on a hosting service;
 * lib/apps/app-domains.ts has the words. It looks again by itself while something can still change. On a hosting
 * service nearly all of the work happens elsewhere, so there each domain also shows its steps and what a check found.
 */

"use client";

import { ArrowUpRight, Check, Copy, LoaderCircle } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from "react";

import { HarborDialog, Cushion } from "@/components/design-system";
import { checkResult, cleanDomain, LATE, lookedJustNow, domainsMoving, domainView, lastLook, recordName, type DomainHelp, type DomainStep } from "@/lib/app-domains";
import type { AppDomainChange, AppDomains, AppDomainsStatus, AppDomainStatus, LocalApp } from "@/lib/apps";
import { appsClient, AppsApiError, appsError } from "@/lib/apps-client";
import { usePublicAccessPolling } from "@/lib/public-access-polling";
import { SectionSkeleton } from "@/components/skeleton-parts";

const TUNNELS_URL = "https://dash.cloudflare.com/?to=/:account/tunnels";

/** A value to take elsewhere, with its own copy button. */
function CopyValue({ label, value, bare = false }: { label: string; value: string; bare?: boolean }) {
  const [copied, setCopied] = useState(false);
  const text = useRef<HTMLElement>(null);
  async function copy() {
    let done = true;
    try { await navigator.clipboard.writeText(value); }
    catch {
      // Browsers have no clipboard on plain http. The older way copies the selected text, or at least leaves it selected.
      if (text.current) window.getSelection()?.selectAllChildren(text.current);
      done = document.execCommand("copy");
    }
    setCopied(done);
    if (done) window.setTimeout(() => setCopied(false), 2000);
  }
  return <div className="domain-value" data-bare={bare || undefined}>
    <dt className={bare ? "sr-only" : undefined}>{label}</dt>
    <dd><code ref={text}>{value}</code>
      <button type="button" className="domain-copy" onClick={() => void copy()} aria-label={`Copy ${label.toLowerCase()} ${value}`}>
        {copied ? <Check size={14} strokeWidth={2.6} aria-hidden="true" /> : <Copy size={14} strokeWidth={2.2} aria-hidden="true" />}{copied ? "Copied" : "Copy"}
      </button></dd>
  </div>;
}

function DomainHelpBox({ host, help }: { host: string; help: DomainHelp }) {
  if (help.kind === "command") return <dl className="domain-help"><CopyValue label="Command" value={help.command} bare /></dl>;
  if (help.kind === "tunnel") return <div className="domain-help">
    <p>Open your tunnel, choose <strong>Routes</strong>, <strong>Add route</strong>, <strong>Published application</strong>, and enter:</p>
    <dl><CopyValue label="Hostname" value={host} /><CopyValue label="Service" value={help.service} /></dl>
    <p>Leave everything else empty. Cloudflare then makes the DNS record itself.</p>
    <p><a href={TUNNELS_URL} target="_blank" rel="noopener noreferrer">Open Cloudflare Tunnels <ArrowUpRight size={14} strokeWidth={2.6} aria-hidden="true" /></a></p>
  </div>;
  const { short, domain } = recordName(host);
  return <div className="domain-help">
    {help.records.map(({ type, name, value }) => <dl key={value}>
      <div className="domain-value"><dt>Type</dt><dd><code>{type}</code></dd></div>
      <CopyValue label="Name" value={name} />
      <CopyValue label="Value" value={value} />
    </dl>)}
    <p>{short ? <>If your provider already adds “.{domain}” to the name, enter only <strong>{short}</strong>.</>
      : <>Many providers want <strong>@</strong> as the name here.</>} You can close this window: OMA looks for the record by itself.</p>
  </div>;
}

const STEP_STATE = { done: "done", now: "in progress", next: "to come" } as const;
/** `busy`: this step goes on by itself. The DNS record is the owner's to add, so nothing turns there. */
function DomainSteps({ steps, busy }: { steps: DomainStep[]; busy: boolean }) {
  return <ol className="domain-steps">
    {steps.map(({ label, state }) => <li key={label} data-state={state} aria-current={state === "now" ? "step" : undefined}>
      <span aria-hidden="true">{state === "done" ? <Check size={12} strokeWidth={3.2} /> : state === "now" && busy ? <LoaderCircle className="domain-spin" size={14} strokeWidth={2.6} /> : <i />}</span>
      {label}<span className="sr-only">, {STEP_STATE[state]}</span>
    </li>)}
  </ol>;
}

/** Where a check of one domain is, on a hosting service. `of`: how the domain stood when the answer came, `at`. `late` and `failed` last until the next look. */
export type DomainCheck = { host: string } & ({ state: "running" } | { state: "done"; text: string; of: string; at: number } | { state: "late" | "failed"; text: string });
/** "Checked just now" is true for so long; after that the card says when OMA last looked. */
const JUST_NOW_MS = 60_000;
/** An answer stays only while the domain still is as it said. */
const standing = (domain?: AppDomainStatus) => domain ? [domain.state, domain.problem, domain.step, domain.found, domain.looking].join(" ") : "";

function CheckLine({ check, domain }: { check?: DomainCheck; domain: AppDomainStatus }) {
  const text = check?.state === "running" ? "Looking up your domain. This takes a few seconds."
    : check && (check.state !== "done" || check.of === standing(domain)) ? check.text : undefined;
  const look = lastLook(domain);
  return <>
    <p className={text ? "domain-checked" : "sr-only"} data-tone={check?.state === "failed" ? "warn" : undefined} role="status">{text}</p>
    {!text && look && <p className="domain-checked">{look}</p>}
  </>;
}

type Row = { route: string; host: string; status?: AppDomainStatus };
/**
 * What the host last said about each domain, which names them all. Only before it has looked, or when it couldn't, the
 * machine's own list adds the rest: that list still has a removed domain for a while.
 */
function rowsOf(domains: AppDomains, status: AppDomainsStatus | undefined, failed: boolean): Row[] {
  const known = status?.domains ?? [];
  const said = known.map((item) => ({ route: item.route, host: item.host, status: item }));
  if (status && !failed) return said;
  return [...said,
    ...domains.routes.flatMap(({ name, domains: hosts }) => hosts.filter((host) => !known.some((item) => item.host === host)).map((host) => ({ route: name, host })))];
}

function DomainCard({ row, status, app, failed, editable, disabled, check, onCheck, onChange }: {
  row: Row; status?: AppDomainsStatus; app: string; failed: boolean; editable: boolean; disabled: boolean;
  check?: DomainCheck;
  onCheck: (row: Row) => void;
  onChange: (change: AppDomainChange) => Promise<boolean>;
}) {
  const [leaving, setLeaving] = useState(false);
  const { route, host, status: domain } = row;
  const view = domain && status ? domainView(domain, { ...status, app })
    : failed ? { tone: "plain" as const, label: "Not checked", note: "OMA couldn’t look at this domain just now.", help: undefined }
    : { tone: "busy" as const, label: "Checking", note: "One moment…", help: undefined };
  const live = domain?.state === "live", cloud = status?.mode === "cloud", checking = check?.state === "running";
  const settled = !domain || live || domain.state === "private" || domain.state === "removing" || domain.problem === "bare_domain" || domain.problem === "not_connected";
  const url = domain?.url ?? `https://${host}`;
  // The address a hosting service gave the app stays: the owner's own domains lead to it. Unchecked, it could be any.
  const remove = editable && domain && !domain.given && domain.state !== "removing"
    && <button type="button" className="ds-quiet" data-tone="danger" disabled={disabled} aria-label={`Remove ${host}`} onClick={() => setLeaving(true)}>Remove</button>;
  return <li className="domain" data-tone={view.tone}>
    <div className="domain-top">
      {live ? <a className="domain-name" href={url} target="_blank" rel="noopener noreferrer">{host}<ArrowUpRight size={15} strokeWidth={2.4} aria-hidden="true" /><span className="sr-only"> (opens in a new tab)</span></a>
        : <strong className="domain-name">{host}</strong>}
      <span className="ds-status" data-tone={view.tone}><i aria-hidden="true" />{view.label}</span>
    </div>
    {!leaving && <div className="domain-note"><p>{view.note}</p>{settled && remove}</div>}
    {"steps" in view && view.steps && !leaving && <DomainSteps steps={view.steps} busy={domain?.state === "connecting"} />}
    {view.help && !leaving && <DomainHelpBox host={host} help={view.help} />}
    {leaving && <div className="domain-leave" role="group" aria-label={`Remove ${host}`}>
      <p>{live ? `Remove it? ${host} stops opening ${app}.` : `Remove ${host}?`}</p>
      <Cushion type="button" size="xs" disabled={disabled} onClick={() => setLeaving(false)}>Keep</Cushion>
      <Cushion type="button" size="xs" tone="coral" disabled={disabled}
        onClick={() => void onChange({ action: "remove", route, host }).then(() => setLeaving(false))}>Remove</Cushion>
    </div>}
    {!leaving && !settled && <div className="domain-actions">
      <button type="button" className="ds-quiet" data-tone="link" disabled={disabled} aria-busy={checking || undefined} onClick={() => onCheck(row)}>
        {checking ? <><LoaderCircle className="domain-spin" size={14} strokeWidth={2.6} aria-hidden="true" />Checking…</> : "Check now"}</button>
      {editable && domain?.revision && <button type="button" className="ds-quiet" disabled={disabled}
        title={`Opened ${host} yourself and saw ${app}? Then OMA stops checking it.`}
        onClick={() => void onChange({ action: "confirm-public-access", route, host, revision: domain.revision! })}>It opens for me</button>}
      {remove}
    </div>}
    {!leaving && !settled && cloud && domain && <CheckLine check={check} domain={domain} />}
  </li>;
}

function AddDomain({ route, named, disabled, first, limit, onChange }: {
  route: string; named: boolean; disabled: boolean; first: boolean; limit?: AppDomainsStatus["own"];
  onChange: (change: AppDomainChange) => Promise<boolean>;
}) {
  const id = useId();
  const [problem, setProblem] = useState<string>();
  async function add(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const host = cleanDomain(String(new FormData(form).get("host") ?? ""));
    setProblem(host ? undefined : "Enter a domain like blog.example.com.");
    if (host && await onChange({ action: "add", route, host })) form.reset();
  }
  return <form className="domain-add" onSubmit={(event) => void add(event)}>
    <label htmlFor={id}>{first ? "Use your own domain" : "Add another domain"}{named && ` for ${route}`}</label>
    <div className="ds-inline">
      <input className="ds-input" id={id} name="host" type="text" inputMode="url" placeholder="blog.example.com" maxLength={300} autoCapitalize="none"
        autoComplete="off" spellCheck={false} required disabled={disabled} aria-invalid={problem ? true : undefined} aria-describedby={`${id}-note`}
        onChange={() => setProblem(undefined)} />
      <Cushion type="submit" tone="navy" size="control" disabled={disabled}>Add</Cushion>
    </div>
    <p id={`${id}-note`} className={problem ? "ds-problem" : "ds-note"}>{problem ?? (limit ? `Start it with a name such as www or blog. ${limit.used} of ${limit.limit} used.` : "Any domain you own. OMA then shows you what to do next.")}</p>
  </form>;
}

/** What stands between this app and its visitors, whatever domain it has. */
function Notice({ children }: { children: ReactNode }) {
  return <div className="domain-notice" role="note">{children}</div>;
}

export function AppDomainsView({ app, stopped = false, domains, status, failed = false, disabled = false, check, onCheck, onChange }: {
  app: string; stopped?: boolean; domains: AppDomains; status?: AppDomainsStatus;
  /** The host couldn't look at the domains just now. What it said before still stands. */
  failed?: boolean;
  disabled?: boolean;
  /** The last check someone asked for, which its domain's card reports. Only on a hosting service. */
  check?: DomainCheck;
  onCheck: (row: { route: string; host: string }) => void;
  onChange: (change: AppDomainChange) => Promise<boolean>;
}) {
  const { routes, editable = true } = domains;
  if (!routes.length) return <p className="ds-note">This app is only for your agents, so it has no web address.</p>;
  const rows = rowsOf(domains, status, failed);
  const cloud = status?.mode === "cloud";
  const own = status?.own;
  const full = own !== undefined && own.used >= own.limit;
  // A hosting service knows an app by its first address.
  const open = routes.filter((_, index) => !cloud || index === 0);
  return <div className="domains">
    {stopped && <Notice><p><strong>{app} is stopped.</strong> Start it so that its addresses open.</p></Notice>}
    {status?.mode === "local" && <Notice>
      <p><strong>OMA is private right now.</strong> Only your server can open {app}. Open OMA to the web first, then your own domain works.</p>
      <Cushion asChild size="xs"><Link href="/settings/hosting">Open OMA to the web</Link></Cushion>
    </Notice>}
    {!editable && <p className="ds-note">Domains can’t be changed here. Whoever runs this server turned that off.</p>}
    {routes.map(({ name, host }) => {
      const mine = rows.filter((row) => row.route === name);
      const named = routes.length > 1;
      return <section key={name} className="domain-route" aria-label={named ? `Domains for ${name}` : "Domains"}>
        {named && <h3 className="ds-group-title">{name}</h3>}
        {mine.length > 0 ? <ul role="list">
          {mine.map((row) => <DomainCard key={row.host} row={row} status={status} app={app} failed={failed} editable={editable} disabled={disabled}
            check={check?.host === row.host ? check : undefined} onCheck={onCheck} onChange={onChange} />)}
        </ul> : !cloud && status?.mode !== "local" && <p className="domain-empty"><strong>Only your server can open {app} so far</strong>, at {host}. Add your own domain to open it from anywhere.</p>}
        {editable && open.some((route) => route.name === name) && !full
          && <AddDomain route={name} named={named} disabled={disabled} first={!mine.some(({ status: item }) => !item?.given)} limit={own} onChange={onChange} />}
      </section>;
    })}
    {editable && full && <p className="ds-note">{own.limit ? `You’re using ${own.limit === 1 ? "your one domain" : `all ${own.limit} of your domains`}. Remove one to add another.`
      : "Your hosting doesn’t offer your own domains yet."}</p>}
  </div>;
}

export function AppDomainsDialog({ app, onClose, restoreFocus }: {
  app: Pick<LocalApp, "app_id" | "name"> & { deployment?: Pick<NonNullable<LocalApp["deployment"]>, "state"> | null };
  onClose: () => void;
  restoreFocus: () => void;
}) {
  const [domains, setDomains] = useState<AppDomains>();
  const [status, setStatus] = useState<AppDomainsStatus>();
  const [failed, setFailed] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string>();
  const [notice, setNotice] = useState<string>();
  const [asked, setAsked] = useState<DomainCheck>();
  const { app_id, name } = app;
  const known = useRef<AppDomainsStatus>(undefined);

  const readStatus = useCallback((signal?: AbortSignal) => appsClient.domainsStatus({ app_id }, signal), [app_id]);
  const accept = useCallback((next: AppDomainsStatus) => {
    const before = known.current;
    const arrived = next.domains.find(({ host, state }) => state === "live" && before?.domains.some((item) => item.host === host && item.state !== "live"));
    known.current = next;
    setStatus(next);
    setFailed(false);
    // What this list says now is newer than an answer that didn't come, or one from a while ago.
    const now = Date.now();
    setAsked((current) => !current || current.state === "running" || current.state === "done" && now - current.at < JUST_NOW_MS ? current : undefined);
    if (arrived) setNotice(`${arrived.host} is live.`);
    return domainsMoving(next);
  }, []);
  const checking = asked?.state === "running";
  const cancelPolling = usePublicAccessPolling(!saving && !checking && (domainsMoving(status) || failed), readStatus, accept);

  const look = useCallback(async (signal?: AbortSignal) => {
    try {
      const next = await readStatus(signal);
      if (!signal?.aborted) accept(next);
    } catch { if (!signal?.aborted) setFailed(true); }
  }, [accept, readStatus]);
  const load = useCallback(async (signal?: AbortSignal) => {
    setError(undefined);
    // The list shows at once; looking at each domain takes longer.
    const looking = look(signal);
    try {
      const next = await appsClient.domains({ app_id }, signal);
      if (!signal?.aborted) setDomains(next);
    } catch (err) {
      if (!signal?.aborted) setError(appsError(err, "Couldn’t load the domains. Try again."));
    }
    await looking;
  }, [app_id, look]);

  useEffect(() => {
    const controller = new AbortController();
    const timer = window.setTimeout(() => void load(controller.signal), 0);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [load]);

  async function act(run: () => Promise<string | undefined>, fallback: string) {
    if (saving) return false;
    cancelPolling();
    setSaving(true);
    setAsked(undefined);
    setError(undefined);
    setNotice(undefined);
    try { setNotice(await run()); return true; }
    catch (err) { setError(appsError(err, fallback)); return false; }
    finally { setSaving(false); }
  }
  const change = (input: AppDomainChange) => act(async () => {
    const next = await appsClient.changeDomain(app, input);
    // On a hosting service a new domain is on its list first, and on this machine once it works.
    await look();
    setDomains(next);
    return input.action === "add" ? `${input.host} added.` : input.action === "remove" ? `${input.host} removed.` : `${input.host} is marked as live.`;
  }, "Couldn’t save that. Try again.");
  /**
   * On a hosting service the answer waits for the look itself, a few seconds, and stands on the domain's own card. Its
   * list is read again when the answer is lost, as the look goes on without it.
   */
  async function checkHosted({ route, host }: { route: string; host: string }) {
    if (saving || checking) return;
    cancelPolling();
    setError(undefined);
    setNotice(undefined);
    setAsked({ host, state: "running" });
    const answer = (next: AppDomainsStatus, lost = false) => {
      accept(next);
      const domain = next.domains.find((item) => item.host === host);
      setAsked(domain && (lost && !lookedJustNow(domain) ? { host, state: "late", text: LATE } : { host, state: "done", text: checkResult(domain), of: standing(domain), at: Date.now() }));
    };
    try { answer(await appsClient.checkDomain(app, { action: "check", route, host })); }
    catch (err) {
      try { answer(await readStatus(), true); }
      // Only a refusal is written for the owner here; the rest is about the server, which the hosting service runs.
      catch { setAsked({ host, state: "failed", text: err instanceof AppsApiError && err.status === 422 ? err.message : "OMA couldn’t check this just now. It tries again by itself." }); }
    }
  }
  const check = ({ route, host }: { route: string; host: string }) => status?.mode === "cloud" ? checkHosted({ route, host }) : act(async () => {
    const next = await appsClient.checkDomain(app, { action: "check", route, host });
    accept(next);
    return next.domains.some((item) => item.host === host && item.state === "live") ? `${host} is live.` : "Checked just now.";
  }, "Couldn’t check that domain. Try again.");

  return <HarborDialog title={<>Domains for {name}</>} busy={saving} onClose={onClose}
    onCloseAutoFocus={(event) => { event.preventDefault(); restoreFocus(); }}
    description={`The web addresses that open ${name}.`}>
    {!domains && !error && <SectionSkeleton label="Loading domains…" count={2} bare />}
    {domains && <AppDomainsView app={name} stopped={app.deployment?.state === "stopped"} domains={domains} status={status} failed={failed}
      disabled={saving || checking} check={asked} onCheck={(row) => void check(row)} onChange={change} />}
    {error && <p className="ds-problem" role="alert">{error}</p>}
    <div className="ds-dialog-foot">
      <p className={saving || notice ? "ds-saved" : "sr-only"} role="status">{saving ? "One moment…" : notice}</p>
      {!domains && error && <Cushion type="button" size="control" onClick={() => void load()}>Try again</Cushion>}
      <Cushion type="button" size="control" disabled={saving} onClick={onClose}>Done</Cushion>
    </div>
  </HarborDialog>;
}
