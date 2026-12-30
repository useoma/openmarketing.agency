/** Which pages stay in the app and which open in the owner's own browser. */

const originOf = (url: string) => URL.parse(url)?.origin;

/** A link or script opening a new tab: OMA's own pages get an app window, other sites the owner's browser. */
export function newWindow(url: string, origin: string): "app" | "browser" | "block" {
  if (originOf(url) === origin) return "app";
  return ["https:", "http:", "mailto:"].includes(URL.parse(url)?.protocol ?? "") ? "browser" : "block";
}

/**
 * The same window may leave OMA for a website: connecting an MCP tool signs in at its provider in this window and comes
 * back with the owner's session, which the owner's browser doesn't have. Files and app links never open here.
 */
export function mayNavigate(url: string): boolean {
  return ["https:", "http:"].includes(URL.parse(url)?.protocol ?? "");
}

/** The Console sent the window to its sign-in page: the session ended, or the owner signed out. */
export function isSignInPage(url: string, origin: string): boolean {
  return originOf(url) === origin && URL.parse(url)?.pathname === "/login";
}

/** Where to go after signing in again: the page the Console was asked for, never another site. */
export function afterSignIn(url: string, origin: string): string {
  const next = URL.parse(url)?.searchParams.get("next");
  const target = next ? URL.parse(next, origin) : null;
  return target?.origin === origin ? target.href : `${origin}/campaigns`;
}
