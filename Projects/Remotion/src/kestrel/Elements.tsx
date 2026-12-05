import { useCurrentFrame } from "remotion";
import type { ElementLayer, Rect, Theme } from "./types";
import { FONT_BODY, FONT_HEADING, clamp01, lerp, ramp, withAlpha } from "./util";

/**
 * Data and typographic elements: stat, counter, comparison, chart (bar, line, pie, donut), table, timeline.
 * Each one fills only the rectangle the compiler gave it, sizes its type from that rectangle, and builds itself
 * in a staggered reveal. It decides nothing about where it sits on the screen.
 */
type Props = { layer: ElementLayer; theme: Theme };

const place = (r: Rect): React.CSSProperties => ({ position: "absolute", left: r.x, top: r.y, width: r.w, height: r.h });
const str = (v: unknown): string => (typeof v === "string" ? v : v === null || v === undefined ? "" : String(v));
const arr = (v: unknown): unknown[] => (Array.isArray(v) ? v : []);
const obj = (v: unknown): Record<string, unknown> =>
  v !== null && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, unknown>) : {};
const num = (v: unknown): number => {
  const n = typeof v === "number" ? v : parseFloat(str(v).replace(/,/g, ""));
  return Number.isFinite(n) ? n : 0;
};
const colour = (theme: Theme, key: string, fallback: string): string => theme.palette[key] ?? fallback;
const easeOut = (t: number): number => 1 - Math.pow(1 - clamp01(t), 3);
const grouped = (n: number, decimals = 0): string =>
  n.toLocaleString("en-US", { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
const clamp = (v: number, lo: number, hi: number): number => Math.max(lo, Math.min(hi, v));

const card = (theme: Theme): React.CSSProperties => ({
  background: withAlpha(colour(theme, "surface", "#1E222B"), 0.94),
  borderRadius: 24,
  boxShadow: "0 10px 30px rgba(0,0,0,0.35)",
});

// ----------------------------------------------------------------------
// Stat and counter: one big number with a caption
// ----------------------------------------------------------------------

type BigProps = {
  rect: Rect;
  theme: Theme;
  prefix: string;
  value: number;
  from: number;
  decimals: number;
  suffix: string;
  group: boolean;
  caption: string;
  animated: boolean;
};

const BigNumber: React.FC<BigProps> = ({ rect, theme, prefix, value, from, decimals, suffix, group, caption, animated }) => {
  const frame = useCurrentFrame();
  const p = theme.palette;
  const format = (n: number): string => (group ? grouped(n, decimals) : n.toFixed(decimals));
  const shown = animated ? lerp(from, value, easeOut(ramp(frame, 4, 40))) : value;
  const widest = prefix + format(Math.max(Math.abs(value), Math.abs(from))) + suffix;
  const font = clamp(rect.w / Math.max(4, widest.length * 0.62), 80, 230);
  const enter = ramp(frame, 0, 10);
  const bar = ramp(frame, 8, 22);
  const cap = ramp(frame, 16, 14);
  return (
    <div style={{ ...place(rect), display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", gap: 26 }}>
      <div
        style={{
          fontFamily: FONT_HEADING,
          fontSize: font,
          lineHeight: 1,
          color: colour(theme, "highlight", p.accent),
          textShadow: "0 6px 24px rgba(0,0,0,0.7)",
          opacity: enter,
          transform: `scale(${lerp(0.9, 1, enter)})`,
          whiteSpace: "nowrap",
        }}
      >
        {prefix}
        {format(shown)}
        {suffix}
      </div>
      <div style={{ height: 10, width: rect.w * 0.42 * bar, borderRadius: 5, background: p.accent }} />
      <div
        style={{
          fontFamily: FONT_BODY,
          fontSize: 50,
          lineHeight: 1.18,
          color: p.text,
          textAlign: "center",
          maxWidth: rect.w * 0.92,
          opacity: cap,
          transform: `translateY(${(1 - cap) * 20}px)`,
          textShadow: "0 3px 14px rgba(0,0,0,0.75)",
        }}
      >
        {caption}
      </div>
    </div>
  );
};

const parseStat = (raw: string) => {
  const m = raw.match(/^(\D*?)(-?\d[\d,]*(?:\.\d+)?)(.*)$/);
  if (!m) return null;
  const digits = m[2].replace(/,/g, "");
  const decimals = digits.includes(".") ? (digits.split(".")[1] ?? "").length : 0;
  const value = parseFloat(digits);
  const looksLikeYear = !m[2].includes(",") && decimals === 0 && value >= 1000 && value <= 2100 && m[3].trim() === "";
  return { prefix: m[1], value, decimals, suffix: m[3], group: m[2].includes(",") || value >= 10000, animated: !looksLikeYear };
};

export const StatView: React.FC<Props> = ({ layer, theme }) => {
  const raw = str(layer.content.value);
  const parsed = parseStat(raw);
  const caption = str(layer.content.caption);
  if (!parsed) {
    return (
      <BigNumber rect={layer.rect} theme={theme} prefix={raw} value={0} from={0} decimals={0} suffix="" group={false} caption={caption} animated={false} />
    );
  }
  return <BigNumber rect={layer.rect} theme={theme} {...parsed} from={0} caption={caption} />;
};

export const CounterView: React.FC<Props> = ({ layer, theme }) => {
  const to = num(layer.content.to);
  const from = num(layer.content.from);
  const unit = str(layer.content.unit);
  const toText = str(layer.content.to);
  const decimals = toText.includes(".") ? (toText.split(".")[1] ?? "").length : 0;
  const suffix = unit && /^[A-Za-z]/.test(unit) ? ` ${unit}` : unit;
  return (
    <BigNumber
      rect={layer.rect}
      theme={theme}
      prefix=""
      value={to}
      from={from}
      decimals={decimals}
      suffix={suffix}
      group={Math.abs(to) >= 10000 || toText.includes(",")}
      caption={str(layer.content.caption)}
      animated
    />
  );
};

// ----------------------------------------------------------------------
// Comparison: two cards, one above the other (best on a tall screen), with a VS badge between them
// ----------------------------------------------------------------------

export const ComparisonView: React.FC<Props> = ({ layer, theme }) => {
  const frame = useCurrentFrame();
  const p = theme.palette;
  const sides = [obj(layer.content.left), obj(layer.content.right)];
  const gap = 44;
  const cardH = Math.min(layer.rect.h, 1000) / 2 - gap / 2;
  const maxPoints = Math.max(1, ...sides.map((s) => arr(s.points).length));
  const titleFont = clamp(cardH * 0.2, 40, 60);
  const pointFont = clamp((cardH - titleFont * 1.7 - 56) / maxPoints / 1.45, 26, 44);
  const accents = [p.accent, colour(theme, "accent_alt", p.accent)];
  const total = cardH * 2 + gap;
  const top = (layer.rect.h - total) / 2;
  return (
    <div style={{ ...place(layer.rect) }}>
      {sides.map((side, i) => {
        const t = ramp(frame, i * 12, 14);
        return (
          <div
            key={i}
            style={{
              ...card(theme),
              position: "absolute",
              left: 0,
              top: top + i * (cardH + gap),
              width: layer.rect.w,
              height: cardH,
              boxSizing: "border-box",
              padding: "26px 36px",
              borderLeft: `10px solid ${accents[i]}`,
              overflow: "hidden",
              opacity: t,
              transform: `translateX(${(1 - t) * (i === 0 ? -70 : 70)}px)`,
            }}
          >
            <div style={{ fontFamily: FONT_HEADING, fontSize: titleFont, lineHeight: 1.05, color: accents[i], marginBottom: 14 }}>
              {str(side.title)}
            </div>
            {arr(side.points).map((point, k) => {
              const pt = ramp(frame, 14 + i * 12 + k * 8, 10);
              return (
                <div
                  key={k}
                  style={{
                    fontFamily: FONT_BODY,
                    fontSize: pointFont,
                    lineHeight: 1.18,
                    color: p.text,
                    marginTop: 8,
                    paddingLeft: 30,
                    position: "relative",
                    opacity: pt,
                    transform: `translateY(${(1 - pt) * 14}px)`,
                  }}
                >
                  <span style={{ position: "absolute", left: 0, top: pointFont * 0.42, width: 14, height: 14, borderRadius: 7, background: accents[i] }} />
                  {str(point)}
                </div>
              );
            })}
          </div>
        );
      })}
      <div
        style={{
          position: "absolute",
          left: layer.rect.w / 2 - 44,
          top: top + cardH + gap / 2 - 44,
          width: 88,
          height: 88,
          borderRadius: 44,
          background: p.text,
          color: p.text_dark,
          fontFamily: FONT_HEADING,
          fontSize: 38,
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          boxShadow: "0 8px 24px rgba(0,0,0,0.5)",
          transform: `scale(${ramp(frame, 22, 12)})`,
        }}
      >
        VS
      </div>
    </div>
  );
};

// ----------------------------------------------------------------------
// Chart: bar, line, pie, donut
// ----------------------------------------------------------------------

const PALETTE_ROLES = ["accent", "accent_alt", "highlight", "muted", "text"];

export const ChartView: React.FC<Props> = ({ layer, theme }) => {
  const frame = useCurrentFrame();
  const p = theme.palette;
  const kind = str(layer.content.type) || "bar";
  const labels = arr(layer.content.labels).map(str).slice(0, 8);
  const values = arr(layer.content.values).map(num).slice(0, labels.length);
  const unit = str(layer.content.unit);
  const title = str(layer.content.title);
  const n = Math.min(labels.length, values.length);
  const { w, h } = layer.rect;
  const titleH = title ? 96 : 0;
  const labelFont = clamp(w / Math.max(1, n) / 7, 20, 34);
  const labelH = labelFont * 3.1;
  const plotH = Math.max(160, Math.min(h, 1000) - titleH - labelH - 40);
  const max = Math.max(1, ...values);
  const fmt = (v: number): string => grouped(v, Number.isInteger(v) ? 0 : 1) + (unit && !/^[A-Za-z]/.test(unit) ? unit : unit ? ` ${unit}` : "");
  const shell = (children: React.ReactNode, height: number) => (
    <div style={{ ...place(layer.rect), display: "flex", flexDirection: "column", justifyContent: "center" }}>
      <div style={{ ...card(theme), padding: "28px 30px 24px", boxSizing: "border-box", height: Math.min(h, height), width: w }}>
        {title && (
          <div style={{ fontFamily: FONT_HEADING, fontSize: 46, color: p.text, textAlign: "center", marginBottom: 18, opacity: ramp(frame, 0, 10) }}>
            {title}
          </div>
        )}
        {children}
      </div>
    </div>
  );

  if (n === 0) return shell(<div />, 200);

  if (kind === "pie" || kind === "donut") {
    const R = Math.min(w * 0.36, plotH * 0.5);
    const stroke = kind === "donut" ? R * 0.42 : R;
    const r = kind === "donut" ? R - stroke / 2 : R / 2;
    const C = 2 * Math.PI * r;
    const total = values.reduce((a, b) => a + Math.max(0, b), 0) || 1;
    const reveal = easeOut(ramp(frame, 4, 40));
    let start = 0;
    const arcs = values.map((v, i) => {
      const share = Math.max(0, v) / total;
      const seg = { i, len: share * C * reveal, offset: -start * C * reveal, share };
      start += share;
      return seg;
    });
    return shell(
      <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 22 }}>
        <svg width={R * 2} height={R * 2} viewBox={`0 0 ${R * 2} ${R * 2}`}>
          <g transform={`rotate(-90 ${R} ${R})`}>
            {arcs.map((a) => (
              <circle
                key={a.i}
                cx={R}
                cy={R}
                r={r}
                fill="none"
                stroke={colour(theme, PALETTE_ROLES[a.i % PALETTE_ROLES.length], p.accent)}
                strokeWidth={stroke}
                strokeDasharray={`${a.len} ${C - a.len}`}
                strokeDashoffset={a.offset}
              />
            ))}
          </g>
        </svg>
        <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "center", gap: "10px 28px" }}>
          {arcs.map((a) => (
            <div key={a.i} style={{ fontFamily: FONT_BODY, fontSize: labelFont + 4, color: p.text, display: "flex", alignItems: "center", gap: 10, opacity: ramp(frame, 20 + a.i * 4, 10) }}>
              <span style={{ width: 20, height: 20, borderRadius: 10, background: colour(theme, PALETTE_ROLES[a.i % PALETTE_ROLES.length], p.accent) }} />
              {labels[a.i]} {Math.round(a.share * 100)}%
            </div>
          ))}
        </div>
      </div>,
      plotH + titleH + 330,
    );
  }

  if (kind === "line") {
    const innerW = w - 60;
    const padX = innerW / Math.max(2, n) / 2;
    const xs = values.map((_, i) => (n === 1 ? innerW / 2 : padX + (i * (innerW - 2 * padX)) / (n - 1)));
    const ys = values.map((v) => plotH - 24 - (Math.max(0, v) / max) * (plotH - 80));
    const d = xs.map((x, i) => `${i === 0 ? "M" : "L"} ${x.toFixed(1)} ${ys[i].toFixed(1)}`).join(" ");
    const draw = easeOut(ramp(frame, 6, 40));
    return shell(
      <svg width={innerW} height={plotH + labelH} viewBox={`0 0 ${innerW} ${plotH + labelH}`}>
        <line x1={0} y1={plotH - 24} x2={innerW} y2={plotH - 24} stroke={withAlpha(p.text, 0.25)} strokeWidth={3} />
        <path d={d} fill="none" stroke={p.accent} strokeWidth={9} strokeLinecap="round" strokeLinejoin="round" pathLength={1} strokeDasharray={1} strokeDashoffset={1 - draw} />
        {xs.map((x, i) => {
          const visible = clamp01(draw * (n - 1) - (i - 1)) > 0 || i === 0;
          return (
            <g key={i} opacity={visible ? 1 : 0}>
              <circle cx={x} cy={ys[i]} r={13} fill={colour(theme, "highlight", p.accent)} />
              <text x={x} y={ys[i] - 26} textAnchor="middle" fontFamily={FONT_BODY} fontSize={labelFont + 2} fill={p.text}>
                {fmt(values[i])}
              </text>
              <text x={x} y={plotH + labelFont + 6} textAnchor="middle" fontFamily={FONT_BODY} fontSize={labelFont} fill={colour(theme, "muted", p.text)}>
                {labels[i]}
              </text>
            </g>
          );
        })}
      </svg>,
      plotH + labelH + titleH + 70,
    );
  }

  // bars
  const slot = (w - 60) / n;
  const barW = Math.min(slot * 0.66, 170);
  const top = values.indexOf(Math.max(...values));
  return shell(
    <div style={{ display: "flex", alignItems: "flex-end", justifyContent: "space-around", height: plotH + labelH }}>
      {values.map((v, i) => {
        const grow = easeOut(ramp(frame, 6 + i * 5, 20));
        const barH = Math.max(6, (Math.max(0, v) / max) * (plotH - 60)) * grow;
        return (
          <div key={i} style={{ width: slot, display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "flex-end", height: "100%" }}>
            <div style={{ fontFamily: FONT_HEADING, fontSize: labelFont + 4, color: p.text, marginBottom: 8, opacity: grow }}>{fmt(v)}</div>
            <div style={{ width: barW, height: barH, borderRadius: "12px 12px 4px 4px", background: i === top ? colour(theme, "highlight", p.accent) : p.accent }} />
            <div
              style={{
                fontFamily: FONT_BODY,
                fontSize: labelFont,
                lineHeight: 1.1,
                color: colour(theme, "muted", p.text),
                textAlign: "center",
                height: labelH,
                paddingTop: 12,
                boxSizing: "border-box",
                width: slot,
                overflow: "hidden",
              }}
            >
              {labels[i]}
            </div>
          </div>
        );
      })}
    </div>,
    plotH + labelH + titleH + 70,
  );
};

