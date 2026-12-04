import type { Metadata } from "next";
import SiteShell from "@/components/SiteShell";
import { assetUrl } from "@/lib/asset-path";
import { INSTITUTE_NAME } from "@/lib/constants";
import { MUSICA_ICON_CANDIDATES } from "@/lib/musica-icons";

export const metadata: Metadata = {
  title: `Musica Physica アイコン候補 | ${INSTITUTE_NAME}`,
  description:
    "Musica Physica ボタン用の「音楽 × 地球」アイコン候補10案の比較ギャラリー。",
  robots: {
    index: false,
    follow: false,
  },
};

export default function MusicaIconsPage() {
  return (
    <SiteShell tagline="Musica Physica ボタン用アイコン候補（10案）">
      <article className="content-card content-card--musica-icons">
        <header className="musica-icons-header">
          <p className="musica-icons-eyebrow">MUSICA PHYSICA · ICON CANDIDATES</p>
          <h2 className="musica-icons-title">Musica Physica アイコン候補（10案）</h2>
          <p className="musica-icons-lead">
            「音楽 × 地球」をモチーフにした10案です。大きいプレビュー（160px）、白背景での縮小表示（48px）、サイト上のボタン実寸イメージを並べて比較できます。
          </p>
        </header>

        <ol className="musica-icons-grid">
          {MUSICA_ICON_CANDIDATES.map((item) => {
            const iconSrc = assetUrl(item.src);
            return (
              <li key={item.id} className="musica-icon-card">
                <div className="musica-icon-card-head">
                  <div className="musica-icon-card-title-row">
                    <span className="musica-icon-badge">{item.label}</span>
                    <h3 className="musica-icon-name">{item.title}</h3>
                  </div>
                  <span className="musica-icon-file">{item.id}.svg</span>
                </div>

                <p className="musica-icon-desc">{item.description}</p>

                <div className="musica-icon-previews">
                  <div className="musica-icon-stage musica-icon-stage--large">
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img
                      src={iconSrc}
                      alt={`${item.label} ${item.title}`}
                      width={160}
                      height={160}
                      className="musica-icon-img musica-icon-img--large"
                    />
                    <span className="musica-icon-caption">160px · クリーム背景</span>
                  </div>

                  <div className="musica-icon-subcol">
                    <div className="musica-icon-stage musica-icon-stage--white">
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      <img
                        src={iconSrc}
                        alt=""
                        width={48}
                        height={48}
                        className="musica-icon-img musica-icon-img--small"
                      />
                      <span className="musica-icon-caption">48px · 白背景</span>
                    </div>

                    <div className="musica-icon-button-demos" aria-label={`${item.label} ボタン実寸プレビュー`}>
                      <span className="musica-icon-caption">ボタン実寸イメージ</span>

                      <div className="musica-icon-button-row">
                        <span className="musica-preview-pill">
                          {/* eslint-disable-next-line @next/next/no-img-element */}
                          <img
                            src={iconSrc}
                            alt=""
                            width={24}
                            height={24}
                            className="musica-preview-pill-icon"
                          />
                          <span className="musica-preview-pill-label">Musica Physica</span>
                        </span>

                        <span className="musica-preview-tile">
                          <span className="musica-preview-tile-box">
                            {/* eslint-disable-next-line @next/next/no-img-element */}
                            <img
                              src={iconSrc}
                              alt=""
                              width={36}
                              height={36}
                              className="musica-preview-tile-icon"
                            />
                          </span>
                          <span className="musica-preview-tile-label">Musica Physica</span>
                        </span>
                      </div>
                    </div>
                  </div>
                </div>
              </li>
            );
          })}
        </ol>
      </article>
    </SiteShell>
  );
}
