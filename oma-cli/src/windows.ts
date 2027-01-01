/**
 * What OMA Desktop needs of Windows itself, and Node and Bun don't offer: job objects, which hold a process with everything it starts,
 * and access lists. Loaded only on Windows, at the first use.
 */
import { randomUUID } from 'node:crypto';
import { realpathSync } from 'node:fs';
import { dlopen, FFIType, ptr, read, toArrayBuffer, type Pointer } from 'bun:ffi';

const { ptr: pointer, u32, i32, u64 } = FFIType;
const load = () => ({
  kernel: dlopen('kernel32.dll', {
    CreateJobObjectW: { args: [pointer, pointer], returns: u64 },
    OpenJobObjectW: { args: [u32, i32, pointer], returns: u64 },
    SetInformationJobObject: { args: [u64, i32, pointer, u32], returns: i32 },
    QueryInformationJobObject: { args: [u64, i32, pointer, u32, pointer], returns: i32 },
    AssignProcessToJobObject: { args: [u64, u64], returns: i32 },
    TerminateJobObject: { args: [u64, u32], returns: i32 },
    GetCurrentProcess: { args: [], returns: u64 },
    OpenProcess: { args: [u32, i32, u32], returns: u64 },
    CloseHandle: { args: [u64], returns: i32 },
    CreateEventW: { args: [pointer, i32, i32, pointer], returns: u64 },
    SetEvent: { args: [u64], returns: i32 },
    LocalFree: { args: [pointer], returns: pointer },
    QueryDosDeviceW: { args: [pointer, pointer, u32], returns: u32 },
    DefineDosDeviceW: { args: [u32, pointer, pointer], returns: i32 },
    GetLastError: { args: [], returns: u32 },
  }).symbols,
  security: dlopen('advapi32.dll', {
    OpenProcessToken: { args: [u64, u32, pointer], returns: i32 },
    GetTokenInformation: { args: [u64, i32, pointer, u32, pointer], returns: i32 },
    ConvertSidToStringSidW: { args: [pointer, pointer], returns: i32 },
    GetNamedSecurityInfoW: { args: [pointer, i32, u32, pointer, pointer, pointer, pointer, pointer], returns: u32 },
    SetNamedSecurityInfoW: { args: [pointer, i32, u32, pointer, pointer, pointer, pointer], returns: u32 },
    ConvertSecurityDescriptorToStringSecurityDescriptorW: { args: [pointer, u32, u32, pointer, pointer], returns: i32 },
    ConvertStringSecurityDescriptorToSecurityDescriptorW: { args: [pointer, u32, pointer, pointer], returns: i32 },
    GetSecurityDescriptorDacl: { args: [pointer, pointer, pointer, pointer], returns: i32 },
  }).symbols,
});
let loaded: ReturnType<typeof load> | undefined;
const system = () => loaded ??= load();

const wide = (text: string) => Buffer.from(`${text}\0`, 'utf16le');
const failed = (what: string, code?: number) => new Error(`Windows refused to ${what} (error ${code ?? system().kernel.GetLastError()}).`);

/** Text that Windows made for us, and gets its memory back. */
function taken(holder: BigUint64Array) {
  const at = Number(holder[0]) as Pointer;
  let length = 0;
  while (read.u16(at, length)) length += 2;
  const text = Buffer.from(toArrayBuffer(at, 0, length)).toString('utf16le');
  system().kernel.LocalFree(at);
  return text;
}

// ---------------------------------------------------------------------------- jobs

const extendedLimits = 9, killOnClose = 0x2000, basicAccounting = 1;
const assignAccess = 0x0001 | 0x0100; // PROCESS_TERMINATE | PROCESS_SET_QUOTA
const jobAccess = 0x0004 | 0x0008; // JOB_OBJECT_QUERY | JOB_OBJECT_TERMINATE

/** A process and everything it ever starts. They can't leave it, and they all end when the last handle to it closes. */
export class Job {
  private constructor(private handle: bigint) {}

  static make(name?: string) {
    const { kernel } = system(), handle = BigInt(kernel.CreateJobObjectW(null, name === undefined ? null : ptr(wide(name))));
    if (!handle) throw failed('make a job');
    const limits = new Uint8Array(144); // JOBOBJECT_EXTENDED_LIMIT_INFORMATION on a 64-bit Windows
    new DataView(limits.buffer).setUint32(16, killOnClose, true);
    if (!kernel.SetInformationJobObject(handle, extendedLimits, ptr(limits), limits.length)) {
      const error = failed('set the limits of a job');
      kernel.CloseHandle(handle);
      throw error;
    }
    return new Job(handle);
  }

