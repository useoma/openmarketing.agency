import type { Metadata } from "next";
import { Suspense } from "react";

import { HostingSettings } from "@/components/hosting-settings";
import { ProviderHosting } from "@/components/provider-hosting";
import { SettingsPage } from "@/components/settings-navigation";
import { SectionSkeleton } from "@/components/skeleton-parts";
import { requireUser } from "@/lib/dal";
import { hostSuppliesKeys } from "@/lib/server/host-keys";

import "@/components/settings-shell.css";
import "../settings.css";

export const metadata: Metadata = { title: "Hosting Settings" };

/** A hosting service that supplies the agents' keys also runs the server, so its customer has nothing to choose here. */
async function Hosting() {
  await requireUser();
  return hostSuppliesKeys() ? <ProviderHosting /> : <HostingSettings />;
}

export default function HostingSettingsPage() {
  return (
    <SettingsPage current="hosting">
      <Suspense fallback={<section className="hosting" aria-label="Console hosting"><SectionSkeleton label="Loading hosting settings…" shape="fields" count={4} /></section>}>
        <Hosting />
      </Suspense>
    </SettingsPage>
  );
}
