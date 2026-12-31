import type { StandaloneModelResult } from "../agent/agent-workspace";

type Read = () => Promise<{ records?: { standaloneModels?: { revision: string } } }>;

/**
 * The first save of the model and its keys in the desktop app. The person fills in the form while the agent still installs its own
 * plugins, and each one changes the agent's settings. So the form's revision is old by then, although nobody else edited
 * anything. This saves on the newest one, and again when the settings changed during the save. Any other error is the person's to see.
 */
export async function saveFirstModel(read: Read, save: (revision?: string) => Promise<StandaloneModelResult>): Promise<StandaloneModelResult> {
  for (let more = 4; ; more--) {
    const revision = (await read()).records?.standaloneModels?.revision;
    const result = await save(revision);
    if (!result.error || !more || !revision || (result.models && result.models.revision === revision)) return result;
  }
}
