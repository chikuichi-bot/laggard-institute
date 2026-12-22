import type { Metadata, Viewport } from "next";
import { INSTITUTE_NAME } from "@/lib/constants";
import { isLolipopMinimal } from "@/lib/site-mode";
import "./globals.css";

export const metadata: Metadata = {
  metadataBase: new URL("https://lagado.jp"),
  title: INSTITUTE_NAME,
  description: isLolipopMinimal
    ? "営業日・地図・連絡。京都・北白川。"
    : "古道具と、街や海で拾ったものと、言葉の標本。淡嶋健仁の工房。",
  // Root homepage is published at https://lagado.jp/ (not /lagado2026/).
  alternates: {
    canonical: "/",
  },
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="ja">
      <head>
        <meta httpEquiv="Cache-Control" content="no-cache, no-store, must-revalidate" />
        <meta httpEquiv="Pragma" content="no-cache" />
      </head>
      <body>{children}</body>
    </html>
  );
}
