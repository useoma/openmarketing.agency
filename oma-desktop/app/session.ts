/**
 * The owner's account on this computer. The app makes up the password, keeps it in the system's keychain and signs in
 * with it, so the owner only ever gives an email. The Console still checks every request: agents and websites on this
 * computer can reach its port too.
 */
import { randomBytes } from "node:crypto";
import type { OwnerCommands } from "./runtime/console.ts";
import { readJson, writePrivateFile } from "./runtime/files.ts";

/** The system keychain (Electron's `safeStorage`). */
export interface Secrets { encrypt(text: string): Promise<Uint8Array>; decrypt(data: Uint8Array): Promise<string> }

export type SignIn = { token: string } | "needs-email" | "needs-password";
export type Registration = { token: string } | "invalid-email";

export const newPassword = () => `${randomBytes(24).toString("base64url")}aA1!`;

export class Account {
  readonly #file: string;
  readonly #secrets: Secrets;
  readonly #origin: string;
  readonly #owner: OwnerCommands;

  constructor(file: string, secrets: Secrets, origin: string, owner: OwnerCommands) {
    this.#file = file;
    this.#secrets = secrets;
    this.#origin = origin;
    this.#owner = owner;
  }

  /**
   * "needs-email" before there is an account. "needs-password" when the owner chose their own password in Settings:
   * the Console's sign-in page asks for it.
   */
  async signIn(): Promise<SignIn> {
    if (!await this.#owner.exists()) return "needs-email";
    const saved = await this.#read();
    if (!saved) return "needs-password";
    let { password } = saved;
    if (password === undefined) {
      // The keychain was cleared or replaced. The owner never knew this password, so nobody could sign in again.
      password = newPassword();
      await this.#owner.resetPassword(password);
      await this.#write(saved.email, password);
    }
    const token = await this.#login(saved.email, password);
    return token ? { token } : "needs-password";
  }

  async register(email: string): Promise<Registration> {
    const password = newPassword();
    // Saved first: an account whose password was lost to a crash could not be opened again.
    await this.#write(email, password);
    const reply = await this.#owner.register(email, password);
    if (reply === "invalid-input") return "invalid-email";
    const token = reply === "registered" ? await this.#login(email, password) : undefined;
    if (!token) throw new Error("OMA's account could not be opened.");
    return { token };
  }

  async #read(): Promise<{ email: string; password?: string } | undefined> {
    const saved = readJson(this.#file) as { email?: unknown; password?: unknown } | undefined;
    if (typeof saved?.email !== "string" || typeof saved.password !== "string") return undefined;
    try {
      return { email: saved.email, password: await this.#secrets.decrypt(Buffer.from(saved.password, "base64")) };
    } catch {
      return { email: saved.email };
    }
  }

  async #write(email: string, password: string): Promise<void> {
    writePrivateFile(this.#file, JSON.stringify({ email, password: Buffer.from(await this.#secrets.encrypt(password)).toString("base64") }));
  }

  async #login(email: string, password: string): Promise<string | undefined> {
    const response = await fetch(`${this.#origin}/api/v1/auth/jwt/login`, {
      method: "POST", body: new URLSearchParams({ username: email, password }), signal: AbortSignal.timeout(15_000) });
    if (response.ok) return (await response.json() as { access_token: string }).access_token;
    await response.body?.cancel();
    if (response.status === 400 || response.status === 401) return undefined;
    throw new Error(`OMA's Console answered ${response.status} to the sign-in.`);
  }
}

/** The Console's session cookie, as it sets it itself (oma-console/lib/auth/cookies.ts). */
export function sessionCookie(origin: string, token: string) {
  const { exp } = JSON.parse(Buffer.from(token.split(".")[1] ?? "", "base64url").toString("utf8")) as { exp: number };
  return { url: origin, name: "oma_access", value: token, path: "/", httpOnly: true, secure: false, sameSite: "lax" as const, expirationDate: exp };
}
