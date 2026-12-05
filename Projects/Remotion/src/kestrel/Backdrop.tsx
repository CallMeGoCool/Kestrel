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
  if (type === "dots") {
    const dot = mixHex(color, alt, 0.35);
    return (
      <AbsoluteFill
        style={{
          backgroundColor: color,
          backgroundImage: `radial-gradient(circle, ${dot} 0px, ${dot} 3.5px, transparent 4.5px)`,
          backgroundSize: "44px 44px",
          backgroundPosition: `${frame * 0.5}px ${frame * 0.3}px`,
        }}
      />
    );
  }
  if (type === "grid") {
    const line = mixHex(color, "#FFFFFF", 0.07);
    return (
      <AbsoluteFill
        style={{
          backgroundColor: color,
          backgroundImage: `linear-gradient(${line} 2px, transparent 2px), linear-gradient(90deg, ${line} 2px, transparent 2px)`,
          backgroundSize: "72px 72px",
          backgroundPosition: `${frame * 0.4}px ${frame * 0.4}px`,
        }}
      />
    );
  }
  if (type === "blueprint") {
    const base = "#16335F";
    const fine = mixHex(base, "#FFFFFF", 0.14);
    const bold = mixHex(base, "#FFFFFF", 0.3);
    return (
      <AbsoluteFill
        style={{
          backgroundColor: base,
          backgroundImage: `linear-gradient(${bold} 3px, transparent 3px), linear-gradient(90deg, ${bold} 3px, transparent 3px), linear-gradient(${fine} 1.5px, transparent 1.5px), linear-gradient(90deg, ${fine} 1.5px, transparent 1.5px)`,
          backgroundSize: "360px 360px, 360px 360px, 72px 72px, 72px 72px",
          backgroundPosition: `${frame * 0.3}px ${frame * 0.3}px`,
        }}
      />
    );
  }
  if (type === "waves") {
    const layers = [
      { y: 1250, amp: 38, speed: 1.1, period: 150, fill: mixHex(color, alt, 0.14) },
      { y: 1400, amp: 46, speed: -0.8, period: 190, fill: mixHex(color, alt, 0.24) },
      { y: 1560, amp: 52, speed: 0.6, period: 230, fill: mixHex(color, alt, 0.34) },
    ];
    return (
      <AbsoluteFill style={{ backgroundColor: color }}>
        <svg width="100%" height="100%" viewBox="0 0 1080 1920" preserveAspectRatio="none">
          {layers.map((l, i) => {
            const points = Array.from({ length: 37 }, (_, k) => `${k * 30} ${(l.y + Math.sin((k * 30 + frame * l.speed * 4) / l.period * Math.PI * 2) * l.amp).toFixed(1)}`);
            return <path key={i} d={`M 0 1920 L ${points.join(" L ")} L 1080 1920 Z`} fill={l.fill} />;
          })}
        </svg>
      </AbsoluteFill>
    );
  }
  if (type === "circle") {
    const r = 30 + Math.sin(frame / 40) * 1.5;
    return <AbsoluteFill style={{ background: `radial-gradient(circle at 50% 46%, ${mixHex(color, alt, 0.55)} 0%, ${mixHex(color, alt, 0.55)} ${r}%, ${color} ${r + 0.4}%)` }} />;
  }
  if (type === "noise") {
    return (
      <AbsoluteFill style={{ backgroundColor: color }}>
        <AbsoluteFill style={{ mixBlendMode: "overlay", opacity: 0.55 }}>
          <svg width="100%" height="100%">
            <filter id="kestrel-noise">
              <feTurbulence type="fractalNoise" baseFrequency={`${0.009 + Math.sin(frame / 80) * 0.002} 0.016`} numOctaves={3} seed={4} />
              <feColorMatrix type="saturate" values="0" />
            </filter>
            <rect width="100%" height="100%" filter="url(#kestrel-noise)" />
          </svg>
        </AbsoluteFill>
      </AbsoluteFill>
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
      {names.includes("light_leak") && (
        <AbsoluteFill
          style={{
            mixBlendMode: "screen",
            pointerEvents: "none",
            opacity: 0.26 + Math.sin(frame / 30) * 0.08,
            background: `radial-gradient(ellipse at ${20 + ((frame * 0.35) % 70)}% 18%, rgba(255,170,90,0.9) 0%, rgba(255,120,60,0) 55%)`,
          }}
        />
      )}
      {names.includes("dust") && (
        <AbsoluteFill style={{ pointerEvents: "none" }}>
          {Array.from({ length: 26 }, (_, i) => (
            <div
              key={i}
              style={{
                position: "absolute",
                left: (i * 379) % 1080,
                top: 1920 - ((frame * (0.8 + (i % 5) * 0.3) + i * 211) % 2100),
                width: 3 + (i % 4),
                height: 3 + (i % 4),
                borderRadius: "50%",
                background: "#FFFFFF",
                opacity: 0.25 + 0.35 * Math.abs(Math.sin(frame / 25 + i)),
              }}
            />
          ))}
        </AbsoluteFill>
      )}
      {names.includes("paper_texture") && (
        <AbsoluteFill style={{ mixBlendMode: "multiply", opacity: 0.16, pointerEvents: "none" }}>
          <svg width="100%" height="100%">
            <filter id="kestrel-paper">
              <feTurbulence type="fractalNoise" baseFrequency="0.04" numOctaves={4} seed={3} />
              <feColorMatrix type="saturate" values="0" />
            </filter>
            <rect width="100%" height="100%" filter="url(#kestrel-paper)" />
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