  /** The job that another process made under this name, if it is still there. */
  static open(name: string) {
    const handle = BigInt(system().kernel.OpenJobObjectW(jobAccess, 0, ptr(wide(name))));
    return handle ? new Job(handle) : undefined;
  }

  /** Without a number: this process itself. Its job then ends with it, and so does every process it has started since. */
  add(pid?: number) {
    const { kernel } = system(), child = pid === undefined ? BigInt(kernel.GetCurrentProcess()) : BigInt(kernel.OpenProcess(assignAccess, 0, pid));
    if (!child) throw failed('open a process');
    try {
      if (!kernel.AssignProcessToJobObject(this.handle, child)) throw failed('put a process into its job');
    } finally { if (pid !== undefined) kernel.CloseHandle(child); }
  }

  /** How many processes are in it now. */
  running() {
    const counts = new Uint8Array(48); // JOBOBJECT_BASIC_ACCOUNTING_INFORMATION
    if (!this.handle || !system().kernel.QueryInformationJobObject(this.handle, basicAccounting, ptr(counts), counts.length, null)) return 0;
    return new DataView(counts.buffer).getUint32(40, true);
  }

  /** At once, without a chance to save anything. */
  end() { if (this.handle) system().kernel.TerminateJobObject(this.handle, 1); }

  close() {
    if (this.handle) system().kernel.CloseHandle(this.handle);
    this.handle = 0n;
  }
}

/** Something one process can wait for and another can say, by its name. `oma-agent/hermes_cli/oma_desktop/stop.py` waits for it. */
export class Bell {
  readonly name = `Local\\oma-stop-${randomUUID()}`;
  private handle: bigint;

  constructor() {
    this.handle = BigInt(system().kernel.CreateEventW(null, 1, 0, ptr(wide(this.name))));
    if (!this.handle) throw failed('make an event');
  }

  ring() { if (this.handle) system().kernel.SetEvent(this.handle); }

  close() {
    if (this.handle) system().kernel.CloseHandle(this.handle);
    this.handle = 0n;
  }
}

// ---------------------------------------------------------------------------- drive letters

const rawTarget = 1, removeIt = 2, exactMatch = 4, tellNobody = 8;

/** What a drive letter leads to, in Windows' own words: `\\??\\C:\\some folder` for one that stands for a folder. */
function leadsTo(drive: string) {
  const room = new Uint16Array(32_768), length = system().kernel.QueryDosDeviceW(ptr(wide(drive)), ptr(room), room.length);
  return Buffer.from(room.buffer, 0, length * 2).toString('utf16le').split('\0')[0]!;
}

/** Take away every drive letter that stands for `folder`. `oma-agent/plugins/oma_session_sandbox/desktop/windows/appcontainer.py` makes one,
 * for the folder's real name: the one here may lead there by a link, or be a short one such as `C:\Users\PERSON~1`. */
export function takeDriveLetters(folder: string) {
  const names = [folder];
  try { names.push(realpathSync.native(folder)); } catch { /* It is gone. */ }
  const targets = names.map(name => `\\??\\${name}`.toLowerCase());
  for (const letter of 'ABCDEFGHIJKLMNOPQRSTUVWXYZ') {
    const drive = `${letter}:`, there = leadsTo(drive);
    if (targets.includes(there.toLowerCase())) system().kernel.DefineDosDeviceW(rawTarget | removeIt | exactMatch | tellNobody, ptr(wide(drive)), ptr(wide(there)));
  }
}

// ---------------------------------------------------------------------------- access lists

const fileObject = 1, daclInformation = 4, protectedDacl = 0x80000000, tokenQuery = 8, tokenUser = 1;
/** The system itself, and this computer's administrators, who can read every file anyway. */
const always = ['SY', 'BA'];

/** The account that runs this process, as `S-1-5-…`. */
export function currentSid() {
  const { kernel, security } = system(), token = new BigUint64Array(1), text = new BigUint64Array(1);
  if (!security.OpenProcessToken(BigInt(kernel.GetCurrentProcess()), tokenQuery, ptr(token))) throw failed('say who runs OMA');
  try {
    const user = new BigUint64Array(16), size = new Uint32Array(1);
    if (!security.GetTokenInformation(token[0], tokenUser, ptr(user), user.byteLength, ptr(size)) ||
        !security.ConvertSidToStringSidW(Number(user[0]) as Pointer, ptr(text))) throw failed('say who runs OMA');
    return taken(text);
  } finally { kernel.CloseHandle(token[0]); }
}

