/**
 * Settings → Hosting on an OMA that a hosting service runs. Its server, address and certificate are the service's
 * work: the modes, the provisioning and the recovery over SSH that the owner of a server gets (hosting-settings.tsx)
 * would do nothing here, or fail. So this only says who takes care of it, and where the owner's own domains are.
 */

import Link from "next/link";
import { ShieldCheck } from "lucide-react";

const HANDLED = [
  ["The server", "Your hosting service runs it, so you have no server to look after."],
  ["The address", "The one in your browser’s address bar. It stays the same, and always opens over a secure connection."],
  ["Who gets in", "Only people who sign in. Visitors see your apps’ public pages, such as your blog, and nothing else."],
] as const;

export function ProviderHosting() {
  return <section className="hosting" aria-label="Console hosting">
    <div className="hst-card" aria-labelledby="hosting-provider-title" role="group">
      <div className="hst-card-top">
        <div>
          <h3 id="hosting-provider-title">Your hosting service takes care of this</h3>
          <p>There is nothing to set up here.</p>
        </div>
        <ShieldCheck size={26} strokeWidth={1.8} aria-hidden="true" />
      </div>
      <dl className="hst-handled">
        {HANDLED.map(([name, text]) => <div key={name}><dt>{name}</dt><dd>{text}</dd></div>)}
      </dl>
    </div>
    <div className="hst-help" aria-label="Hosting help" role="group">
      <section className="hst-help-card" aria-labelledby="hosting-apps-help">
        {/* eslint-disable-next-line @next/next/no-img-element -- a small SVG from the design system */}
        <img src="/design-system/hosting/link.svg" alt="" width={20} height={20} />
        <h3 id="hosting-apps-help">Your own domain</h3>
        <p>Put one on an app, such as blog.example.com for WordPress. Go to <Link href="/apps">Apps</Link>, pick the app and open Domains.</p>
      </section>
    </div>
  </section>;
}
