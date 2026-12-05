import { CalculateMetadataFunction, Composition } from "remotion";
import { Beat } from "./kestrel/Beat";
import { Master, MasterProps, emptyMaster } from "./kestrel/Master";
import { Scene, emptyScene } from "./kestrel/types";

// The size and length come from the file passed with --props, so one composition renders any beat
// and one renders a whole video.
const beatMetadata: CalculateMetadataFunction<Scene> = ({ props }) => ({
  durationInFrames: Math.max(1, props.frames),
  fps: props.fps,
  width: props.width,
  height: props.height,
});

const masterMetadata: CalculateMetadataFunction<MasterProps> = ({ props }) => ({
  durationInFrames: Math.max(1, props.frames),
  fps: props.fps,
  width: props.width,
  height: props.height,
});

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition
        id="KestrelBeat"
        component={Beat}
        durationInFrames={emptyScene.frames}
        fps={emptyScene.fps}
        width={emptyScene.width}
        height={emptyScene.height}
        defaultProps={emptyScene}
        calculateMetadata={beatMetadata}
      />
      <Composition
        id="KestrelMaster"
        component={Master}
        durationInFrames={emptyMaster.frames}
        fps={emptyMaster.fps}
        width={emptyMaster.width}
        height={emptyMaster.height}
        defaultProps={emptyMaster}
        calculateMetadata={masterMetadata}
      />
    </>
  );
};
