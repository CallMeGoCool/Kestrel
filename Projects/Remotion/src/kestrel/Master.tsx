import { AbsoluteFill, Sequence } from "remotion";
import { Beat } from "./Beat";
import type { Scene } from "./types";

/**
 * The whole video: every beat in order, joined by the transition the next beat's FIRST shot arrives with.
 * The master file (scenes/master.json, written by engines/video/master.py) gives each beat its start frame (`offset`) and
 * how many frames its first shot's transition takes (`lead`). A beat starts `lead` frames early, over the end of the
 * previous beat, so a whip_pan, flip, iris or fade between beats works exactly like one between shots. The voice of each
 * beat stays on its own timeline.
 */
export type MasterBeat = { offset: number; lead: number; scene: Scene };
export type MasterProps = { version: number; run_id: string; fps: number; width: number; height: number; frames: number; beats: MasterBeat[] };

export const emptyMaster: MasterProps = { version: 1, run_id: "", fps: 30, width: 1080, height: 1920, frames: 30, beats: [] };

export const Master: React.FC<MasterProps> = ({ beats }) => (
  <AbsoluteFill style={{ backgroundColor: beats[0]?.scene.theme.palette.background ?? "#14161B" }}>
    {beats.map((b) => (
      <Sequence key={b.scene.beat_id} from={b.offset - b.lead} durationInFrames={b.scene.frames + b.lead} layout="none">
        <Beat {...b.scene} lead={b.lead} />
      </Sequence>
    ))}
  </AbsoluteFill>
);
