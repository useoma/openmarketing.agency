/** Live onboarding progress for the research and plan screens: polled every few seconds, paused in background tabs unless asked not to. */

"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import type { OnboardingProgress } from "@/lib/server/onboarding/onboarding-progress";

const pollMs = 3_000;
const backgroundPollMs = 15_000;
/** One read can be lost while the agent works on, and the next one answers: it is only a problem when none has for this long. */
const lostAfterMs = 30_000;

export function useOnboardingProgress(initial?: OnboardingProgress, { background = false }: {
  /** Keep reading while the tab is in the background, for a notification. */
  background?: boolean;
} = {}) {
  const router = useRouter();
  const [progress, setProgress] = useState(initial);
  const [offline, setOffline] = useState(!initial);
  const [problem, setProblem] = useState<string>();
  const [looks, setLooks] = useState(0);

  useEffect(() => {
    let disposed = false;
    let timer: ReturnType<typeof setTimeout>;
    /** When the reads that fail now began to, in a row. */
    let failingSince: number | null = null;
    async function poll() {
      clearTimeout(timer);
      if (disposed) return;
      if (!document.hidden || background) {
        const asked = Date.now();
        const missed = (said?: string) => {
          if (disposed) return;
          failingSince ??= asked;
          const lasting = Date.now() - failingSince >= lostAfterMs;
          setOffline((lost) => lost || lasting);
          setProblem(said);
        };
        try {
          const response = await fetch("/api/onboarding", { cache: "no-store" });
          if (response.status === 401) return router.replace("/login");
          if (!disposed && response.ok) {
            setProgress(await response.json() as OnboardingProgress);
            failingSince = null;
            setOffline(false);
          } else if (!disposed) {
            const answer = await response.json().catch(() => null) as { error?: string } | null;
            missed(answer?.error);
          }
        } catch {
          missed();
        }
      }
      if (!disposed) timer = setTimeout(poll, document.hidden ? backgroundPollMs : pollMs);
    }
    timer = setTimeout(poll, looks ? 0 : pollMs);
    const resume = () => { if (!document.hidden) void poll(); };
    document.addEventListener("visibilitychange", resume);
    return () => {
      disposed = true;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", resume);
    };
  }, [router, looks, background]);

  /** `problem`: what the Console says is wrong while `offline`. `look` reads again at once. */
  return { progress, offline, problem, look: () => setLooks((value) => value + 1) };
}

/** The browser's clock, ticking each second. Null until hydration, so server and client render the same first frame. */
export function useNow() {
  const [now, setNow] = useState<number | null>(null);
  useEffect(() => {
    const update = () => setNow(Date.now());
    const first = setTimeout(update, 0);
    const tick = setInterval(update, 1000);
    return () => {
      clearTimeout(first);
      clearInterval(tick);
    };
  }, []);
  return now;
}

/** Shows progress in the browser tab, so a background tab still says how far along onboarding is. */
export function useTabTitle(title: string) {
  useEffect(() => {
    document.title = title;
  }, [title]);
}