// ----------------------------------------------------------------------
// Table: header row, then rows revealed one by one
// ----------------------------------------------------------------------

export const TableView: React.FC<Props> = ({ layer, theme }) => {
  const frame = useCurrentFrame();
  const p = theme.palette;
  const columns = arr(layer.content.columns).map(str);
  const rows = arr(layer.content.rows).map((r) => arr(r).map(str));
  const { w, h } = layer.rect;
  const cols = Math.max(1, columns.length, ...rows.map((r) => r.length));
  const weight = Array.from({ length: cols }, (_, c) => Math.max(5, ...[columns[c] ?? "", ...rows.map((r) => r[c] ?? "")].map((s) => Math.min(24, s.length))));
  const sum = weight.reduce((a, b) => a + b, 0);
  const font = clamp(Math.min(((h - 40) / (rows.length + 1.3)) * 0.34, (w / sum) * 1.55, 46), 24, 46);
  const rowH = font * 2.3;
  const tableH = Math.min(h, rowH * (rows.length + 1));
  const template = weight.map((x) => `${x}fr`).join(" ");
  const cell = (s: string, head: boolean, key: string) => (
    <div
      key={key}
      style={{
        fontFamily: head ? FONT_HEADING : FONT_BODY,
        fontSize: font,
        lineHeight: 1.12,
        color: head ? p.text_dark : p.text,
        padding: "0 18px",
        display: "flex",
        alignItems: "center",
        overflow: "hidden",
        wordBreak: "break-word",
      }}
    >
      {s}
    </div>
  );
  return (
    <div style={{ ...place(layer.rect), display: "flex", flexDirection: "column", justifyContent: "center" }}>
      <div style={{ ...card(theme), overflow: "hidden", height: tableH, width: w }}>
        <div style={{ display: "grid", gridTemplateColumns: template, height: rowH, background: p.accent, opacity: ramp(frame, 0, 8) }}>
          {Array.from({ length: cols }, (_, c) => cell(columns[c] ?? "", true, `h${c}`))}
        </div>
        {rows.map((row, r) => {
          const t = ramp(frame, 8 + r * 7, 10);
          return (
            <div
              key={r}
              style={{
                display: "grid",
                gridTemplateColumns: template,
                height: rowH,
                background: r % 2 ? withAlpha(p.text, 0.06) : "transparent",
                opacity: t,
                transform: `translateX(${(1 - t) * 40}px)`,
              }}
            >
              {Array.from({ length: cols }, (_, c) => cell(row[c] ?? "", false, `r${r}c${c}`))}
            </div>
          );
        })}
      </div>
    </div>
  );
};

