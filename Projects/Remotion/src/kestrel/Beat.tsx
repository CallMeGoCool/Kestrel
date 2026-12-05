import { useEffect, useState } from "react";
import { AbsoluteFill, Audio, Sequence, continueRender, delayRender, staticFile, useCurrentFrame } from "remotion";
import { BackdropView, OverlaysView, ScrimView } from "./Backdrop";
import { AvatarLayerView, ElementLayerView, ImageLayerView, TextLayerView } from "./Layers";
import { SubtitleView } from "./Subtitles";
import type { Scene, SceneAudio, Shot, Theme } from "./types";
import { clamp01, dbToGain, easingOf, lerp, ramp } from "./util";

const FONT_DIR = "fonts/static/";

/** Loads the theme's heading and body fonts from public/fonts/static before the first frame is drawn. */
const useFonts = (theme: Theme): void => {
  const [handle] = useState(() => delayRender("Loading Kestrel fonts"));
  useEffect(() => {
    const heading = new FontFace("KestrelHeading", `url(${staticFile(FONT_DIR + (theme.typography?.heading?.file ?? "Inter_28pt-Bold.ttf"))})`);
    const body = new FontFace("KestrelBody", `url(${staticFile(FONT_DIR + (theme.typography?.body?.file ?? "Inter_28pt-Medium.ttf"))})`);
    Promise.all([heading.load(), body.load()])
      .then((faces) => {
        faces.forEach((face) => document.fonts.add(face));
        continueRender(handle);
      })
      .catch((error: unknown) => {
        console.error("Font loading failed, using the fallback font", error);
        continueRender(handle);
      });
  }, [handle, theme]);
};

/** A repeatable pseudo-random number from 0 to 1 for this frame (glitch jitter; the same every render). */
const noise = (frame: number, seed: number): number => {
  const x = Math.sin((frame + 1) * 12.9898 + seed * 78.233) * 43758.5453;
  return x - Math.floor(x);
};

/**
 * How a shot arrives over the shot before it (the shot starts `frames` early, so the old one is still underneath).
 * Returns the style of the arriving shot, and how strong a white flash laid over both should be (0 for most).
 * Unknown names arrive as a plain cut. Every name here is in creative/catalogs/visual_catalog.TRANSITIONS.
 */
const arrival = (kind: string, frame: number, frames: number): { style: React.CSSProperties; flash: number } => {
  const style: React.CSSProperties = {};
  if (frames <= 0) {
    return { style, flash: 0 };
  }
  const p = ramp(frame, 0, frames);
  let flash = 0;
  switch (kind) {
    case "fade":
      style.opacity = p;
      break;
    case "slide":
      style.transform = `translateX(${(1 - p) * 100}%)`;
      break;
    case "wipe":
      style.clipPath = `inset(0 ${(1 - p) * 100}% 0 0)`;
      break;
    case "whip_pan": {
      const q = ramp(frame, 0, frames, easingOf("snap"));
      style.transform = `translateX(${(1 - q) * 100}%)`;
      style.filter = `blur(${(1 - q) * 28}px)`;
      break;
    }
    case "zoom_through":
      style.opacity = clamp01(p * 1.6);
      style.transform = `scale(${lerp(1.7, 1, p)})`;
      break;
    case "flip":
      style.transformOrigin = "100% 50%";
      style.transform = `perspective(1600px) rotateY(${(1 - p) * 90}deg)`;
      style.opacity = clamp01(p * 2.2);
      break;
    case "iris":
      style.clipPath = `circle(${p * 75}% at 50% 50%)`;
      break;
    case "clock_wipe": {
      const mask = `conic-gradient(from 0deg at 50% 50%, #000 ${p * 360}deg, transparent ${p * 360}deg)`;
      style.maskImage = mask;
      style.WebkitMaskImage = mask;
      break;
    }
    case "flash":
      style.opacity = p < 0.5 ? 0 : 1;
      flash = 1 - Math.abs(p * 2 - 1);
      break;
    case "glitch": {
      const amount = 1 - p;
      style.transform = `translateX(${(noise(frame, 1) - 0.5) * 90 * amount}px)`;
      style.filter = `hue-rotate(${(noise(frame, 2) - 0.5) * 180 * amount}deg) saturate(${1 + amount})`;
      style.clipPath = `inset(${noise(frame, 4) * 45 * amount}% 0 ${noise(frame, 5) * 25 * amount}% 0)`;
      style.opacity = p < 0.25 ? (noise(frame, 3) > 0.45 ? 1 : 0) : 1;
      break;
    }
    default:
      break;
  }
  return { style, flash };
};

