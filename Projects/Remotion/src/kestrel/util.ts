import { Easing, interpolate } from "remotion";

export const clamp01 = (v: number): number => Math.max(0, Math.min(1, v));
export const lerp = (a: number, b: number, t: number): number => a + (b - a) * t;
export const dbToGain = (db: number): number => Math.pow(10, db / 20);

export const easingOf = (name: string): ((t: number) => number) => {
  switch (name) {
    case "linear":
      return Easing.linear;
    case "ease_in":
      return Easing.in(Easing.cubic);
    case "ease_out":
      return Easing.out(Easing.cubic);
    case "spring":
    case "back_out":
      return Easing.out(Easing.back(1.4));
    case "bounce":
      return Easing.bounce;
    case "snap":
      return Easing.out(Easing.exp);
    default:
      return Easing.inOut(Easing.cubic);
  }
};

/** 0 -> 1 over `frames` frames after `start`. */
export const ramp = (frame: number, start: number, frames: number, easing: (t: number) => number = Easing.out(Easing.cubic)): number =>
  interpolate(frame, [start, start + Math.max(1, frames)], [0, 1], {
    easing,
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

const channel = (hex: string, i: number): number => parseInt(hex.slice(1 + i * 2, 3 + i * 2), 16);

export const mixHex = (a: string, b: string, t: number): string => {
  const parts = [0, 1, 2].map((i) => Math.round(lerp(channel(a, i), channel(b, i), t)));
  return `#${parts.map((p) => p.toString(16).padStart(2, "0")).join("")}`;
};

export const withAlpha = (hex: string, alpha: number): string =>
  `rgba(${channel(hex, 0)}, ${channel(hex, 1)}, ${channel(hex, 2)}, ${alpha})`;

export const asStrings = (value: unknown): string[] =>
  Array.isArray(value) ? value.map((x) => (typeof x === "string" ? x : JSON.stringify(x))) : [];

export const FONT_HEADING = "KestrelHeading, Inter, Arial, sans-serif";
export const FONT_BODY = "KestrelBody, Inter, Arial, sans-serif";