/** The access list of a file or folder, in Windows' own notation (SDDL). */
export function accessList(path: string) {
  const descriptor = new BigUint64Array(1);
  const code = system().security.GetNamedSecurityInfoW(ptr(wide(path)), fileObject, daclInformation, null, null, null, null, ptr(descriptor));
  if (code) throw failed(`show who may use ${path}`, code);
  return written(descriptor, `show who may use ${path}`);
}

/** The list of a descriptor as text. Frees the descriptor. */
function written(descriptor: BigUint64Array, what: string) {
  const { kernel, security } = system(), text = new BigUint64Array(1);
  try {
    if (!security.ConvertSecurityDescriptorToStringSecurityDescriptorW(Number(descriptor[0]) as Pointer, 1, daclInformation, ptr(text), null)) throw failed(what);
    return taken(text);
  } finally { kernel.LocalFree(Number(descriptor[0]) as Pointer); }
}

function descriptorOf(list: string, what: string) {
  const descriptor = new BigUint64Array(1);
  if (!system().security.ConvertStringSecurityDescriptorToSecurityDescriptorW(ptr(wide(list)), 1, ptr(descriptor), null)) throw failed(what);
  return descriptor;
}

/** An account as Windows writes it in a list: two letters for one that it has them for, such as `LA` for its built-in administrator, else the number. */
export function nameInLists(sid: string) {
  const what = 'say who runs OMA', [, name] = /;([^;()]+)\)$/.exec(written(descriptorOf(`D:(A;;FA;;;${sid})`, what), what)) ?? [];
  if (!name) throw new Error(`Windows couldn't ${what}.`);
  return name;
}

/** Whether only this account, the system and administrators are on the list, and it takes nothing from the folder above. `me` is from `nameInLists`. */
export function isPrivateList(list: string, me: string) {
  const [, flags, entries] = /^D:([A-Z]*)((?:\([^()]*\))+)$/.exec(list) ?? [];
  if (!flags?.includes('P')) return false;
  const all = [...entries!.matchAll(/\(([^()]*)\)/g)].map(entry => entry[1]!.split(';'));
  return all.every(([type, , , , , who]) => type === 'A' && (who === me || always.includes(who!)))
    && all.some(([, inherit, rights, , , who]) => who === me && rights === 'FA' && inherit!.includes('OI') && inherit!.includes('CI'));
}

/**
 * Closes a folder to everyone but this account, the system and administrators. Everything below inherits that. What the folder has
 * already is looked at first, so it is done once and not at each start.
 */
export function claimFolder(path: string) {
  const me = nameInLists(currentSid());
  if (isPrivateList(accessList(path), me)) return;
  const { kernel, security } = system(), dacl = new BigUint64Array(1), present = new Int32Array(1), usual = new Int32Array(1);
  const descriptor = descriptorOf(`D:P${[me, ...always].map(who => `(A;OICI;FA;;;${who})`).join('')}`, `close ${path}`);
  try {
    if (!security.GetSecurityDescriptorDacl(Number(descriptor[0]) as Pointer, ptr(present), ptr(dacl), ptr(usual)) || !present[0]) throw failed(`close ${path}`);
    const code = security.SetNamedSecurityInfoW(ptr(wide(path)), fileObject, (daclInformation | protectedDacl) >>> 0, null, null, Number(dacl[0]) as Pointer, null);
    if (code) throw failed(`close ${path}`, code);
  } finally { kernel.LocalFree(Number(descriptor[0]) as Pointer); }
  if (!isPrivateList(accessList(path), me)) throw new Error(`${path} can't be closed to other accounts of this computer. OMA needs a folder on a disk that has access lists, such as NTFS.`);
}

/** 0 to 100. Undefined when this computer has no battery, or doesn't say. */
export function batteryPercent() {
  const status = new Uint8Array(12); // SYSTEM_POWER_STATUS
  const { GetSystemPowerStatus } = dlopen('kernel32.dll', { GetSystemPowerStatus: { args: [pointer], returns: i32 } }).symbols;
  return GetSystemPowerStatus(ptr(status)) && status[2]! <= 100 ? status[2] : undefined;
}
