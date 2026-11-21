// The scene file written by engines/video/scene_compiler.py. Remotion draws exactly this; it decides nothing.
// All times are frames at `fps`. Shots count from the start of the beat; layers count from the start of their shot.

export type Rect = { x: number; y: number; w: number; h: number };

export type Motion = {
  name: string;
  scale: [number, number];
  pan: [[number, number], [number, number]];
  easing: string;
  frames: number;
  bob?: number;
  wobble?: number;
  shake?: number;
};

export type ImageLayer = {
  type: "image";
  id: string;
  src: string;
  rect: Rect;
  rotation: number;
  fit: "cover" | "contain";
  card: boolean;
  cutout: boolean;
  focus: [number, number];
  motion: Motion;
  from: number;
  frames: number;
  enter: string;
  tone: string;
  blur?: number;
  dim?: number;
  zoom?: number;
};

export type TextLayer = {
  type: "text";
  kind: "attention" | "explanatory";
  content: string;
  lines: string[];
  font_px: number;
  rect: Rect;
  from: number;
  frames: number;
  motion: string;
  panel: boolean;
};

export type ElementLayer = {
  type: "element";
  kind: string;
  id: string;
  content: Record<string, unknown>;
  rect: Rect;
  from: number;
  frames: number;
  easing: string;
  font_px?: number;
  fits?: boolean;
};

export type AvatarLayer = {
  type: "avatar";
  character_id: string;
  pose_id: string;
  src: string;
  rect: Rect;
  visible: Rect;
  anchor: string;
  motion: string;
  from: number;
  frames: number;
};

export type Layer = ImageLayer | TextLayer | ElementLayer | AvatarLayer;

export type Word = { text: string; from: number; to: number; emphasis: boolean };
export type Card = { from: number; to: number; words: Word[] };
export type Subtitles = { style: string; rect: Rect; cards: Card[] };
export type Backdrop = { type: string; color: string; color_alt: string };

export type Shot = {
  shot_id: string;
  from: number;
  frames: number;
  layout: string;
  intent: string;
  transition_in: { type: string; frames: number };
  backdrop: Backdrop;
  layers: Layer[];
  subtitles: Subtitles;
  overlays: string[];
  easing: string;
  scrim?: { top: number; bottom: number } | null;
};

export type Theme = {
  palette: Record<string, string>;
  typography?: {
    heading?: { file: string };
    body?: { file: string };
    numbers?: { file: string };
  };
};

export type AudioBed = { asset: string; src: string; offset_s: number; fade_in: number; fade_out: number };

export type SceneAudio = {
  voice: { src: string; db: number };
  music: AudioBed[];
  ambience: AudioBed[];
  music_curve: { frame: number; db: number }[];
  duck_db: number;
  sfx: { asset: string; src: string; at: number; db: number }[];
  dynamics: { type: string; at: number; frames: number; db: number }[];
};

export type Scene = {
  version: number;
  run_id: string;
  beat_id: string;
  fps: number;
  width: number;
  height: number;
  start_s: number;
  frames: number;
  theme: Theme;
  shots: Shot[];
  audio: SceneAudio;
  notes: string[];
};

export const emptyScene: Scene = {
  version: 1,
  run_id: "",
  beat_id: "empty",
  fps: 30,
  width: 1080,
  height: 1920,
  start_s: 0,
  frames: 30,
  theme: {
    palette: {
      background: "#14161B",
      surface: "#1E222B",
      accent: "#E3A93B",
      accent_alt: "#C4553A",
      highlight: "#FFD95A",
      text: "#F3EEE3",
      text_dark: "#14161B",
      muted: "#9AA0AA",
    },
  },
  shots: [],
  audio: { voice: { src: "", db: -3 }, music: [], ambience: [], music_curve: [], duck_db: -9, sfx: [], dynamics: [] },
  notes: [],
};
