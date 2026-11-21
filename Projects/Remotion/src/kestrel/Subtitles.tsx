import { interpolate, useCurrentFrame } from "remotion";
import type { Subtitles, Theme } from "./types";
import { FONT_HEADING, easingOf, ramp } from "./util";

const OUTLINE = "0 0 6px #000, 0 3px 14px rgba(0,0,0,0.9), 2px 2px 0 #000, -2px 2px 0 #000, 2px -2px 0 #000, -2px -2px 0 #000";

/** Subtitles of one shot. Regular: a card of a few words, the spoken word lit, emphasised words in the accent colour.
 *  Kinetic: one big word at a time. Frames count from the start of the shot. */
export const SubtitleView: React.FC<{ subtitles: Subtitles; theme: Theme }> = ({ subtitles, theme }) => {
  const frame = useCurrentFrame();
  const p = theme.palette;
  const r = subtitles.rect;
  const card = subtitles.cards.find((c) => frame >= c.from && frame < c.to);
  if (!card) {
    return null;
  }
  const t = ramp(frame, card.from, 5);
  const wrapper: React.CSSProperties = {
    position: "absolute",
    left: r.x,
    top: r.y,
    width: r.w,
    height: r.h,
    display: "flex",
    alignItems: "flex-end",
    justifyContent: "center",
    textAlign: "center",
    paddingBottom: 10,
    boxSizing: "border-box",
  };

  if (subtitles.style === "kinetic") {
    const word = [...card.words].reverse().find((w) => frame >= w.from) ?? card.words[0];
    const pop = interpolate(ramp(frame, word.from, 8, easingOf("back_out")), [0, 1], [0.6, 1]);
    return (
      <div style={wrapper}>
        <div
          style={{
            fontFamily: FONT_HEADING,
            fontSize: Math.min(220, Math.floor((r.w * 1.1) / Math.max(3, word.text.length))),
            color: word.emphasis ? p.accent : p.highlight,
            textShadow: OUTLINE,
            textTransform: "uppercase",
            transform: `scale(${pop})`,
          }}
        >
          {word.text}
        </div>
      </div>
    );
  }

  const chars = card.words.reduce((n, w) => n + w.text.length + 1, 0);
  const lines = chars > 18 ? 2 : 1;
  const size = Math.max(40, Math.min(88, Math.floor((r.w * lines) / (chars * 0.6)), Math.floor((r.h - 12) / (lines * 1.18))));
  return (
    <div style={wrapper}>
      <div
        style={{
          fontFamily: FONT_HEADING,
          fontSize: size,
          lineHeight: 1.12,
          color: p.text,
          textShadow: OUTLINE,
          maxWidth: r.w,
          opacity: t,
          transform: `translateY(${(1 - t) * 14}px)`,
        }}
      >
        {card.words.map((w, i) => {
          const active = frame >= w.from && frame < Math.max(w.to, w.from + 4);
          return (
            <span
              key={i}
              style={{
                display: "inline-block",
                marginRight: "0.28em",
                color: active ? p.highlight : w.emphasis ? p.accent : p.text,
                transform: w.emphasis ? "scale(1.06)" : "none",
              }}
            >
              {w.text}
            </span>
          );
        })}
      </div>
    </div>
  );
};
