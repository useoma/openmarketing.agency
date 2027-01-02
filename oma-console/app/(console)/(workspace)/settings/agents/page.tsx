/** Hosts the signed-in workspace’s shared settings for its two built-in agents. */

import type { Metadata } from "next";
import { Suspense } from "react";

import { ComputerShareSettings } from "@/components/settings/computer-share-settings";
import { SandboxSettings } from "@/components/settings/sandbox-settings";
import { SettingsPage } from "@/components/settings/settings-navigation";
import { StandaloneModelSettings } from "@/components/settings/standalone-model-settings";
import { requireUser } from "@/lib/auth/dal";
import { pageModelCatalog } from "@/lib/server/agent/agent-workspace";
import { loadPageWorkspace } from "@/lib/server/agent/page-workspace";
import { readComputerShare } from "@/lib/server/desktop/heavy-work";
import { readMaintenance } from "@/lib/server/settings/apps-http";
import { hostSuppliesKeys } from "@/lib/server/settings/host-keys";
import { isDesktop } from "@/lib/server/shared/desktop";
import { readSandbox } from "@/lib/server/sandbox/sandbox";

import "@/components/settings/settings-shell.css";
import "@/components/settings/agent-settings.css";
import { SettingsBodySkeleton } from "@/components/shell/page-skeletons";
import { StillStarting } from "@/components/shell/still-starting";
import "../settings.css";
import "../sandbox.css";

export const metadata: Metadata = { title: "Settings" };

/** What the app can't do on Windows yet (oma-desktop/WINDOWS.md): close agents' commands in, and hold heavy work back. */
const onWindows = () => isDesktop() && process.platform === "win32";

async function AgentSettings() {
  await requireUser();
  const desktop = isDesktop(), hostKeys = hostSuppliesKeys();
  // The app has no page that switches Maintenance, so it doesn't say whether that is on.
  const [{ records, error }, maintenance, sandbox, known] = await Promise.all([loadPageWorkspace(), desktop ? null : readMaintenance(), readSandbox(),
    hostKeys ? undefined : pageModelCatalog()]);
  if (!records?.standaloneModels) {
    // Without an error OMA did answer: it can't read the models it saved.
    if (desktop) return <StillStarting line={error ?? "OMA can’t read your agents’ settings."} />;
    return <p className="ds-warn" role={error ? "alert" : "status"}>
      {error ?? "Start the full Open Marketing Agency stack to configure the default and maintenance agents."}
    </p>;
  }
  return <>
    {/* In the app no command ever runs outside the sandbox, so there is no switch: only a line while it isn't on. */}
    {onWindows() && sandbox.state === "unavailable"
      ? <p className="ds-warn" role="status">Your agents can’t run commands on Windows yet, so research and campaigns can’t start. You can still chat with OMA.</p>
      : desktop && sandbox.state !== "on" && <StillStarting line={sandbox.state === "unknown"
      ? "OMA can’t see whether your agents’ safe space is on. Try again in a moment."
      : "Your agents’ safe space isn’t on, so they can’t run commands yet. Try again in a moment."} />}
    <StandaloneModelSettings models={records.standaloneModels} maintenance={maintenance?.enabled ?? null} hostKeys={hostKeys} known={known} />
    {/* Where the host supplies the keys, its owner can't run the card's commands on the server either, unless they may switch it here. */}
    {!desktop && (hostKeys && !sandbox.editable
      ? sandbox.state === "unavailable" && <p className="ds-warn" role="status">Your agents can’t run commands right now, so research and campaigns can’t start. Your hosting service looks after this.</p>
      : <SandboxSettings status={sandbox} />)}
  </>;
}

/** Only the desktop app asks this. It is read apart from the agents, so it is there while they still start. */
async function ComputerShare() {
  await requireUser();
  const share = onWindows() ? undefined : await readComputerShare();
  return share === undefined ? null : <ComputerShareSettings key={share} saved={share} />;
}

export default function AgentSettingsPage() {
  return (
    <SettingsPage current="agents">
      <Suspense fallback={null}>
        <ComputerShare />
      </Suspense>
      <Suspense fallback={<SettingsBodySkeleton tab="agents" />}>
        <AgentSettings />
      </Suspense>
    </SettingsPage>
  );
}
