import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { AppDomainsView } from "../components/app-domains";
import { afterLook, checkAnswer, checkResult, checkText, cleanDomain, domainsMoving, domainView, lastLook, recordName, type DomainCheck } from "../lib/app-domains";
import { appDomainsStatus, type AppDomains, type AppDomainsStatus, type AppDomainStatus } from "../lib/apps";

const HOST = "blog.example.test", SERVER = "console.example.test", GIVEN = "wordpress-k3x9.apps.example.test", REVISION = "a".repeat(64);
type Mode = AppDomainsStatus["mode"];
const domain = (extra: Partial<AppDomainStatus>): AppDomainStatus => ({ route: "web", host: HOST, url: `https://${HOST}`, state: "waiting", ...extra });
const status = (mode: Mode, domains: AppDomainStatus[], extra: Partial<AppDomainsStatus> = {}) => appDomainsStatus.parse({ mode, server: SERVER, domains, ...extra });
const listed = (domains: string[], editable?: boolean): AppDomains => ({ routes: [{ name: "web", host: "wordpress.localhost", domains }], ...(editable === undefined ? {} : { editable }) });
const render = (domains: AppDomains, looked?: AppDomainsStatus, extra: { failed?: boolean; stopped?: boolean; disabled?: boolean; check?: DomainCheck } = {}) => renderToStaticMarkup(
  createElement(AppDomainsView, { app: "WordPress", domains, status: looked, onCheck: () => {}, onChange: async () => true, ...extra }));
const one = (mode: Mode, item: AppDomainStatus, extra: Partial<AppDomainsStatus> = {}) => render(listed([item.host]), status(mode, [item], extra));
const record = (value: string) => [{ type: "CNAME" as const, name: HOST, value }];
const JARGON = /alias|traefik|route|provision(?!\b)|ingress|listener|verif|upstream|tunnel/i;

test("a self-hosted domain without a record shows the exact one to add, without needing Cloudflare", () => {
  for (const mode of ["direct", "external"] as const) {
    const html = one(mode, domain({ problem: "record_missing", records: record(SERVER), revision: REVISION }));
    assert.match(html, /One step left/);
    assert.match(html, /<dt>Type<\/dt><dd><code>CNAME<\/code>/);
    assert.match(html, new RegExp(`aria-label="Copy name ${HOST}"`));
    assert.match(html, new RegExp(`aria-label="Copy value ${SERVER}"`));
    assert.match(html, /already adds “\.example\.test” to the name, enter only <strong>blog<\/strong>/);
    assert.match(html, /Check now/);
    assert.doesNotMatch(html, /dash\.cloudflare\.com/);
    assert.doesNotMatch(html.replace(/<[^>]+>/g, " "), JARGON);
  }
  const bare = one("direct", domain({ host: "example.test", problem: "record_missing", records: [{ type: "A", name: "example.test", value: "192.0.2.5" }] }));
  assert.match(bare, /<code>A<\/code>.*192\.0\.2\.5.*Many providers want <strong>@<\/strong>/);
  assert.match(one("direct", domain({ host: "example.test", problem: "record_missing" })), /Add an A record for this domain that leads to your server’s IP address/);
});

test("on a hosting service the app's own address is there for good, and the owner's domains are added in the same place", () => {
  const given = domain({ host: GIVEN, url: `https://${GIVEN}`, state: "live", given: true });
  const own = { limit: 3, used: 1 };
  const html = render(listed([GIVEN]), status("cloud", [given, domain({ problem: "record_missing", records: record(GIVEN) })], { own }));
  assert.match(html, new RegExp(`href="https://${GIVEN}"`));
  assert.match(html, /The address OMA gave WordPress/);
  assert.doesNotMatch(html, new RegExp(`Remove ${GIVEN}`));
  assert.match(html, new RegExp(`aria-label="Copy value ${GIVEN}"`));
  assert.match(html, new RegExp(`aria-label="Remove ${HOST}"`));
  assert.match(html, /Add another domain.*1 of 3 used/);
  // Neither the private address nor what the owner of a server would do is of use here.
  assert.doesNotMatch(html, /wordpress\.localhost|It opens for me/);
  assert.match(render(listed([GIVEN]), status("cloud", [given], { own: { limit: 3, used: 0 } })), /Use your own domain/);
});

/** The steps as a screen reader has them: "DNS record, done". */
const stepsIn = (html: string) => [...html.matchAll(/<li data-state="(\w+)"[^>]*>(.*?)<\/li>/g)].map(([, state, inner]) => [state, inner.replace(/<[^>]+>/g, "")]);

