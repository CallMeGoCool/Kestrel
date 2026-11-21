import { useEffect, useState } from "react";
import { AbsoluteFill, Audio, Sequence, continueRender, delayRender, staticFile, useCurrentFrame } from "remotion";
import { BackdropView, OverlaysView, ScrimView } from "./Backdrop";
import { AvatarLayerView, ElementLayerView, ImageLayerView, TextLayerView } from "./Layers";
import { SubtitleView } from "./Subtitles";
import type { Scene, SceneAudio, Shot, Theme } from "./types";
import { clamp01, dbToGain, ramp } from "./util";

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

/** One shot. It starts `transition_in.frames` early so it can slide, wipe or fade in over the shot before it. */
const ShotView: React.FC<{ shot: Shot; theme: Theme }> = ({ shot, theme }) => {
  const frame = useCurrentFrame();
  const tin = shot.transition_in.frames;
  const kind = shot.transition_in.type;
  const p = tin > 0 ? ramp(frame, 0, tin) : 1;
  const style: React.CSSProperties = {};
  if (tin > 0 && kind === "fade") {
    style.opacity = p;
  } else if (tin > 0 && kind === "slide") {
    style.transform = `translateX(${(1 - p) * 100}%)`;
  } else if (tin > 0 && kind === "wipe") {
    style.clipPath = `inset(0 ${(1 - p) * 100}% 0 0)`;
  }
  return (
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

export const Beat: React.FC<Scene> = (scene) => {
  useFonts(scene.theme);
  return (
    <AbsoluteFill style={{ backgroundColor: scene.theme.palette.background }}>
      {scene.shots.map((shot) => (
        <Sequence key={shot.shot_id} from={shot.from - shot.transition_in.frames} durationInFrames={shot.frames + shot.transition_in.frames} layout="none">
          <ShotView shot={shot} theme={scene.theme} />
        </Sequence>
      ))}
      <AudioTracks audio={scene.audio} fps={scene.fps} total={scene.frames} />
    </AbsoluteFill>
  );
};
