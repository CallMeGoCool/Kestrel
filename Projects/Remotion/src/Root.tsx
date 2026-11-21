import { CalculateMetadataFunction, Composition } from "remotion";
import { Beat } from "./kestrel/Beat";
import { Scene, emptyScene } from "./kestrel/types";

// The size and length come from the scene file passed with --props, so one composition renders any beat.
const calculateMetadata: CalculateMetadataFunction<Scene> = ({ props }) => ({
  durationInFrames: Math.max(1, props.frames),
  fps: props.fps,
  width: props.width,
  height: props.height,
});

export const RemotionRoot: React.FC = () => {
  return (
    <Composition
      id="KestrelBeat"
      component={Beat}
      durationInFrames={emptyScene.frames}
      fps={emptyScene.fps}
      width={emptyScene.width}
      height={emptyScene.height}
      defaultProps={emptyScene}
      calculateMetadata={calculateMetadata}
    />
  );
};
