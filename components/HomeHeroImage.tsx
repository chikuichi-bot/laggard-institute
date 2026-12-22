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
const FADE_MS = 480;
const DRAW_LABEL = "くじを引く";
const INTRO_MARK = "小さな図書館です";
/** Homepage-only. Live /omikuji_bunko/ stays at AppConfig.ROULETTE_TIME_MS = 2000. */
const HOMEPAGE_ROULETTE_TIME_MS = 4000;
/** Was 2800ms after startRoulette became available. */
const HOMEPAGE_READY_WAIT_MS = 1400;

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
  padding: 12px 14px 28px !important;
}
#swipe-area,
#text-wrapper {
  height: 100% !important;
}
#sentence-display,
.text-content {
  max-height: 100% !important;
  font-family: "Yu Mincho", "YuMincho", "Hiragino Mincho ProN", "Hiragino Mincho Pro", "Noto Serif JP", serif !important;
  font-size: clamp(15px, 4.4vw, 18px) !important;
  line-height: 2.55 !important;
  letter-spacing: 0.08em !important;
}
#sentence-display ruby {
  ruby-align: center;
}
#sentence-display rt {
  opacity: 1 !important;
  font-size: 0.5em !important;
  color: #5c564e !important;
  letter-spacing: 0.04em !important;
}
  #meta-display,
  .meta-info {
    font-family: "Yu Mincho", "YuMincho", "Hiragino Mincho ProN", "Hiragino Mincho Pro", "Noto Serif JP", serif !important;
    font-size: 12px !important;
    bottom: 28px !important;
  }
@media (max-height: 240px) {
  .container {
    padding: 6px !important;
  }
  .card {
    padding: 8px 10px 22px !important;
  }
  #sentence-display,
  .text-content {
    font-size: 15px !important;
    line-height: 2.4 !important;
    letter-spacing: 0.06em !important;
  }
  #sentence-display rt {
    font-size: 0.48em !important;
  }
  #meta-display,
  .meta-info {
    font-size: 11px !important;
    bottom: 26px !important;
  }
}
@media (min-height: 400px) {
  .container {
    padding: max(16px, env(safe-area-inset-top)) 16px max(16px, env(safe-area-inset-bottom)) !important;
  }
  .card {
    padding: 28px 20px 44px !important;
  }
  #sentence-display,
  .text-content {
    font-size: 18px !important;
    line-height: 2.7 !important;
    letter-spacing: 0.1em !important;
  }
  #sentence-display rt {
    font-size: 0.5em !important;
  }
  #meta-display,
  .meta-info {
    font-size: 13px !important;
    bottom: 36px !important;
  }
}
/* Phone type follows the homepage width, not the iframe width.
   A narrowed desktop frame is often under 899px wide and must stay desktop type. */