/** One shot. It starts `transition_in.frames` early so it can slide, wipe, flip or fade in over the shot before it. */
const ShotView: React.FC<{ shot: Shot; theme: Theme }> = ({ shot, theme }) => {
  const frame = useCurrentFrame();
  const tin = shot.transition_in.frames;
  const { style, flash } = arrival(shot.transition_in.type, frame, tin);
  return (
    <>
      <AbsoluteFill style={style}>
        <BackdropView backdrop={shot.backdrop} />
        <Sequence from={tin} layout="none">
          {shot.layers.map((layer, i) =>
            layer.type === "image" ? (
              <Sequence key={i} from={layer.from} durationInFrames={Math.max(1, layer.frames)} layout="none">
                <ImageLayerView layer={layer} />
              </Sequence>
            ) : null,
          )}
          {shot.scrim && <ScrimView top={shot.scrim.top} bottom={shot.scrim.bottom} />}
          {shot.layers.map((layer, i) =>
            layer.type === "image" ? null : (
              <Sequence key={i} from={layer.from} durationInFrames={Math.max(1, layer.frames)} layout="none">
                {layer.type === "text" && <TextLayerView layer={layer} theme={theme} />}
                {layer.type === "element" && <ElementLayerView layer={layer} theme={theme} />}
                {layer.type === "avatar" && <AvatarLayerView layer={layer} />}
              </Sequence>
            ),
          )}
          <SubtitleView subtitles={shot.subtitles} theme={theme} />
        </Sequence>
        <OverlaysView names={shot.overlays} />
      </AbsoluteFill>
      {flash > 0 && <AbsoluteFill style={{ background: "#FFFFFF", opacity: flash * 0.95, pointerEvents: "none" }} />}
    </>
  );
};

/** Loudness of the music at a frame of the beat: the sentence's level, minus the duck under the voice, with the beat's
 *  fades and the dynamics (dip, swell, drop_out) applied. Returns a linear gain for Remotion's volume callback. */
const musicGain = (audio: SceneAudio, fps: number, total: number, fadeIn: number, fadeOut: number, frame: number): number => {
  const curve = audio.music_curve;
  let db = -24;
  for (const point of curve) {
    if (point.frame <= frame) {
      db = point.db;
    }
  }
  db += audio.duck_db;
  for (const d of audio.dynamics) {
    if (frame >= d.at && frame < d.at + d.frames) {
      db += d.db;
    }
  }
  let gain = dbToGain(db);
  if (fadeIn > 0) {
    gain *= clamp01(frame / (fadeIn * fps));
  }
  if (fadeOut > 0) {
    gain *= clamp01((total - frame) / (fadeOut * fps));
  }
  return gain;
};

const AudioTracks: React.FC<{ audio: SceneAudio; fps: number; total: number }> = ({ audio, fps, total }) => (
  <>
    {audio.voice.src !== "" && <Audio src={staticFile(audio.voice.src)} volume={dbToGain(audio.voice.db)} />}
    {audio.music.map((bed, i) => (
      <Audio
        key={`music-${i}`}
        src={staticFile(bed.src)}
        startFrom={Math.max(0, Math.round(bed.offset_s * fps))}
        volume={(f: number) => musicGain(audio, fps, total, bed.fade_in, bed.fade_out, f)}
      />
    ))}
    {audio.ambience.map((bed, i) => (
      <Audio key={`amb-${i}`} src={staticFile(bed.src)} startFrom={Math.max(0, Math.round(bed.offset_s * fps))} volume={dbToGain(-30)} />
    ))}
    {audio.sfx.map((s, i) => (
      <Sequence key={`sfx-${i}`} from={Math.max(0, s.at)} layout="none">
        <Audio src={staticFile(s.src)} volume={dbToGain(s.db + 18)} />
      </Sequence>
    ))}
  </>
);

/**
 * One beat. `lead` is used by the master video: the first shot starts `lead` frames before the beat's own start so it can
 * transition in over the end of the previous beat. Everything inside is shifted by `lead`, so the beat's own timeline
 * (its voice, its cues) is unchanged. Alone (lead 0) the beat behaves exactly as before.
 */
export const Beat: React.FC<Scene & { lead?: number }> = (scene) => {
  useFonts(scene.theme);
  const lead = scene.lead ?? 0;
  return (
    <AbsoluteFill style={{ backgroundColor: lead > 0 ? undefined : scene.theme.palette.background }}>
      {scene.shots.map((shot) => (
        <Sequence key={shot.shot_id} from={shot.from - shot.transition_in.frames + lead} durationInFrames={shot.frames + shot.transition_in.frames} layout="none">
          <ShotView shot={shot} theme={scene.theme} />
        </Sequence>
      ))}
      <Sequence from={lead} layout="none">
        <AudioTracks audio={scene.audio} fps={scene.fps} total={scene.frames} />
      </Sequence>
    </AbsoluteFill>
  );
};
