import { useCurrentFrame } from "remotion";
import type { TextLayer, Theme } from "./types";
import { FONT_BODY, FONT_HEADING, easingOf, lerp, ramp, withAlpha } from "./util";

/**
 * On-screen text with ONE house style, so every box looks the same from shot to shot:
 *   - an explanatory text is always the same panel (full content width, accent edge, same radius, same shadow);
 *   - the plain names (fade, pop, slide_up) are replaced by one entrance per text kind;
 *   - every text leaves the same way (a short fade).
 * Only the "special" names change how a text arrives: word_by_word, highlight_sweep, scale_up, shake, count_up, typewriter.
 */
const PANEL_X = 140;
const PANEL_W = 800;
const HOUSE_ENTRANCE: Record<"attention" | "explanatory", string> = { attention: "pop", explanatory: "slide_up" };
const PLAIN = new Set(["", "none", "fade", "pop", "slide_up"]);
const EXIT_FRAMES = 8;

const countUp = (text: string, frame: number): string => {
  const t = 1 - Math.pow(1 - ramp(frame, 2, 34, easingOf("linear")), 3);
  return text.replace(/\d[\d,]*(?:\.\d+)?/g, (m) => {
    const clean = m.replace(/,/g, "");
    const target = parseFloat(clean);
    if (!Number.isFinite(target)) return m;
    const decimals = clean.includes(".") ? (clean.split(".")[1] ?? "").length : 0;
    if (!m.includes(",") && decimals === 0 && target >= 1000 && target <= 2100) return m; // a year stays a year
    const v = target * t;
    return m.includes(",") || target >= 10000
      ? v.toLocaleString("en-US", { minimumFractionDigits: decimals, maximumFractionDigits: decimals })
      : v.toFixed(decimals);
  });
};

export const TextLayerView: React.FC<{ layer: TextLayer; theme: Theme }> = ({ layer, theme }) => {
  const frame = useCurrentFrame();
  const p = theme.palette;
  const attention = layer.kind === "attention";
  const motion = PLAIN.has(layer.motion) ? HOUSE_ENTRANCE[layer.kind] : layer.motion;
  const lines = layer.lines.length ? layer.lines : [layer.content];
  const exit = 1 - ramp(frame, layer.frames - EXIT_FRAMES, EXIT_FRAMES, easingOf("linear"));
  let opacity = ramp(frame, 0, 10) * exit;
  let transform = "none";

  if (motion === "pop") {
    transform = `scale(${lerp(0.8, 1, ramp(frame, 0, 12, easingOf("back_out")))})`;
  } else if (motion === "slide_up") {
    transform = `translateY(${(1 - ramp(frame, 0, 12)) * 46}px)`;
  } else if (motion === "scale_up") {
    transform = `scale(${lerp(0.55, 1, ramp(frame, 0, 16, easingOf("back_out")))})`;
  } else if (motion === "shake") {
    const decay = 1 - ramp(frame, 0, 14, easingOf("linear"));
    transform = `translateX(${Math.sin(frame * 2.4) * 16 * decay}px) scale(${lerp(0.9, 1, ramp(frame, 0, 8))})`;
  } else if (motion === "typewriter") {
    opacity = exit;
  } else if (motion === "word_by_word") {
    opacity = exit;
  }

  let typed = Math.floor(frame / 1.5);
  let order = 0;
  const lineView = (line: string, i: number) => {
    let content: React.ReactNode = line;
    if (motion === "typewriter") {
      content = line.slice(0, Math.max(0, typed));
      typed -= line.length;
    } else if (motion === "count_up") {
      content = countUp(line, frame);
    } else if (motion === "word_by_word") {
      content = line.split(" ").map((word, k) => {
        const t = ramp(frame, order++ * 4 + 2, 8, easingOf("back_out"));
        return (
          <span key={k} style={{ display: "inline-block", opacity: Math.min(1, t * 1.6), transform: `translateY(${(1 - t) * 26}px) scale(${lerp(0.85, 1, t)})`, marginRight: "0.28em" }}>
            {word}
          </span>
        );
      });
    } else if (motion === "highlight_sweep") {
      const sweep = ramp(frame, 6 + i * 8, 14);
      return (
        <div key={i} style={{ position: "relative", display: "inline-block", ...lineStyle }}>
          <span style={{ position: "absolute", left: 0, bottom: "6%", height: "46%", width: `${sweep * 100}%`, background: withAlpha(p.accent, 0.55), borderRadius: 6 }} />
          <span style={{ position: "relative" }}>{line}</span>
        </div>
      );
    }
    return (
      <div key={i} style={lineStyle}>
        {content}
      </div>
    );
  };

  const lineStyle: React.CSSProperties = {
    fontFamily: attention ? FONT_HEADING : FONT_BODY,
    fontSize: layer.font_px,
    lineHeight: 1.12,
    textAlign: "center",
    color: p.text,
    textShadow: attention ? "0 4px 18px rgba(0,0,0,0.85), 0 0 3px rgba(0,0,0,0.9)" : "none",
    whiteSpace: "nowrap",
    fontVariantNumeric: "tabular-nums",
  };

  const where = layer.panel
    ? { left: PANEL_X, top: layer.rect.y, width: PANEL_W, height: layer.rect.h }
    : { left: layer.rect.x, top: layer.rect.y, width: layer.rect.w, height: layer.rect.h };
  return (
    <div
      style={{
        position: "absolute",
        ...where,
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        justifyContent: "center",
        padding: 28,
        boxSizing: "border-box",
        borderRadius: 28,
        background: layer.panel ? withAlpha(p.surface, 0.9) : "transparent",
        borderLeft: layer.panel ? `8px solid ${p.accent}` : "none",
        boxShadow: layer.panel ? "0 10px 30px rgba(0,0,0,0.35)" : "none",
        opacity,
        transform,
      }}
    >
      {lines.map(lineView)}
    </div>
  );
};