// ----------------------------------------------------------------------
// Timeline: a line that grows, with an event at each point
// ----------------------------------------------------------------------

export const TimelineView: React.FC<Props> = ({ layer, theme }) => {
  const frame = useCurrentFrame();
  const p = theme.palette;
  const events = arr(layer.content.events).map(obj).slice(0, 7);
  const n = Math.max(1, events.length);
  const rowH = Math.min(210, layer.rect.h / n);
  const dateFont = clamp(rowH * 0.34, 34, 58);
  const textFont = clamp(rowH * 0.24, 28, 46);
  const lineX = 46;
  const total = rowH * n;
  const grow = easeOut(ramp(frame, 0, 12 + n * 7));
  return (
    <div style={{ ...place(layer.rect), display: "flex", flexDirection: "column", justifyContent: "center" }}>
      <div style={{ position: "relative", height: total, width: layer.rect.w }}>
        <div style={{ position: "absolute", left: lineX - 4, top: rowH * 0.3, width: 8, height: (total - rowH * 0.6) * grow, borderRadius: 4, background: withAlpha(p.accent, 0.8) }} />
        {events.map((event, i) => {
          const t = ramp(frame, 6 + i * 8, 12);
          return (
            <div
              key={i}
              style={{ position: "absolute", left: 0, top: i * rowH, width: layer.rect.w, height: rowH, display: "flex", alignItems: "center", opacity: t, transform: `translateX(${(1 - t) * 40}px)` }}
            >
              <div style={{ position: "absolute", left: lineX - 17, width: 34, height: 34, borderRadius: 17, background: colour(theme, "highlight", p.accent), border: `6px solid ${p.background ?? "#14161B"}` }} />
              <div style={{ marginLeft: lineX + 50, ...card(theme), padding: "14px 26px", maxWidth: layer.rect.w - lineX - 60 }}>
                <div style={{ fontFamily: FONT_HEADING, fontSize: dateFont, color: p.accent, lineHeight: 1 }}>{str(event.when)}</div>
                <div style={{ fontFamily: FONT_BODY, fontSize: textFont, color: p.text, lineHeight: 1.15, marginTop: 6 }}>{str(event.what)}</div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};
