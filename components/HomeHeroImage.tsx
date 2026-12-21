"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { assetUrl } from "@/lib/asset-path";
import {
  HOME_HERO_ALT,
  HOME_HERO_DATE,
  HOME_HERO_PLACE,
  HOME_HERO_SRC,
} from "@/lib/home-hero";

/** Live おみくじ文庫 on the same origin. Do not copy or rewrite the roulette. */
const OMIKUJI_LIVE_SRC = "/omikuji_bunko/";

type OmikujiWindow = Window & {
  startRoulette?: () => unknown;
};

function sleep(ms: number) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function waitForLiveOmikuji(iframe: HTMLIFrameElement, timeoutMs = 20000) {
  const started = Date.now();
  while (Date.now() - started < timeoutMs) {
    try {
      const win = iframe.contentWindow as OmikujiWindow | null;
      const doc = iframe.contentDocument;
      if (win && doc && typeof win.startRoulette === "function") {
        const splash = doc.getElementById("splash-screen");
        const splashDone =
          !splash ||
          splash.style.display === "none" ||
          getComputedStyle(splash).display === "none";
        if (splashDone) return { win, doc };
      }
    } catch {
      // iframe not yet same-origin readable
    }
    await sleep(120);
  }
  throw new Error("live omikuji bunko did not become ready");
}

async function spinLiveOmikujiOnce(iframe: HTMLIFrameElement) {
  const { win, doc } = await waitForLiveOmikuji(iframe);
  const daily = doc.getElementById("modal-daily-message");
  if (daily && daily.style.display !== "none") {
    daily.style.display = "none";
  }
  win.startRoulette?.();
}

export default function HomeHeroImage() {
  const caption = [HOME_HERO_DATE, HOME_HERO_PLACE].filter(Boolean).join(" ");
  const label = caption || HOME_HERO_ALT;
  const iframeRef = useRef<HTMLIFrameElement | null>(null);
  const pendingSpinRef = useRef(false);
  const [open, setOpen] = useState(false);
  const [iframeReady, setIframeReady] = useState(false);
  const [frameSrc, setFrameSrc] = useState<string | null>(null);

  const requestSpin = useCallback(async () => {
    const iframe = iframeRef.current;
    if (!iframe) {
      pendingSpinRef.current = true;
      return;
    }
    try {
      await spinLiveOmikujiOnce(iframe);
    } catch {
      pendingSpinRef.current = true;
    }
  }, []);

  const onHeroTap = useCallback(() => {
    setOpen(true);
    pendingSpinRef.current = true;
    // Safari fails the homepage if the live app is loaded in a hidden iframe.
    // Mount and navigate the iframe only after the overlay is visible.
    setFrameSrc((current) => current ?? OMIKUJI_LIVE_SRC);
    if (iframeReady) {
      pendingSpinRef.current = false;
      void requestSpin();
    }
  }, [iframeReady, requestSpin]);

  const closeOverlay = useCallback(() => {
    setOpen(false);
    setIframeReady(false);
    setFrameSrc(null);
    pendingSpinRef.current = false;
  }, []);

  useEffect(() => {
    if (!open || !iframeReady || !pendingSpinRef.current) return;
    pendingSpinRef.current = false;
    void requestSpin();
  }, [open, iframeReady, requestSpin]);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") closeOverlay();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, closeOverlay]);

  return (
    <>
      <figure className="home-hero-figure" aria-label={label}>
        <div className="home-hero-stage home-hero-stage--wide">
          <button
            type="button"
            className="home-hero-tap"
            onClick={onHeroTap}
            aria-label="おみくじ文庫を一度引く"
          >
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              className="home-hero-photo"
              src={assetUrl(HOME_HERO_SRC)}
              alt={HOME_HERO_ALT}
              width={1600}
              height={900}
              decoding="async"
            />
          </button>
        </div>
        {caption ? (
          <figcaption className="home-hero-caption">
            {HOME_HERO_DATE ? (
              <p className="home-hero-caption-date">{HOME_HERO_DATE}</p>
            ) : null}
            {HOME_HERO_PLACE ? (
              <p className="home-hero-caption-place">{HOME_HERO_PLACE}</p>
            ) : null}
          </figcaption>
        ) : null}
      </figure>

      {open ? (
        <div
          className="home-omikuji-overlay is-open"
          role="dialog"
          aria-modal="true"
          aria-label="おみくじ文庫"
        >
          <div className="home-omikuji-toolbar">
            <button
              type="button"
              className="home-omikuji-close"
              onClick={closeOverlay}
            >
              閉じる
            </button>
          </div>
          {frameSrc ? (
            <iframe
              ref={iframeRef}
              className="home-omikuji-frame"
              title="おみくじ文庫"
              src={frameSrc}
              onLoad={() => setIframeReady(true)}
            />
          ) : null}
        </div>
      ) : null}
    </>
  );
}