test("a hosting service's domain shows the way to live, one step after the other", () => {
  const cloud = (extra: Partial<AppDomainStatus>) => one("cloud", domain(extra), { own: { limit: 3, used: 1 } });
  const at = (extra: Partial<AppDomainStatus>) => stepsIn(cloud(extra)).map(([state]) => state).join(" ");
  assert.deepEqual(stepsIn(cloud({ state: "connecting", step: "certificate" })),
    [["done", "DNS record, done"], ["now", "Secure connection, in progress"], ["next", "Open WordPress, to come"]]);
  assert.equal(at({ problem: "record_missing", records: record(GIVEN) }), "now next next");
  // A controller that doesn't name the step.
  assert.equal(at({ state: "connecting" }), "done now next");
  assert.equal(at({ state: "connecting", step: "app" }), "done done now");
  assert.match(cloud({ state: "connecting", step: "certificate" }), /usually takes 1 to 2 minutes/);
  assert.match(cloud({ state: "connecting", step: "app" }), /The connection is secure\. OMA is opening WordPress/);
  // Nothing goes on by itself while the owner has to add the record.
  assert.doesNotMatch(cloud({ problem: "record_missing" }), /domain-spin/);
  assert.match(cloud({ state: "connecting" }), /domain-spin/);
  for (const extra of [{ state: "live" }, { state: "connecting", problem: "caa" }, { state: "connecting", given: true }, { problem: "bare_domain" }, { paused: true }, { state: "broken", problem: "machine" }] as const) {
    assert.equal(at(extra), "", JSON.stringify(extra));
  }
});

test("Cloudflare's proxy is named, with what to switch", () => {
  const html = one("cloud", domain({ problem: "record_hidden", proxied: true, found: "104.21.3.4", records: record(GIVEN) }));
  assert.match(html, /Turn off the proxy/);
  assert.match(html, /switch “Proxied” to “DNS only”/);
  assert.doesNotMatch(html, /Remove this domain’s other records/);
  assert.match(one("cloud", domain({ problem: "record_hidden", found: "192.0.2.9" })), /Remove this domain’s other records/);
});

test("a check says on the domain's own card that it runs, and then what it found", () => {
  const missing = domain({ problem: "record_missing", records: record(GIVEN), checkedAgo: 130 });
  const card = (check?: DomainCheck, item = missing) => render(listed([HOST]), status("cloud", [item]), { check, disabled: check?.state === "running" });
  assert.match(card(), /Last checked 2 minutes ago\. OMA keeps checking by itself/);
  const running = card({ host: HOST, state: "running" });
  assert.match(running, /aria-busy="true"[^>]*>.*Checking…/);
  assert.match(running, /role="status">Looking up your domain/);
  assert.doesNotMatch(running, /Check now|Last checked/);
  const found = checkAnswer(missing, 0, 5_000);
  assert.match(card(found), /role="status">Checked just now: the record isn’t there yet/);
  // It has got on since: what was found then is over.
  const on = card(found, domain({ state: "connecting", step: "certificate" }));
  assert.doesNotMatch(on, /isn’t there yet/);
  assert.match(on, /Your record is right/);
  assert.match(card({ host: HOST, state: "failed", since: 0, at: 0 }), /data-tone="warn" role="status">OMA didn’t get an answer\. Try again in a minute/);
  assert.match(card({ host: HOST, state: "refused", text: "That domain was already removed.", at: 0 }), /data-tone="warn" role="status">That domain was already removed/);
  assert.doesNotMatch(card({ host: "other.example.test", state: "refused", text: "Not this one.", at: 0 }), /Not this one/);
});

test("every answer to a check is a sentence of its own", () => {
  const words = (extra: Partial<AppDomainStatus>) => checkResult(domain(extra));
  assert.match(words({ problem: "record_elsewhere", found: "192.0.2.9" }), /still leads to 192\.0\.2\.9/);
  assert.match(words({ problem: "record_hidden", proxied: true }), /proxy is still on/);
  assert.match(words({ state: "connecting" }), /your record is right/);
  assert.match(words({ state: "live" }), /it’s live/);
  assert.equal(lastLook(domain({ checkedAgo: 20 })), "Last checked less than a minute ago. OMA keeps checking by itself.");
  assert.equal(lastLook(domain({ checkedAgo: 1800 })), "Last checked 30 minutes ago. OMA keeps checking by itself.");
  assert.equal(lastLook(domain({ checkedAgo: 3540 })), "Last checked 59 minutes ago. OMA keeps checking by itself.");
  assert.equal(lastLook(domain({ checkedAgo: 3600 })), "Last checked about an hour ago. OMA keeps checking by itself.");
  assert.equal(lastLook(domain({ checkedAgo: 7200 })), "Last checked about 2 hours ago. OMA keeps checking by itself.");
  assert.equal(lastLook(domain({ looking: true })), "OMA is looking at your record now.");
  for (const extra of [{}, { state: "live", checkedAgo: 5 }, { paused: true, checkedAgo: 5 }] as const) assert.equal(lastLook(domain(extra)), undefined);
});

