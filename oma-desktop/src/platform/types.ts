/** Everything that differs between a Mac and Windows. The rest of the app only knows these interfaces. */

export type Unsubscribe = () => void;

/** Where OMA keeps its files. */
export interface FileLocations { dataDir(): string }

/** The isolation of agents' commands. Without it, no command of an agent runs. */
export interface SandboxLocation {
  /** The settings the agent needs to find it, or why it can't be used here. */
  find(payload: { sandboxRuntime?: string; shell?: string }): { settings: Record<string, string> } | { missing: string };
}

export interface ProcessControl {
  /** Stops what OMA started from this folder and is still there, and nothing else. Returns how many there were. */
  stopLeftovers(dir: string, log: (text: string) => void): Promise<number>;
}

export interface StartAtLogin {
  /** The system has its own page for this, and the app can't look or change it. `set` opens that page. */
  bySystem?: boolean;
  isOn(): boolean;
  /** False when it can't be set from where the app is now, such as a disk image. */
  set(on: boolean): boolean;
  /** This start came from the computer's login, so no window opens. */
  startedAtLogin(): boolean;
}

export type HeavyTask = { id: string; title: string; state: 'running' | 'paused' | 'waiting'; reason: string | null; progress: number | null };
export type MenuState = { status: string; tasks: HeavyTask[]; paused: boolean; startAtLogin: boolean | 'by-system' };
export type MenuActions = { open(): void; pause(paused: boolean): void; startNow(id: string): void; startAtLogin(on: boolean): void; quit(): void };
/** OMA's icon in the menu bar (Mac) or beside the clock (Windows). */
export interface MenuBar { show(actions: MenuActions): { update(state: MenuState): void; remove(): void } }

export type PowerChange = 'battery' | 'plugged-in' | 'sleep' | 'wake';
export interface PowerSource {
  onBattery(): boolean;
  /** 0 to 100, or null when the computer doesn't say. */
  batteryPercent(): Promise<number | null>;
  onChange(use: (change: PowerChange) => void): Unsubscribe;
}

export interface Platform {
  files: FileLocations; sandbox: SandboxLocation; processes: ProcessControl;
  login: StartAtLogin; menuBar: MenuBar; power: PowerSource;
  /** The Dock icon is there only while a window is. */
  windowShown(shown: boolean): void;
}
