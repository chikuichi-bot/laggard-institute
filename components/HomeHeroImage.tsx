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

const FRAME_STYLE_ID = "home-hero-omikuji-frame-style";

/** Show only the live roulette sentence area inside the homepage hero frame. */
const FRAME_CSS = `
html, body {
  margin: 0 !important;
  width: 100% !important;
  height: 100% !important;
  overflow: hidden !important;
  background: #f4efe6 !important;
}
#splash-screen,
.header,
.bottom-bar,
.mobile-guide-vertical,
#guide-tap,
#guide-swipe,
#guide-scroll-left,
.subtle-cue-top,
#modal-daily-message,
#modal-context,
#modal-premium,
.overlay-screen,
#screen-settings,
#screen-folder,
#screen-help,
#screen-monthly-analysis {
  display: none !important;
}
.container {
  width: 100% !important;
  height: 100% !important;
  max-width: none !important;
  padding: 8px !important;
  box-sizing: border-box !important;
}
.card {
  width: 100% !important;
  height: 100% !important;
  min-height: 0 !important;
  box-sizing: border-box !important;
  border-radius: 0 !important;
}
#swipe-area,
#text-wrapper {
  height: 100% !important;
}
#sentence-display {
  max-height: 100% !important;
}
`;

type OmikujiWindow = Window & {
  startRoulette?: () => unknown;
};

function sleep(ms: number) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function applyRouletteFrame(doc: Document) {
  if (!doc.getElementById(FRAME_STYLE_ID)) {
    const style = doc.createElement("style");
    style.id = FRAME_STYLE_ID;
    style.textContent = FRAME_CSS;
    (doc.head || doc.documentElement).appendChild(style);
  }
  doc.body?.classList.add("is-hide-header");
  const daily = doc.getElementById("modal-daily-message");
  if (daily) daily.style.display = "none";
  const splash = doc.getElementById("splash-screen");
  if (splash) splash.style.display = "none";
}

function spinCacheReady(win: Window) {
  try {
    const raw = win.localStorage.getItem("omikuji_spin_cache");
    if (!raw) return false;
    const parsed = JSON.parse(raw) as unknown;
    return Array.isArray(parsed) && parsed.length > 0;
  } catch {
    return false;
  }
}

function sentenceText(doc: Document) {
  return (doc.getElementById("sentence-display")?.textContent || "").trim();
}

async function waitForLiveOmikuji(iframe: HTMLIFrameElement, timeoutMs = 20000) {
  const started = Date.now();
  let readyAt = 0;
  while (Date.now() - started < timeoutMs) {
    try {
      const win = iframe.contentWindow as OmikujiWindow | null;
      const doc = iframe.contentDocument;
      if (win && doc) {
        // Skip the live logo splash. Start from the roulette as soon as it can spin.
        applyRouletteFrame(doc);
        if (typeof win.startRoulette === "function") {
          if (!readyAt) readyAt = Date.now();
          // The live app copies spin texts into memory asynchronously.
          // localStorage can already be filled before that copy finishes.
          if (Date.now() - readyAt > 1600 && (spinCacheReady(win) || Date.now() - readyAt > 2400)) {
            return { win, doc };
          }
        }
      }
    } catch {
      // iframe not yet same-origin readable
    }
    await sleep(80);
  }
  throw new Error("live omikuji bunko did not become ready");
}

async function waitForSettledPassage(
  doc: Document,
  beforeText: string,
  timeoutMs = 12000,
) {
  const started = Date.now();
  let sawSpin = false;
  let lastText = "";
  let stableSince = 0;
  while (Date.now() - started < timeoutMs) {
    const text = sentenceText(doc);
    if (text && text !== "undefined" && text !== beforeText) {
      sawSpin = true;
    }
    if (sawSpin && text && text !== "undefined") {
      if (text !== lastText) {
        lastText = text;
        stableSince = Date.now();
      } else if (Date.now() - stableSince >= 900) {
        return text;
      }
    }
    await sleep(80);
  }
  const fallback = sentenceText(doc);
  if (fallback && fallback !== "undefined") return fallback;
  throw new Error("live omikuji passage did not settle");
}

