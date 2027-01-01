/**
 * The helper on Windows. It puts itself into a job first, which has the name of this folder. Everything it starts is in that job, can't
 * leave it, and ends with the helper, also when the helper is ended by force. So nothing of an earlier run can be left once its helper is
 * gone, and what is still there under that name is certainly OMA's own.
 */
import { claimFolder, Job, takeDriveLetters } from '../../oma-cli/src/windows';
import { installName } from '../src/shared/layout';

const nameOf = (dir: string) => `Local\\${installName(dir)}`;
/** For as long as this program runs. */
let mine: Job | undefined;

/** Never holds the job open while it waits: it ends its processes when the last hold on it goes. */
function running(dir: string) {
  const job = Job.open(nameOf(dir));
  try { return job?.running() ?? 0; } finally { job?.close(); }
}

/** A helper whose app is gone stops its parts by itself, so it gets some seconds. Then it ends with all of them. Returns how many there were. */
export async function stopEarlierRun(dir: string, patienceMs = 8_000) {
  const found = running(dir);
  if (!found) return 0;
  const until = async (ms: number) => { for (const end = performance.now() + ms; running(dir) && performance.now() < end;) await Bun.sleep(100); };
  await until(patienceMs);
  const job = Job.open(nameOf(dir));
  job?.end();
  job?.close();
  await until(5_000);
  return found;
}

/** After every part has stopped. Agents' commands see OMA's folder as a drive of its own, which would stay in Explorer until the computer restarts. */
export const endRun = (dir: string) => takeDriveLetters(dir);

/** Before any part starts. Without a closed folder or its own job, OMA doesn't start. */
export function beginRun(dir: string) {
  claimFolder(dir);
  mine = Job.make(nameOf(dir));
  mine.add();
}