html.home-hero-phone #sentence-display,
html.home-hero-phone .text-content {
  font-size: 20px !important;
  line-height: 2.7 !important;
  letter-spacing: 0.1em !important;
}
html.home-hero-phone #sentence-display rt {
  font-size: 0.5em !important;
}
/* Short frames: keep the intro above the overlaid くじを引く button. */
@media (max-height: 560px) {
  .card {
    padding-bottom: 112px !important;
  }
  #sentence-display,
  .text-content {
    max-height: 100% !important;
  }
}
`;

const PHONE_MAX_WIDTH = 899;
const FIT_STYLE_ID = "home-hero-omikuji-fit-style";
const DESKTOP_BASE_PX = 18;
const PHONE_BASE_PX = 20;
const DESKTOP_MIN_PX = 11;
const PHONE_MIN_PX = 15;

type OmikujiWindow = Window & {
  startRoulette?: () => unknown;
  AppConfig?: { ROULETTE_TIME_MS?: number };
};

function setHomepageRouletteDuration(doc: Document) {
  const script = doc.createElement("script");
  script.textContent = `if (typeof AppConfig !== "undefined") AppConfig.ROULETTE_TIME_MS = ${HOMEPAGE_ROULETTE_TIME_MS};`;
  (doc.head || doc.documentElement).appendChild(script);
  script.remove();
}

function sleep(ms: number) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function markFrameViewport(doc: Document) {
  const phone = window.innerWidth <= PHONE_MAX_WIDTH;
  doc.documentElement.classList.toggle("home-hero-phone", phone);
  doc.documentElement.classList.toggle("home-hero-desktop", !phone);
}

function passageFitsFrame(doc: Document) {
  const display = doc.getElementById("sentence-display");
  const wrap = doc.getElementById("text-wrapper");
  if (!display || !wrap) return true;
  const bounds = wrap.getBoundingClientRect();
  if (bounds.width < 8 || bounds.height < 8) return true;
  const range = doc.createRange();
  range.selectNodeContents(display);
  const rects = Array.from(range.getClientRects());
  if (rects.length === 0) return false;
  return rects.every((rect) => {
    if (rect.width < 0.5 && rect.height < 0.5) return true;
    return (
      rect.top >= bounds.top - 1 &&
      rect.bottom <= bounds.bottom + 1 &&
      rect.left >= bounds.left - 1 &&
      rect.right <= bounds.right + 1
    );
  });
}

function setFittedType(doc: Document, sizePx: number, lineHeight: number) {
  let style = doc.getElementById(FIT_STYLE_ID) as HTMLStyleElement | null;
  if (!style) {
    style = doc.createElement("style");
    style.id = FIT_STYLE_ID;
    (doc.head || doc.documentElement).appendChild(style);
  }
  style.textContent = `
