import { Img, interpolate, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import type { AvatarLayer, ElementLayer, ImageLayer, TextLayer, Theme } from "./types";
import { FONT_BODY, FONT_HEADING, asStrings, clamp01, easingOf, lerp, ramp, withAlpha } from "./util";
import { ChartView, ComparisonView, CounterView, StatView, TableView, TimelineView } from "./Elements";

const box = (r: { x: number; y: number; w: number; h: number }): React.CSSProperties => ({
  position: "absolute",
  left: r.x,
  top: r.y,
  width: r.w,
  height: r.h,
});

/** How a layer arrives: fade, pop_in (springy scale) or slide_in. Returns opacity and a transform. */
const entrance = (name: string, frame: number): { opacity: number; transform: string } => {
  const t = ramp(frame, 0, 9);
  if (name === "pop_in") {
    const s = interpolate(ramp(frame, 0, 12, easingOf("back_out")), [0, 1], [0.82, 1]);
    return { opacity: clamp01(t * 1.4), transform: `scale(${s})` };
  }
  if (name === "slide_in") {
    return { opacity: t, transform: `translateX(${(1 - t) * 90}px)` };
  }
  return { opacity: t, transform: "none" };
};

export const ImageLayerView: React.FC<{ layer: ImageLayer }> = ({ layer }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const m = layer.motion;
  const e = easingOf(m.easing)(clamp01(frame / Math.max(1, m.frames || layer.frames)));
  const scale = lerp(m.scale[0], m.scale[1], e) * (layer.zoom ?? 1);
  const panX = lerp(m.pan[0][0], m.pan[1][0], e) * layer.rect.w;
  const panY = lerp(m.pan[0][1], m.pan[1][1], e) * layer.rect.h;
  const bob = m.bob ? Math.sin(frame / (fps * 0.45)) * m.bob * layer.rect.h : 0;
  const wobble = m.wobble ? Math.sin(frame / 6) * m.wobble : 0;
  const shakeX = m.shake ? Math.sin(frame * 12.9898) * m.shake * layer.rect.w : 0;
  const shakeY = m.shake ? Math.cos(frame * 78.233) * m.shake * layer.rect.h : 0;
  const enter = entrance(layer.enter, frame);
  const [fx, fy] = layer.focus;
  return (
    <div
      style={{
        ...box(layer.rect),
        overflow: layer.cutout ? "visible" : "hidden",
        borderRadius: layer.card ? 28 : 0,
        boxShadow: layer.card ? "0 18px 60px rgba(0,0,0,0.55)" : "none",
        opacity: enter.opacity,
        transform: `rotate(${layer.rotation + wobble}deg) ${enter.transform}`,
      }}
    >
      <Img
        src={staticFile(layer.src)}
        style={{
          width: "100%",
          height: "100%",
          objectFit: layer.fit,
          objectPosition: `${fx * 100}% ${fy * 100}%`,
          transformOrigin: `${fx * 100}% ${fy * 100}%`,
          transform: `translate(${panX + shakeX}px, ${panY + bob + shakeY}px) scale(${scale})`,
          filter: layer.cutout
            ? "drop-shadow(0 22px 40px rgba(0,0,0,0.55))"
            : layer.blur
              ? `blur(${layer.blur}px) brightness(${1 - (layer.dim ?? 0)})`
              : "none",
        }}
      />
    </div>
  );
};

export const LegacyTextLayerView: React.FC<{ layer: TextLayer; theme: Theme }> = ({ layer, theme }) => {
  const frame = useCurrentFrame();
  const p = theme.palette;
  const attention = layer.kind === "attention";
  const fadeOut = 1 - ramp(frame, layer.frames - 8, 8, easingOf("linear"));
  let opacity = ramp(frame, 0, 8) * fadeOut;
  let transform = "none";
  let lines = layer.lines.length ? layer.lines : [layer.content];
  if (layer.motion === "pop") {
    transform = `scale(${interpolate(ramp(frame, 0, 12, easingOf("back_out")), [0, 1], [0.8, 1])})`;
  } else if (layer.motion === "slide_up") {
    transform = `translateY(${(1 - ramp(frame, 0, 12)) * 46}px)`;
  } else if (layer.motion === "typewriter") {
    const shown = Math.floor(frame / 1.5);
    let left = shown;
    lines = lines.map((line) => {
      const part = line.slice(0, Math.max(0, left));
      left -= line.length;
      return part;
    });
    opacity = fadeOut;
  }
  return (
    <div
      style={{
        ...box(layer.rect),
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        justifyContent: "center",
        padding: 28,
        boxSizing: "border-box",
        borderRadius: 28,
        background: layer.panel ? withAlpha(p.surface, 0.9) : "transparent",
        borderLeft: layer.panel ? `8px solid ${p.accent}` : "none",
        opacity,
        transform,
      }}
    >
      {lines.map((line, i) => (
        <div
          key={i}
          style={{
            fontFamily: attention ? FONT_HEADING : FONT_BODY,
            fontSize: layer.font_px,
            lineHeight: 1.12,
            textAlign: "center",
            color: attention ? p.text : p.text,
            textShadow: attention ? "0 4px 18px rgba(0,0,0,0.85), 0 0 3px rgba(0,0,0,0.9)" : "none",
            whiteSpace: "nowrap",
          }}
        >
          {line}
        </div>
      ))}
    </div>
  );
};

export { TextLayerView } from "./TextMotion";

const FlowElement: React.FC<{ layer: ElementLayer; theme: Theme; steps: string[]; numbered: boolean }> = ({ layer, theme, steps, numbered }) => {
  const frame = useCurrentFrame();
  const p = theme.palette;
  const gap = steps.length > 1 ? Math.min(34, layer.rect.h * 0.04) : 0;
  const cardH = (layer.rect.h - gap * Math.max(0, steps.length - 1)) / Math.max(1, steps.length);
  const font = Math.max(26, Math.min(layer.font_px ?? 54, cardH * 0.36));
  return (
    <div style={{ ...box(layer.rect), display: "flex", flexDirection: "column", justifyContent: "space-between" }}>
      {steps.map((step, i) => {
        const t = ramp(frame, i * 10, 12);
        return (
          <div
            key={i}
            style={{
              height: cardH,
              display: "flex",
              alignItems: "center",
              gap: 24,
              padding: "0 28px",
              boxSizing: "border-box",
              borderRadius: 24,
              background: withAlpha(p.surface, 0.94),
              borderLeft: `8px solid ${i === steps.length - 1 ? p.highlight : p.accent}`,
              boxShadow: "0 10px 30px rgba(0,0,0,0.35)",
              opacity: t,
              transform: `translateY(${(1 - t) * 40}px)`,
            }}
          >
            {numbered && (
              <div
                style={{
                  flex: "0 0 auto",
                  width: font * 1.5,
                  height: font * 1.5,
                  borderRadius: "50%",
                  background: p.accent,
                  color: p.text_dark,
                  fontFamily: FONT_HEADING,
                  fontSize: font * 0.95,
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                }}
              >
                {i + 1}
              </div>
            )}
            <div style={{ fontFamily: FONT_BODY, fontSize: font, lineHeight: 1.12, color: p.text }}>{step}</div>
          </div>
        );
      })}
    </div>
  );
};

/** Elements the renderer knows: flow (numbered cards) and list. Anything else shows its content as plain cards for now. */
export const ElementLayerView: React.FC<{ layer: ElementLayer; theme: Theme }> = ({ layer, theme }) => {
  switch (layer.kind) {
    case "stat":
      return <StatView layer={layer} theme={theme} />;
    case "counter":
      return <CounterView layer={layer} theme={theme} />;
    case "comparison":
      return <ComparisonView layer={layer} theme={theme} />;
    case "chart":
      return <ChartView layer={layer} theme={theme} />;
    case "table":
      return <TableView layer={layer} theme={theme} />;
    case "timeline":
      return <TimelineView layer={layer} theme={theme} />;
  }
  const steps = asStrings(layer.content.steps ?? layer.content.items);
  if (layer.kind === "flow") {
    return <FlowElement layer={layer} theme={theme} steps={steps} numbered />;
  }
  if (layer.kind === "list") {
    return <FlowElement layer={layer} theme={theme} steps={steps} numbered={false} />;
  }
  const fallback = steps.length
    ? steps
    : Object.entries(layer.content).map(([k, v]) => `${k}: ${typeof v === "string" ? v : JSON.stringify(v)}`);
  return <FlowElement layer={layer} theme={theme} steps={fallback.length ? fallback : [layer.kind]} numbered={false} />;
};

export const AvatarLayerView: React.FC<{ layer: AvatarLayer }> = ({ layer }) => {
  const frame = useCurrentFrame();
  const t = ramp(frame, 0, 12);
  const bob = layer.motion === "bob" ? Math.sin(frame / 14) * 5 : 0;
  return (
    <Img
      src={staticFile(layer.src)}
      style={{
        ...box(layer.rect),
        opacity: t,
        transform: `translateY(${(1 - t) * 50 + bob}px)`,
        filter: "drop-shadow(0 14px 24px rgba(0,0,0,0.45))",
      }}
    />
  );
};
