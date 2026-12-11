import { Config } from "@remotion/cli/config";

// Shorts output: H.264 MP4, PNG intermediate frames for crisp captions.
Config.setVideoImageFormat("png");
Config.setCodec("h264");
Config.setCrf(18);
Config.setOverwriteOutput(true);
