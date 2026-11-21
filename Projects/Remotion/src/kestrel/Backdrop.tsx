import { AbsoluteFill, useCurrentFrame } from "remotion";
import type { Backdrop } from "./types";
import { mixHex } from "./util";

export const BackdropView: React.FC<{ backdrop: Backdrop }> = ({ backdrop }) => {
  const frame = useCurrentFrame();
  const { color, color_alt: alt, type } = backdrop;
  if (type === "gradient") {
    return <AbsoluteFill style={{ background: `linear-gradient(165deg, ${color} 0%, ${mixHex(color, alt, 0.25)} 100%)` }} />;
  }
  if (type === "spotlight") {
    const drift = Math.sin(frame / 90) * 6;
    return (
      <AbsoluteFill
        style={{
          background: `radial-gradient(circle at ${50 + drift}% 36%, ${mixHex(color, "#FFFFFF", 0.12)} 0%, ${color} 55%, ${mixHex(color, "#000000", 0.5)} 100%)`,
        }}
      />
    );
  }
  if (type === "stripes") {
    return (
      <AbsoluteFill
        style={{
          backgroundColor: color,
          backgroundImage: `repeating-linear-gradient(115deg, transparent 0px, transparent 54px, ${mixHex(color, alt, 0.12)} 54px, ${mixHex(color, alt, 0.12)} 108px)`,
          backgroundPosition: `${frame * 0.6}px 0`,
        }}
      />
    );
  }
  return <AbsoluteFill style={{ backgroundColor: color }} />;
};

/** Film grain and vignette over the whole shot: the "less plastic" finish. Unknown overlay names are ignored. */
export const OverlaysView: React.FC<{ names: string[] }> = ({ names }) => {
  const frame = useCurrentFrame();
  return (
    <>
      {names.includes("grain") && (
        <AbsoluteFill style={{ mixBlendMode: "overlay", opacity: 0.22, pointerEvents: "none" }}>
          <svg width="100%" height="100%">
            <filter id="kestrel-grain">
              <feTurbulence type="fractalNoise" baseFrequency="0.85" numOctaves={2} seed={frame % 11} />
              <feColorMatrix type="saturate" values="0" />
            </filter>
            <rect width="100%" height="100%" filter="url(#kestrel-grain)" />
          </svg>
        </AbsoluteFill>
      )}
      {names.includes("vignette") && (
        <AbsoluteFill
          style={{ background: "radial-gradient(ellipse at 50% 45%, rgba(0,0,0,0) 55%, rgba(0,0,0,0.5) 100%)", pointerEvents: "none" }}
        />
      )}
    </>
  );
};

/** Darkens the top and bottom of a shot that has pictures, so text and subtitles stay readable on any picture. */
export const ScrimView: React.FC<{ top: number; bottom: number }> = ({ top, bottom }) => (
  <>
    <AbsoluteFill
      style={{
        height: "34%",
        background: `linear-gradient(180deg, rgba(0,0,0,${top}) 0%, rgba(0,0,0,0) 100%)`,
        pointerEvents: "none",
      }}
    />
    <AbsoluteFill
      style={{
        top: "auto",
        height: "42%",
        background: `linear-gradient(0deg, rgba(0,0,0,${bottom}) 0%, rgba(0,0,0,0) 100%)`,
        pointerEvents: "none",
      }}
    />
  </>
);
