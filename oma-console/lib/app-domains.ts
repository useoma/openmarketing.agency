/**
 * An app's web addresses in words: how far each domain is, what its owner can do about it, and the DNS record to add.
 * The host does the looking (oma-cli's domain-status.ts); self-hosted installations and ones with a hosting
 * controller answer in the same shape, so the Domains dialog reads the same for both.
 */

import type { AppDomainsStatus, AppDomainStatus, DomainRecord } from "./apps";

export type DomainTone = "good" | "busy" | "plain" | "warn";
/** What helps under the sentence: the DNS record, the settings of a Cloudflare tunnel, or a command for the server. */
export type DomainHelp = { kind: "records"; records: DomainRecord[] } | { kind: "tunnel"; service: string } | { kind: "command"; command: string };
/** One of the three things between adding a domain and visitors opening it, on a hosting service. */
export type DomainStep = { label: string; state: "done" | "now" | "next" };
export type DomainView = { tone: DomainTone; label: string; note: string; help?: DomainHelp; steps?: DomainStep[] };

/** Endings such as `co.uk`, under which `customer.co.uk` is a domain of its own. */
const SHARED_ENDING = /^(?:ac|co|com|edu|gob|gov|net|or|org)\.[a-z]{2}$/;
const HOSTNAME = /^(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/;

/** What someone typed or pasted (`https://Blog.Example.com/`) as a hostname; null when it isn't one. */
export function cleanDomain(value: string): string | null {
  const text = value.trim().replace(/^https?:\/\//i, "").replace(/[/?#].*$/, "").replace(/\.$/, "");
  if (!text || /[\s:@*]/.test(text)) return null;
  const host = URL.parse(`http://${text}`)?.hostname ?? "";
  return HOSTNAME.test(host) && !/^[\d.]+$/.test(host) ? host : null;
}

/** The name in front of the owner's domain: `blog` of `blog.example.com`, nothing for `example.com` itself. */
export function recordName(host: string): { short?: string; domain: string } {
  const labels = host.split(".");
  const own = labels.length > 2 && SHARED_ENDING.test(labels.slice(-2).join(".")) ? 3 : 2;
  return { ...(labels.length > own ? { short: labels.slice(0, -own).join(".") } : {}), domain: labels.slice(-own).join(".") };
}

/** Something may still change by itself, so the page keeps looking. */
export const domainsMoving = (status?: AppDomainsStatus) =>
  status?.domains.some(({ state, paused, problem }) => !["live", "private"].includes(state) && !paused && problem !== "not_connected") ?? false;

type Around = Pick<AppDomainsStatus, "mode" | "server" | "service"> & { app: string };

function help({ host, records }: AppDomainStatus, { mode, service }: Around): DomainHelp | undefined {
  if (records?.length) return { kind: "records", records };
  if (mode === "tunnel" && service) return { kind: "tunnel", service };
  if (mode === "oma-tunnel") return { kind: "command", command: `sudo oma tunnel sync --publish ${host} --apply` };
  if (mode === "controller") return { kind: "command", command: "oma console provision" };
}

/**
 * On a hosting service everything after the DNS record happens elsewhere, so its owner sees how far that is. Nothing
 * for a domain that is live, on its way out or held up: its sentence says what matters then.
 */
function steps({ state, problem, step, given, paused }: AppDomainStatus, app: string): DomainStep[] | undefined {
  if (given || paused || state !== "waiting" && (state !== "connecting" || problem)) return;
  if (state === "waiting" && problem && !["record_missing", "record_elsewhere", "record_hidden", "unknown"].includes(problem)) return;
  const now = state === "waiting" ? 0 : step === "app" ? 2 : 1;
  return ["DNS record", "Secure connection", `Open ${app}`].map((label, index) => ({ label, state: index < now ? "done" : index === now ? "now" : "next" }));
}

/** When a hosting service last looked, in words that don't change with every second. */
export function lastLook({ checkedAgo, looking, state, paused }: AppDomainStatus): string | undefined {
  if (paused || !["waiting", "broken"].includes(state)) return;
  if (looking) return "OMA is looking at your record now.";
  if (checkedAgo === undefined) return;
  const minutes = Math.round(checkedAgo / 60), hours = Math.round(minutes / 60);
  const ago = minutes < 1 ? "less than a minute ago" : minutes < 60 ? `${minutes} minute${minutes === 1 ? "" : "s"} ago` : hours === 1 ? "about an hour ago" : `about ${hours} hours ago`;
  return `Last checked ${ago}. OMA keeps checking by itself.`;
}

/** What "Check now" found, for a hosting service's domain. Without it, a record that still isn't right looks as if nothing happened. */
export function checkResult({ state, problem, found, proxied }: AppDomainStatus): string {
  if (state === "live") return "Checked just now: it’s live.";
  if (problem === "record_missing" || state === "waiting" && !problem) return "Checked just now: the record isn’t there yet. It can take a few minutes.";
  if (problem === "record_elsewhere") return `Checked just now: the domain still leads to ${found ?? "another place"}.`;
  if (problem === "record_hidden") return proxied ? "Checked just now: Cloudflare’s proxy is still on." : "Checked just now: other records are still in the way.";
  if (state === "connecting" && !problem) return "Checked just now: your record is right. The rest happens by itself.";
  return "Checked just now. OMA keeps trying by itself.";
}

/**
 * Where a check of one domain is, on a hosting service. `since`: when its owner asked, so that an older look isn't
 * taken for the answer. `at`: when this was said. `of`: how the domain stood then.
 */
export type DomainCheck = { host: string } & ({ state: "running" } | { state: "done"; text: string; of: string; at: number }
  | { state: "late"; since: number } | { state: "failed"; since: number; at: number } | { state: "refused"; text: string; at: number });
/** How long "just now" is true, and how long a late answer is waited for. */
const JUST_NOW_MS = 60_000;
const standing = ({ state, problem, step, found, looking }: AppDomainStatus) => [state, problem, step, found, looking].join(" ");

/** What a check's own answer says. It comes without a result when the look took too long. */
export function checkAnswer(domain: AppDomainStatus, since: number, now: number): DomainCheck {
  const { host, looking } = domain;
  return looking ? { host, state: "late", since } : { host, state: "done", text: checkResult(domain), of: standing(domain), at: now };
}

/** What is left to say about a check once the list was read again. A late one ends with its result, or with a failure after a while. */
export function afterLook(check: DomainCheck | undefined, domains: AppDomainStatus[], now: number): DomainCheck | undefined {
  if (!check || check.state === "running") return check;
  const domain = domains.find(({ host }) => host === check.host);
  if (!domain) return;
  if (check.state === "late" || check.state === "failed") {
    // Whole seconds, so a look right after the click may seem up to one older.
    const looked = domain.state === "live" || domain.checkedAgo !== undefined && (domain.checkedAgo - 1) * 1000 <= now - check.since;
    if (looked) return checkAnswer(domain, check.since, now);
    if (check.state === "late") return now - check.since < JUST_NOW_MS ? check : { ...check, state: "failed", at: now };
  }
  return now - check.at < JUST_NOW_MS ? check : undefined;
}

/** The sentence on the domain's card. An answer stays only while the domain still is as it said. */
export function checkText(check: DomainCheck | undefined, domain: AppDomainStatus): string | undefined {
  switch (check?.state) {
    case "running": return "Looking up your domain. This takes a few seconds.";
    case "late": return "This takes a little longer. The result shows here by itself.";
    case "failed": return "OMA didn’t get an answer. Try again in a minute.";
    case "refused": return check.text;
    case "done": return check.of === standing(domain) ? check.text : undefined;
  }
}

export function domainView(domain: AppDomainStatus, around: Around): DomainView {
  const view = describe(domain, around);
  const shown = around.mode === "cloud" ? steps(domain, around.app) : undefined;
  return shown ? { ...view, steps: shown } : view;
}

function describe(domain: AppDomainStatus, around: Around): DomainView {
  const { mode, app, server } = around;
  const cloud = mode === "cloud";
  const missing = help(domain, around);
  const view = (tone: DomainTone, label: string, note: string, withHelp = false): DomainView => ({ tone, label, note, ...(withHelp && missing ? { help: missing } : {}) });

  if (domain.state === "live") {
    return view("good", "Live", domain.given ? `The address OMA gave ${app}.`
      : domain.confirmed ? "You checked that this opens. OMA can’t see it from your server." : mode === "public-http" ? `Opens ${app}, without encryption.` : `Opens ${app}.`);
  }
  if (domain.state === "private") {
    return view("plain", "Saved", mode === "local" ? "Starts working once OMA is open to the web." : "Works only on your server and its own network.");
  }
  if (domain.state === "removing") return view("busy", "Being removed", `This takes a minute. ${app} keeps its other addresses.`);
  if (domain.paused) return view("warn", "Not found", "OMA looked for this record for a week and stopped. Add it, then press Check now.", true);

  switch (domain.problem) {
    case "record_elsewhere":
      return view("warn", "Change the record", `This domain leads to ${domain.found ?? "another place"} now. Change its record to this one:`, true);
    case "record_hidden":
      if (domain.proxied) return view("warn", "Turn off the proxy", "Cloudflare’s proxy, the orange cloud, hides this record. Open the record in Cloudflare, switch “Proxied” to “DNS only”, and save.", true);
      return view("warn", "Change the record", "Remove this domain’s other records and add this one. In Cloudflare, set it to “DNS only”.", true);
    case "bare_domain":
      return view("warn", "Can’t be used", `Put a name in front of it. Remove this one, then add www.${domain.host} instead.`);
    case "moving":
      return view("busy", "Setting up", "Your record is right. The domain is moving here from another workspace, which takes a few minutes.");
    case "certificate":
      if (mode === "external") return view("warn", "Almost there", "Your own web server answers, but its certificate doesn’t cover this domain. Add one for it there.");
      return view("warn", "Taking longer", cloud ? "Your record is right, but the secure connection takes longer than usual. OMA keeps trying."
        : "Your record is right, but OMA can’t get a certificate for this domain yet. Check that ports 80 and 443 of your server are open. OMA keeps trying.");
    case "caa":
      return view("warn", "Not allowed yet", "This domain only allows certain certificate companies, in its CAA records. Allow letsencrypt.org, pki.goog and ssl.com there, or remove those records.");
    case "app_missing":
      return view("warn", "Not working", `${app} isn’t installed any more. Install it again to use this domain.`);
    case "app_stopped":
      return view("warn", "Waiting", `${app} is stopped. Start it, and OMA finishes this domain by itself.`);
    case "name_in_use":
      return view("warn", "Already used", "Another app here uses this domain. Remove it there first.");
    case "machine":
    case "service":
      return view("warn", domain.state === "broken" ? "Not working" : "Held up", "Something went wrong on our side. OMA tries again by itself.");
    case "not_reached": {
      const port = URL.parse(domain.url ?? "")?.port;
      return view("warn", "No answer", mode === "external" ? "The record is right, but nothing answered there. Check that your own web server is running and open to visitors."
        : `The record is right, but your server didn’t answer. Check that its firewall lets in ${port ? `port ${port}` : mode === "public-http" ? "port 80" : "ports 80 and 443"}.`);
    }
    case "not_passed_on":
      if (mode === "external") return view("warn", "Almost there", `Your own web server answers, but doesn’t pass this domain on to OMA. Set it up there the same way as ${server ?? "the Console"}.`);
      if (mode === "tunnel") return view("warn", "Almost there", "Cloudflare answers, but doesn’t send this domain to OMA yet. Check these settings in your tunnel:", true);
      return missing ? view("warn", "Almost there", "Run this on your server to publish it:", true)
        : view("busy", "Almost there", `Your server answers, but doesn’t show ${app} here yet. This can take a minute.`);
    case "not_published":
      return view("plain", "One step left", "Run this on your server to publish it:", true);
    case "not_connected":
      return view("warn", "Not connected", "Your hosting doesn’t know this domain, so it leads nowhere. You can remove it.");
    case "unknown":
      return view("plain", "Not checked", "OMA couldn’t look this domain up just now. It tries again by itself.", true);
  }
  if (domain.state === "connecting") {
    return view("busy", "Setting up", domain.given ? "OMA is setting this address up. It takes about a minute."
      : domain.step === "app" ? `The connection is secure. OMA is opening ${app} here, which takes less than a minute.`
      : `Your record is right. OMA is making the connection secure, which ${cloud ? "usually takes 1 to 2 minutes" : "takes a few minutes"}.`);
  }
  if (domain.state === "broken") {
    return view("warn", "Not working", domain.problem === "record_missing" ? "This domain’s record is gone. Add it again and the domain comes back:" : "OMA is checking this domain again.", true);
  }
  const next = mode === "tunnel" ? "Add the domain to your tunnel in Cloudflare:"
    : missing?.kind === "command" ? "Run this on your server to publish it:"
    : missing ? "Add this record where you manage the domain, such as GoDaddy, Namecheap or Cloudflare:" : "Add an A record for this domain that leads to your server’s IP address.";
  return view("plain", "One step left", next, true);
}
