"use client";

import { INSTITUTE_NAME } from "@/lib/constants";
import { HOME_HREF } from "@/lib/asset-path";
import { isLolipopMinimal } from "@/lib/site-mode";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import { getNavItems, type SectionId } from "@/lib/sections";

type SiteShellProps = {
  tagline?: string;
  children: React.ReactNode;
};

function activeId(pathname: string): SectionId {
  if (pathname === "/") return "home";
  const match = getNavItems().find(
    (item) => !item.external && item.href !== "/" && pathname.startsWith(item.href),
  );
  return match?.id ?? "home";
}

export default function SiteShell({ tagline, children }: SiteShellProps) {
  const pathname = usePathname();
  const current = activeId(pathname);
  const isHome = current === "home";
  const [navRevealed, setNavRevealed] = useState(false);
  const resolvedTagline =
    tagline ?? (isLolipopMinimal ? "営業日・地図・連絡。" : "古道具と、拾ったものと、");

  return (
    <div className="site">
      <header className="site-header">
        {process.env.NEXT_PUBLIC_HOME_AT_ROOT === "1" ? (
          <a href={HOME_HREF}>
            <h1>{INSTITUTE_NAME}</h1>
          </a>
        ) : (
          <Link href={HOME_HREF}>
            <h1>{INSTITUTE_NAME}</h1>
          </Link>
        )}
        {resolvedTagline ? <p className="tagline">{resolvedTagline}</p> : null}
      </header>

      <main className="site-main">
        {isHome ? (
          <button
            type="button"
            className="home-nav-reveal"
            onClick={() => setNavRevealed(true)}
            aria-label="項目を表示"
            aria-expanded={navRevealed}
          >
            <span className="home-nav-reveal__lines" aria-hidden="true" />
          </button>
        ) : null}
        <nav
          className={`site-nav action-bar${isHome ? " site-nav--home" : ""}${navRevealed ? " is-revealed" : ""}`}
          aria-label="サイト内ナビゲーション"
        >
          {getNavItems().map((item) =>
            item.external ? (
              <a
                key={item.id}
                href={item.href}
                className="action-btn"
                {...(item.href.startsWith("http://") || item.href.startsWith("https://")
                  ? { target: "_blank", rel: "noopener noreferrer" }
                  : {})}
              >
                {item.label}
              </a>
            ) : (
              <Link
                key={item.id}
                href={item.href}
                className={`action-btn${current === item.id ? " active" : ""}`}
              >
                {item.label}
              </Link>
            ),
          )}
        </nav>

        <div className="site-content">{children}</div>
      </main>
    </div>
  );
}
