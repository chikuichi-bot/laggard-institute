import { assetUrl } from "@/lib/asset-path";
import {
  HOME_HERO_ALT,
  HOME_HERO_DATE,
  HOME_HERO_PLACE,
  HOME_HERO_SRC,
} from "@/lib/home-hero";

export default function HomeHeroImage() {
  const caption = [HOME_HERO_DATE, HOME_HERO_PLACE].filter(Boolean).join(" ");
  const label = caption || HOME_HERO_ALT;

  return (
    <figure className="home-hero-figure" aria-label={label}>
      <div className="home-hero-stage home-hero-stage--wide">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          className="home-hero-photo"
          src={assetUrl(HOME_HERO_SRC)}
          alt={HOME_HERO_ALT}
          width={1600}
          height={900}
          decoding="async"
        />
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
