/** The lines of OMA's menu, apart from the system's own menu so they can be tested. */
import { appName } from '../shared/name';
import type { HeavyTask, MenuActions, MenuState } from './types';

export type Line = { type?: 'separator' | 'checkbox'; label?: string; enabled?: boolean; checked?: boolean; click?: () => void };

const why: Record<string, string> = { battery: 'battery is low, waits for power', queue: 'waits for its turn', memory: 'waits for free memory', user: 'paused' };
function describe({ title, state, reason, progress }: HeavyTask) {
  if (state !== 'running') return `${title}: ${why[reason ?? ''] ?? (state === 'paused' ? 'paused' : 'waits')}`;
  return progress === null ? title : `${title}: ${Math.round(progress)}%`;
}
const short = (text: string) => text.length > 60 ? `${text.slice(0, 59)}…` : text;

export function menuLines({ status, tasks, paused, startAtLogin }: MenuState, actions: MenuActions): Line[] {
  const held = tasks.filter(task => task.state === 'waiting' && task.reason === 'battery');
  return [
    { label: status, enabled: false },
    ...tasks.slice(0, 5).map(task => ({ label: short(describe(task)), enabled: false })),
    ...(tasks.length || paused ? [{ label: paused ? 'Continue' : 'Pause', click: () => actions.pause(!paused) }] : []),
    ...held.slice(0, 1).map(task => ({ label: 'Start now on battery', click: () => actions.startNow(task.id) })),
    { type: 'separator' },
    { label: 'Open the window', click: actions.open },
    { label: 'Start when I log in', type: 'checkbox', checked: startAtLogin, click: () => actions.startAtLogin(!startAtLogin) },
    { type: 'separator' },
    { label: `Quit ${appName}`, click: actions.quit },
  ];
}