test("a domain nobody looks for any more doesn't say that the window can be closed", () => {
  const waiting = { problem: "record_missing", records: record(GIVEN) } as const;
  assert.match(one("cloud", domain(waiting)), /You can close this window/);
  const paused = one("cloud", domain({ ...waiting, paused: true }));
  assert.match(paused, /Add it, then press Check now/);
  assert.doesNotMatch(paused, /You can close this window|by itself/);
});

test("a check without its answer is waited for, and ends with a result or a plain failure", () => {
  const asked = 1_000_000, late: DomainCheck = { host: HOST, state: "late", since: asked };
  const after = (extra: Partial<AppDomainStatus>, seconds: number, check: DomainCheck = late) => afterLook(check, [domain({ problem: "record_missing", ...extra })], asked + seconds * 1000);
  // The look took too long for the answer: nothing is said about the record yet.
  assert.deepEqual(checkAnswer(domain({ problem: "record_missing", looking: true }), asked, asked + 9_000), late);
  assert.match(checkText(late, domain({})) ?? "", /The result shows here by itself/);
  // A look from before the click isn't the answer, however recent, nor is a list that doesn't say.
  for (const extra of [{ checkedAgo: 28 }, { checkedAgo: 900 }, { looking: true }, {}, { paused: true }] as const) assert.equal(after(extra, 5), late);
  // The one after it is, also when it comes with a later reading.
  for (const [ago, seconds] of [[3, 5], [5, 5], [20, 40]] as const) assert.match(checkText(after({ checkedAgo: ago }, seconds), domain({ problem: "record_missing" })) ?? "", /^Checked just now: the record isn’t there yet/);
  assert.equal(after({ state: "live", problem: undefined }, 5)?.state, "done");
  // It isn't waited for without end, and a failure still gives way to a result that comes after all.
  const failed = after({ paused: true }, 61);
  assert.deepEqual(failed, { host: HOST, state: "failed", since: asked, at: asked + 61_000 });
  assert.equal(after({ paused: true }, 100, failed), failed);
  assert.equal(after({ checkedAgo: 2 }, 100, failed)?.state, "done");
  // What was said just now is over after a minute, and with the domain itself.
  for (const check of [failed, { host: HOST, state: "refused", text: "No.", at: asked }, checkAnswer(domain({}), asked, asked)] as DomainCheck[]) {
    assert.equal(after({}, 30 + (check === failed ? 61 : 0), check), check);
    assert.equal(after({}, 130, check), undefined);
    assert.equal(afterLook(check, [], asked), undefined);
  }
  const running: DomainCheck = { host: HOST, state: "running" };
  assert.equal(after({ checkedAgo: 0 }, 500, running), running);
});

test("a self-hosted OMA's window stays as it was", () => {
  // Nothing of a hosting service's shows there, even if a field of one came along.
  const extra = { step: "certificate", checkedAgo: 4 } as const;
  for (const mode of ["local", "direct", "external", "tunnel", "oma-tunnel", "controller", "public-http"] as const) {
    for (const state of ["waiting", "connecting", "broken", "live"] as const) {
      const html = one(mode, domain({ state, ...extra }));
      assert.doesNotMatch(html, /domain-steps|domain-checked|domain-spin|role="status"/, `${mode}/${state}`);
    }
    assert.match(one(mode, domain({ state: "connecting", ...extra })), /which takes a few minutes/);
  }
});

test("a hosting service's limit replaces the field, and says what to do", () => {
  const given = domain({ host: GIVEN, state: "live", given: true });
  const full = render(listed([GIVEN]), status("cloud", [given], { own: { limit: 3, used: 3 } }));
  assert.match(full, /You’re using all 3 of your domains\. Remove one to add another/);
  assert.doesNotMatch(full, /<form/);
  const off = render(listed([GIVEN]), status("cloud", [given], { own: { limit: 0, used: 0 } }));
  assert.match(off, /doesn’t offer your own domains yet/);
  assert.doesNotMatch(off, /<form/);
});