async function spinLiveOmikujiOnce(iframe: HTMLIFrameElement) {
  const { win, doc } = await waitForLiveOmikuji(iframe);
  applyRouletteFrame(doc);
  const beforeText = sentenceText(doc);
  win.startRoulette?.();
  await sleep(200);
  if (sentenceText(doc) === "undefined") {
    // The first call can start before in-memory spin texts exist.
    // Live startRoulette ignores a second call while it is still spinning.
    await sleep(2600);
    win.startRoulette?.();
  }
  await waitForSettledPassage(doc, beforeText);
}

export default function HomeHeroImage() {
  const caption = [HOME_HERO_DATE, HOME_HERO_PLACE].filter(Boolean).join(" ");
  const label = caption || HOME_HERO_ALT;
  const iframeRef = useRef<HTMLIFrameElement | null>(null);
  const pendingSpinRef = useRef(false);
  const drawLockRef = useRef(false);
  const [active, setActive] = useState(false);
  const [settled, setSettled] = useState(false);
  const [iframeReady, setIframeReady] = useState(false);
  const [frameSrc, setFrameSrc] = useState<string | null>(null);

  const returnToDoor = useCallback(() => {
    setActive(false);
    setSettled(false);
    setIframeReady(false);
    setFrameSrc(null);
    pendingSpinRef.current = false;
    drawLockRef.current = false;
  }, []);

  const requestSpin = useCallback(async () => {
    const iframe = iframeRef.current;
    if (!iframe || drawLockRef.current) {
      if (!iframe) pendingSpinRef.current = true;
      return;
    }
    drawLockRef.current = true;
    try {
      await spinLiveOmikujiOnce(iframe);
      setSettled(true);
    } catch {
      const doc = iframe.contentDocument;
      const text = doc ? sentenceText(doc) : "";
      if (text && text !== "undefined") {
        setSettled(true);
        return;
      }
      pendingSpinRef.current = true;
      drawLockRef.current = false;
    }
  }, []);

  const onHeroTap = useCallback(() => {
    if (active) return;
    setActive(true);
    setSettled(false);
    pendingSpinRef.current = true;
    // Safari fails the homepage if /omikuji_bunko/ is preloaded in a hidden iframe.
    // Mount the live app only after the tap, and only inside this hero frame.
    setFrameSrc(OMIKUJI_LIVE_SRC);
  }, [active]);

  const onPassageTap = useCallback(() => {
    if (!settled) return;
    returnToDoor();
  }, [settled, returnToDoor]);

  useEffect(() => {
    if (!active || !iframeReady || !pendingSpinRef.current) return;
    pendingSpinRef.current = false;
    void requestSpin();
  }, [active, iframeReady, requestSpin]);

  return (
    <figure className="home-hero-figure" aria-label={label}>
      <div
        className={`home-hero-stage home-hero-stage--wide${active ? " is-omikuji" : ""}`}
      >
        <div className="home-hero-frame-box">
          <button
            type="button"
            className={`home-hero-tap${active ? " is-under" : ""}`}
            onClick={onHeroTap}
            aria-label="おみくじ文庫を一度引く"
            aria-hidden={active}
            tabIndex={active ? -1 : 0}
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
          {frameSrc ? (
            <iframe
              ref={iframeRef}
              className="home-hero-in-frame"
              title="おみくじ文庫の一節"
              src={frameSrc}
              onLoad={() => setIframeReady(true)}
            />
          ) : null}
          {active && frameSrc ? (
            <button
              type="button"
              className="home-hero-in-frame-hit"
              onClick={onPassageTap}
              aria-label={settled ? "木戸のトップページに戻る" : "おみくじを抽選中"}
            />
          ) : null}
        </div>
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
  );
}