#sentence-display,
.text-content {
  font-size: ${sizePx}px !important;
  line-height: ${lineHeight} !important;
}
#sentence-display rt {
  font-size: 0.5em !important;
}
`;
}

function fitPassageToFrame(doc: Document) {
  markFrameViewport(doc);
  const phone = doc.documentElement.classList.contains("home-hero-phone");
  const base = phone ? PHONE_BASE_PX : DESKTOP_BASE_PX;
  const min = phone ? PHONE_MIN_PX : DESKTOP_MIN_PX;
  const baseLeading = 2.7;
  setFittedType(doc, base, baseLeading);
  if (passageFitsFrame(doc)) return;

  // Safari clips vertical columns instead of wrapping them. Shrink until every glyph is inside the frame.
  let leading = baseLeading;
  let size = base;
  while (size > min && !passageFitsFrame(doc)) {
    if (leading > 2.15) {
      leading = Math.max(2.15, leading - 0.15);
    } else {
      size = Math.max(min, size - 0.5);
    }
    setFittedType(doc, size, leading);
  }
}

function watchPassageFit(doc: Document) {
  const flagged = doc as Document & { __homeHeroFitWatch?: boolean };
  if (flagged.__homeHeroFitWatch) return;
  const display = doc.getElementById("sentence-display");
  if (!display) return;
  flagged.__homeHeroFitWatch = true;
  const observer = new MutationObserver(() => {
    fitPassageToFrame(doc);
  });
  observer.observe(display, { childList: true, subtree: true, characterData: true });
}

function applyRouletteFrame(doc: Document, waiting = false) {
  if (!doc.getElementById(FRAME_STYLE_ID)) {
    const style = doc.createElement("style");
    style.id = FRAME_STYLE_ID;
    style.textContent = FRAME_CSS;
    (doc.head || doc.documentElement).appendChild(style);
  }
  markFrameViewport(doc);
  doc.body?.classList.add("is-hide-header");
  const display = doc.getElementById("sentence-display");
  display?.classList.add("show-ruby");
  const meta = doc.getElementById("meta-display");
  if (display) {
    display.style.color = "";
    display.style.letterSpacing = "";
    display.style.visibility = "";
  }
  if (meta) meta.style.visibility = waiting ? "hidden" : "";
  const daily = doc.getElementById("modal-daily-message");
  if (daily) daily.style.display = "none";
  const splash = doc.getElementById("splash-screen");
  if (splash) splash.style.display = "none";
  watchPassageFit(doc);
  fitPassageToFrame(doc);
}

function isIntroPassage(text: string) {
  return text.includes(INTRO_MARK);
}

function sentenceText(doc: Document) {
  const display = doc.getElementById("sentence-display");
  if (!display) return "";
  const clone = display.cloneNode(true) as HTMLElement;
  clone.querySelectorAll("rt").forEach((node) => node.remove());
  return (clone.textContent || "").trim();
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
        applyRouletteFrame(doc, false);
        setHomepageRouletteDuration(doc);
        if (typeof win.startRoulette === "function") {
          if (!readyAt) readyAt = Date.now();
          // The live app copies spin texts into memory asynchronously.
          // localStorage can already be filled before that copy finishes.
          if (Date.now() - readyAt > HOMEPAGE_READY_WAIT_MS) {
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
  timeoutMs = 16000,
) {
  const started = Date.now();
  let sawSpin = false;
  let lastText = "";
  let stableSince = 0;
  while (Date.now() - started < timeoutMs) {
    const text = sentenceText(doc);
    if (text && text !== "undefined" && text !== beforeText && !isIntroPassage(text) && text !== DRAW_LABEL) {
      sawSpin = true;
    }
    if (sawSpin && text && text !== "undefined" && !isIntroPassage(text) && text !== DRAW_LABEL) {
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
  if (fallback && fallback !== "undefined" && !isIntroPassage(fallback) && fallback !== DRAW_LABEL) {
    return fallback;
  }
  throw new Error("live omikuji passage did not settle");
}

async function spinLiveOmikujiOnce(iframe: HTMLIFrameElement) {
  const { win, doc } = await waitForLiveOmikuji(iframe);
  applyRouletteFrame(doc, false);
  setHomepageRouletteDuration(doc);
  const beforeText = sentenceText(doc);
  win.startRoulette?.();
  await sleep(400);
  if (sentenceText(doc) === "undefined") {
    // Retry only when the first spin never produced a live passage.
    await sleep(2800);
    if (sentenceText(doc) === "undefined") {
      win.startRoulette?.();
    }
  }
  await waitForSettledPassage(doc, beforeText);
  const rubyStarted = Date.now();
  while (Date.now() - rubyStarted < 2500) {
    applyRouletteFrame(doc, false);
    if (doc.getElementById("sentence-display")?.querySelector("rt")) break;
    await sleep(80);
  }
  applyRouletteFrame(doc, false);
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
  const [doorFaded, setDoorFaded] = useState(false);
  const [omikujiVisible, setOmikujiVisible] = useState(false);
  const [awaitingDraw, setAwaitingDraw] = useState(false);
  const [spinning, setSpinning] = useState(false);
  const fadeTimerRef = useRef<number | null>(null);
  const fadingRef = useRef(false);

  const clearFadeTimer = useCallback(() => {
    if (fadeTimerRef.current != null) {
      window.clearTimeout(fadeTimerRef.current);
      fadeTimerRef.current = null;
    }
  }, []);

  const returnToDoor = useCallback(() => {
    if (fadingRef.current) return;
    fadingRef.current = true;
    setSettled(false);
    setAwaitingDraw(false);
    setSpinning(false);
    setOmikujiVisible(false);
    clearFadeTimer();
    fadeTimerRef.current = window.setTimeout(() => {
      setDoorFaded(false);
      fadeTimerRef.current = window.setTimeout(() => {
        setActive(false);
        setIframeReady(false);
        setFrameSrc(null);
        pendingSpinRef.current = false;
        drawLockRef.current = false;
        fadingRef.current = false;
        fadeTimerRef.current = null;
      }, FADE_MS);
    }, FADE_MS);
  }, [clearFadeTimer]);

  const requestSpin = useCallback(async () => {
    const iframe = iframeRef.current;
    if (!iframe || drawLockRef.current) {
      if (!iframe) pendingSpinRef.current = true;
      return;
    }
    drawLockRef.current = true;
    setSpinning(true);
    try {
      await spinLiveOmikujiOnce(iframe);
      const doc = iframe.contentDocument;
      if (doc) applyRouletteFrame(doc, false);
      setSettled(true);
    } catch {
      const doc = iframe.contentDocument;
      const text = doc ? sentenceText(doc) : "";
      if (text && text !== "undefined" && !isIntroPassage(text) && text !== DRAW_LABEL) {
        if (doc) applyRouletteFrame(doc, false);
        setSettled(true);
        return;
      }
      pendingSpinRef.current = true;
      drawLockRef.current = false;
    } finally {
      setSpinning(false);
    }
  }, []);

  const onHeroTap = useCallback(() => {
    if (active || fadingRef.current) return;
    fadingRef.current = true;
    setActive(true);
    setSettled(false);
    setAwaitingDraw(false);
    setSpinning(false);
    setOmikujiVisible(false);
    pendingSpinRef.current = false;
    // Safari fails the homepage if /omikuji_bunko/ is preloaded in a hidden iframe.
    // Mount the live app only after the tap, and only inside this hero frame.
    // Do not start the roulette until the visitor taps 「くじを引く」.
    setFrameSrc(OMIKUJI_LIVE_SRC);
    window.requestAnimationFrame(() => setDoorFaded(true));
    clearFadeTimer();
    fadeTimerRef.current = window.setTimeout(() => {
      setOmikujiVisible(true);
      setAwaitingDraw(true);
      fadingRef.current = false;
      fadeTimerRef.current = null;
    }, FADE_MS);
  }, [active, clearFadeTimer]);

  const onDrawTap = useCallback(() => {
    if (!awaitingDraw || spinning || settled || fadingRef.current) return;
    setAwaitingDraw(false);
    pendingSpinRef.current = true;
    if (iframeReady) {
      pendingSpinRef.current = false;
      void requestSpin();
    }
  }, [awaitingDraw, spinning, settled, iframeReady, requestSpin]);

  const onPassageTap = useCallback(() => {
    if (awaitingDraw) {
      onDrawTap();
      return;
    }
    if (!settled) return;
    returnToDoor();
  }, [awaitingDraw, onDrawTap, settled, returnToDoor]);

  useEffect(() => {
    if (!active || !iframeReady || !pendingSpinRef.current) return;
    pendingSpinRef.current = false;
    void requestSpin();
  }, [active, iframeReady, requestSpin]);

  useEffect(() => {
    if (!iframeReady) return;
    const iframe = iframeRef.current;
    const doc = iframe?.contentDocument;
    if (!doc) return;
    applyRouletteFrame(doc, awaitingDraw);
    const refit = () => {
      const live = iframeRef.current?.contentDocument;
      if (live) applyRouletteFrame(live, awaitingDraw);
    };
    window.addEventListener("resize", refit);
    iframe.contentWindow?.addEventListener("resize", refit);
    return () => {
      window.removeEventListener("resize", refit);
      iframe.contentWindow?.removeEventListener("resize", refit);
    };
  }, [iframeReady, awaitingDraw]);

  useEffect(() => () => clearFadeTimer(), [clearFadeTimer]);

  return (
    <figure className="home-hero-figure" aria-label={label}>
      <div
        className={`home-hero-stage home-hero-stage--wide${active ? " is-omikuji" : ""}`}
      >
        <div className="home-hero-frame-box">
          <button
            type="button"
            className={`home-hero-tap${doorFaded ? " is-faded" : ""}`}
            onClick={onHeroTap}
            aria-label="おみくじ文庫を一度引く"
            aria-hidden={doorFaded}
            tabIndex={doorFaded ? -1 : 0}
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
              className={`home-hero-in-frame${omikujiVisible ? " is-visible" : ""}${awaitingDraw ? " is-waiting" : ""}`}
              title="おみくじ文庫の一節"
              src={frameSrc}
              onLoad={() => setIframeReady(true)}
            />
          ) : null}
          {awaitingDraw ? (
            <button
              type="button"
              className="home-hero-tap-wait"
              onClick={onDrawTap}
              aria-label="くじを引く"
            >
              くじを引く
            </button>
          ) : null}
          {active && frameSrc && !awaitingDraw ? (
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