test("a live domain opens, and only that", () => {
  const html = one("direct", domain({ state: "live" }));
  assert.match(html, new RegExp(`<a class="domain-name" href="https://${HOST}" target="_blank" rel="noopener noreferrer">`));
  assert.match(html, /data-tone="good"><i aria-hidden="true"><\/i>Live/);
  assert.doesNotMatch(html, /Check now|It opens for me|Copy/);
  assert.match(one("public-http", domain({ state: "live", url: `http://${HOST}:8080` })), /Opens WordPress, without encryption/);
  assert.match(one("external", domain({ state: "live", confirmed: true })), /You checked that this opens\. OMA can’t see it from your server/);
});

test("the owner of a server can say that a domain opens, naming exactly the one that was checked", () => {
  assert.match(one("external", domain({ problem: "not_reached", revision: REVISION })), /It opens for me/);
  assert.doesNotMatch(one("external", domain({ problem: "not_reached" })), /It opens for me/);
});

test("tunnels get their own steps: the owner's Cloudflare tunnel, OMA's, and one a hosting controller runs", () => {
  const own = one("tunnel", domain({ problem: "record_missing" }), { service: "http://oma-tunnel-origin:8093" });
  assert.match(own, /Add the domain to your tunnel in Cloudflare/);
  assert.match(own, new RegExp(`aria-label="Copy hostname ${HOST}"`));
  assert.match(own, /aria-label="Copy service http:\/\/oma-tunnel-origin:8093"/);
  assert.match(own, /href="https:\/\/dash\.cloudflare\.com\/\?to=\/:account\/tunnels" target="_blank" rel="noopener noreferrer"/);
  assert.match(one("tunnel", domain({ problem: "not_passed_on" }), { service: "http://oma-tunnel-origin:8093" }), /doesn’t send this domain to OMA yet.*Copy service/);
  assert.match(one("oma-tunnel", domain({ problem: "record_missing" })), new RegExp(`Copy command sudo oma tunnel sync --publish ${HOST} --apply`));
  assert.match(one("controller", domain({ problem: "not_published" })), /Copy command oma console provision/);
});

test("a private OMA still saves domains, and says what makes them work", () => {
  const html = render(listed([HOST]), appDomainsStatus.parse({ mode: "local", domains: [{ route: "web", host: HOST, state: "private" }] }));
  assert.match(html, /OMA is private right now/);
  assert.match(html, /href="\/settings\/hosting"/);
  assert.match(html, /Saved.*Starts working once OMA is open to the web/);
  assert.match(html, /<form/);
  assert.doesNotMatch(html, /Check now/);
});

test("without a domain the dialog says who can open the app", () => {
  assert.match(render(listed([]), status("direct", [])), /Only your server can open WordPress so far<\/strong>, at wordpress\.localhost/);
});

test("domains that can't be changed here are only shown", () => {
  const html = render(listed([HOST], false), status("direct", [domain({ problem: "not_reached", revision: REVISION })]));
  assert.match(html, /Domains can’t be changed here/);
  assert.match(html, /Check now/);
  assert.doesNotMatch(html, /<form|Remove|It opens for me/);
});

test("the list shows before the host has looked, and when it couldn't", () => {
  assert.match(render(listed([HOST])), /blog\.example\.test.*Checking/);
  const unseen = render(listed([HOST]), undefined, { failed: true });
  assert.match(unseen, /Not checked.*couldn’t look at this domain just now/);
  // It may be the address a hosting service gave the app.
  assert.doesNotMatch(unseen, /Remove/);
  // One saved a moment ago is there too, when the host couldn't look since.
  assert.match(render(listed([HOST, "new.example.test"]), status("direct", [domain({ state: "live" })]), { failed: true }), /Live.*new\.example\.test.*Not checked/);
  assert.match(render(listed([HOST]), status("direct", [domain({ state: "live" })]), { stopped: true }), /WordPress is stopped/);
});

test("a removed domain leaves the list, though the machine still named it a moment ago", () => {
  const given = domain({ host: GIVEN, url: `https://${GIVEN}`, state: "live", given: true }), gone = status("cloud", [given], { own: { limit: 3, used: 0 } });
  assert.doesNotMatch(render(listed([GIVEN, HOST]), gone), /blog\.example\.test/);
});

