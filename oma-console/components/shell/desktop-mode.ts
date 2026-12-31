"use client";

/** Whether this Console runs inside the desktop app. The server decides (`isDesktop`); the shell passes it down here. */

import { createContext, createElement, useContext, type ReactNode } from "react";

import { plainWords } from "@/lib/desktop/plain-words";

export const DesktopMode = createContext(false);

/** For a page that the server draws: it can't use `DesktopMode.Provider`, which is only there in the browser's code. */
export function DesktopModeProvider({ value, children }: { value: boolean; children: ReactNode }) {
  return createElement(DesktopMode.Provider, { value }, children);
}

export function useDesktopMode() {
  return useContext(DesktopMode);
}

const asItIs: typeof plainWords = (text) => text;

/** Turns a message for the owner into the desktop app's plain words. On a server it stays as it is. */
export function usePlainWords() {
  return useDesktopMode() ? plainWords : asItIs;
}
