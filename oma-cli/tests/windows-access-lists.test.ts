import { execFileSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { describe, expect, test } from 'bun:test';
import { accessList, claimFolder, currentSid, isPrivateList, nameInLists } from '../src/windows';

describe.skipIf(process.platform !== 'win32')('the access list of a folder', () => {
  test('a folder is closed to other accounts, and what is made in it too', () => {
    const folder = mkdtempSync(join(tmpdir(), 'oma-lists-')), me = nameInLists(currentSid());
    try {
      expect(isPrivateList(accessList(folder), me)).toBe(false);
      claimFolder(folder);
      const list = accessList(folder);
      expect(isPrivateList(list, me)).toBe(true);
      claimFolder(folder);
      expect(accessList(folder)).toBe(list);
      mkdirSync(join(folder, 'a'));
      writeFileSync(join(folder, 'a', 'b'), '');
      const who = [...accessList(join(folder, 'a', 'b')).matchAll(/;([^;()]+)\)/g)].map(entry => entry[1]!);
      expect(who.sort()).toEqual([me, 'SY', 'BA'].sort());
    } finally { rmSync(folder, { recursive: true, force: true }); }
  });

  // GitHub's own computers run as this account, and so do people who turned it on.
  test("Windows' built-in administrator is known by the letters that Windows writes", () => {
    // Asked of Windows: who runs this may have an account of a company, and its number says nothing about this computer's.
    const ask = `([wmisearcher]"SELECT SID FROM Win32_UserAccount WHERE LocalAccount = TRUE AND SID LIKE '%-500'").Get() | ForEach-Object { $_.SID }`;
    const number = execFileSync('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command', ask], { encoding: 'utf8' }).trim();
    expect(number).toMatch(/^S-1-5-21-[\d-]+-500$/);
    const administrator = nameInLists(number), list = (who: string) => `D:PAI(A;OICI;FA;;;${who})(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)`;
    expect(administrator).toBe('LA');
    expect(isPrivateList(list('LA'), administrator)).toBe(true);
    expect(nameInLists('S-1-5-21-1-2-3-1001')).toBe('S-1-5-21-1-2-3-1001');
    expect(isPrivateList(list('LA'), 'S-1-5-21-1-2-3-1001')).toBe(false);
  }, 60_000); // the first start of PowerShell on a new computer is slow
});