test("an app with several addresses keeps their domains apart, and one without any offers nothing", () => {
  const routes: AppDomains = { routes: [{ name: "web", host: "wordpress.localhost", domains: [HOST] }, { name: "media", host: "media.localhost", domains: [] }] };
  const html = render(routes, status("direct", [domain({ state: "live" })]));
  assert.match(html, /aria-label="Domains for web".*Add another domain for web.*aria-label="Domains for media".*at media\.localhost.*Use your own domain for media/);
  const cloud = render(routes, status("cloud", [domain({ state: "live" })], { own: { limit: 3, used: 1 } }));
  assert.doesNotMatch(cloud, /domain for media/);
  const none = render({ routes: [] });
  assert.match(none, /only for your agents/);
  assert.doesNotMatch(none, /<form|<button/);
});

test("every state has its own plain words, whoever hosts OMA", () => {
  const states = ["live", "waiting", "connecting", "broken", "removing", "private"] as const;
  const problems = [undefined, "record_missing", "record_elsewhere", "record_hidden", "bare_domain", "moving", "certificate", "caa", "app_missing", "app_stopped",
    "name_in_use", "machine", "service", "not_reached", "not_passed_on", "not_published", "not_connected", "unknown"] as const;
  for (const mode of ["cloud", "local", "direct", "external", "tunnel", "oma-tunnel", "controller", "public-http"] as const) {
    for (const state of states) for (const problem of problems) {
      const view = domainView(domain({ state, problem }), { mode, app: "WordPress", server: SERVER, service: "http://oma-tunnel-origin:8093" });
      assert.ok(view.label.length > 3 && view.label.length <= 20, `${mode}/${state}/${problem}: ${view.label}`);
      assert.match(view.note, /^[A-Z].*[.:]$/, `${mode}/${state}/${problem}`);
      // A sentence that ends in a colon leads to something.
      if (view.note.endsWith(":") && (mode === "tunnel" || mode === "oma-tunnel")) assert.ok(view.help, `${mode}/${state}/${problem}: ${view.note}`);
      assert.doesNotMatch(view.note, /undefined|traefik|alias|upstream|ingress/i);
    }
  }
  const note = (mode: Mode, extra: Partial<AppDomainStatus>) => domainView(domain(extra), { mode, app: "WordPress", server: SERVER }).note;
  assert.match(note("cloud", { problem: "record_elsewhere", found: "192.0.2.9" }), /leads to 192\.0\.2\.9 now/);
  assert.match(note("direct", { problem: "not_reached" }), /ports 80 and 443/);
  assert.match(note("public-http", { problem: "not_reached", url: `http://${HOST}:8080` }), /port 8080/);
  assert.match(note("external", { problem: "not_passed_on" }), new RegExp(`same way as ${SERVER}`));
});

test("the dialog keeps looking only while something can change by itself", () => {
  const moving = (extra: Partial<AppDomainStatus>) => domainsMoving(status("direct", [domain({ state: "live" }), domain({ host: "b.example.test", ...extra })]));
  assert.equal(moving({ problem: "record_missing" }), true);
  assert.equal(moving({ state: "connecting" }), true);
  assert.equal(moving({ state: "removing" }), true);
  assert.equal(moving({ state: "live" }), false);
  assert.equal(moving({ state: "private" }), false);
  assert.equal(moving({ problem: "record_missing", paused: true }), false);
  assert.equal(moving({ state: "broken", problem: "not_connected" }), false);
  assert.equal(domainsMoving(undefined), false);
});

test("a pasted address becomes a domain, and anything else is refused before it is sent", () => {
  for (const [typed, host] of [["blog.example.com", "blog.example.com"], [" https://Blog.Example.com/about?x=1 ", "blog.example.com"], ["blog.example.com.", "blog.example.com"],
    ["bücher.example.com", "xn--bcher-kva.example.com"]] as const) assert.equal(cleanDomain(typed), host);
  for (const typed of ["", "blog", "192.0.2.1", "*.example.com", "blog.example.com:8080", "me@example.com", "my blog.example.com", "-a.example.com", "http://"]) assert.equal(cleanDomain(typed), null, typed);
});

test("the short record name is what stands before the owner's domain", () => {
  assert.deepEqual(recordName("blog.example.com"), { short: "blog", domain: "example.com" });
  assert.deepEqual(recordName("a.b.example.com"), { short: "a.b", domain: "example.com" });
  assert.deepEqual(recordName("blog.example.com.np"), { short: "blog", domain: "example.com.np" });
  assert.deepEqual(recordName("example.co.uk"), { domain: "example.co.uk" });
});
