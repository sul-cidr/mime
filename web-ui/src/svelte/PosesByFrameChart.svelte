<svelte:options immutable={true} />

<script lang="ts">
  import { LayerCake, Svg, Html, groupLonger, flatten } from "layercake";
  import { scaleOrdinal } from "d3-scale";
  import { smoothSeriesCenteredWindow } from "../lib/utils";

  import AxisX from "@layercake/AxisX.svelte";
  import AxisY from "@layercake/AxisY.svelte";
  import Brush from "@layercake/Brush.html.svelte";
  import Key from "@layercake/Key.html.svelte";
  import MultiLine from "@layercake/MultiLine.svelte";
  import ProgressLine from "@layercake/ProgressLine.svelte";
  import SharedTooltip from "@layercake/SharedTooltip.html.svelte";

  import {
    currentFrame,
    currentVideo,
    currentPose,
    currentActionPose,
    currentHandPose,
    normalizeSmoothedSeries,
    seriesNames,
    similarActionFrames,
    similarPoseFrames,
    similarHandFrames,
    smoothSeries,
    smoothingWindowInSeconds,
  } from "@svelte/stores";

  export let timelineData: Array<FrameRecord>;

  const seriesColors = [
    "#0fba81", // green-blue
    "#4f46e5", // blue
    "lime",
    "#ff00ff88", // magenta
    "black",
    "gray",
    "orange",
    "tan",
    "#fA8072BB", // salmon
    "brown",
    "purple",
    "deeppink",
    "forestgreen",
  ];
  const TOTAL_XTICKS = 8;
  const formatTickXAsTime = (d: number) => {
    return new Date((d / $currentVideo.fps) * 1000)
      .toISOString()
      .slice(12, 19)
      .replace(/^0:/, "");
  };
  const formatTickX = (d: unknown) => d;
  const formatTickY = (d: unknown) => d;

  $seriesNames = Object.keys(timelineData[0]!).filter(
    (d) => !["frame", "time"].includes(d),
  );

  let hiddenSeries: Array<string> = [];

  let groupedData: Array<any>;
  let xTicks: Array<number>;

  let brushMin: number;
  let brushMax: number;
  let groupedBrushedData: Array<any>;

  let brushFaded = true;

  let maxValue: number = 0;

  let framesArray: Array<any>;

  /* Series whose values are always normalized between 0 and 1 in the DB (e.g.,
   * movement and avg pose confidence score) can be scaled to between 0 and the
   * maximum of the integer-valued entries on the timeline (usually just pose
   * count, face count, hand count or track count).
   * XXX BUT if the module hot-reloads, the scaling is run twice due to Svelte
   * weirdness, and the values are artificially inflated (though still clamped
   * to the max integer value from the DB). Hopefully this won't happen on the
   * deployed production version.
   */
  const seriesToFit = [
    "movement3d",
    "joint_movement3d",
    "badScore",
    "pose_interest",
    "action_interest",
    "sidereal_motion",
    "pose_similarity",
  ]; // always normalize these between 0 and maxValue

  const seriesToSmooth = [
    "movement3d",
    "joint_movement3d",
    "pose_interest",
    "action_interest",
    "sync_motion3d",
    "sidereal_motion",
    "pose_similarity",
  ];

  const seriesToScalePositive = ["sync_motion3d"];

  // const seriesToCenter = ["sync_motion3d"];

  // Scales a min-max series (-1,1) to between 0 and the maximum nonzero value in any series
  const scaleToFit = (thisValue: number) =>
    Math.min(maxValue, thisValue * maxValue);

  // Negative values are always between -1 and 0, but positive scales to max of any series
  const scalePositiveToFit = (thisValue: number) =>
    thisValue < 0
      ? Math.max(-1, thisValue)
      : Math.min(maxValue, thisValue * maxValue);

  // Currently unused, but scales and centers a min-max series around half the max of any series
  // const scaleToCenter = (thisValue: number) =>
  //   Math.max(-1, Math.min(maxValue, thisValue * (maxValue / 2) + maxValue / 2));

  // This is a pretty silly way to get a bar that always extends to the top
  // of the chart, but short of implementing multiple Y axes for the MultiLine
  // component, it may be the best option -- assuming we want to add such
  // maxed-out lines to the chart, which is debatable, although it's a fairly
  // effective way of indicating where similar poses occur on the timeline.
  const getMaxValue = (timelineData: Array<FrameRecord>) => {
    let maxSoFar = 0;
    for (const item of timelineData) {
      for (const [key, value] of Object.entries(item)) {
        if (
          !hiddenSeries.concat(["frame"]).includes(key) &&
          !seriesToFit.includes(key)
        ) {
          if (value !== undefined && +value > maxSoFar) {
            maxSoFar = +value;
          }
        }
      }
    }
    return maxSoFar;
  };

  const fillEmptyFrames = (rawData: Array<Record<string, any>>) => {
    const startFrame = 1;
    const endFrame = $currentVideo.frame_count;

    let data = structuredClone(rawData);

    // fill with zero values for unrepresented frames
    // handle cases where frames are out of order and/or there are gaps
    //  from the start or end of the video (not sure any of those ever happens)
    const framesInRange = data.sort(
      (aFrame: Record<string, any>, bFrame: Record<string, any>) =>
        aFrame.frame <= bFrame.frame ? -1 : 1,
    );
    const frameSeries = [];
    let i = startFrame;
    framesInRange.forEach((frame: Record<string, any>) => {
      while (i < frame.frame) {
        frameSeries.push({
          frame: i,
          badScore: 0,
          faceCt: 0,
          handCt: 0,
          trackCt: 0,
          isShot: 0,
          movement3d: 0,
          joint_movement3d: 0,
          pose_interest: 0,
          action_interest: 0,
          sync_motion3d: 0,
          sidereal_motion: 0,
          pose_similarity: 0,
          sim_pose: 0,
          sim_action: 0,
          sim_hand: 0,
        });
        i++;
      }
      let thisFrame: Record<string, any> = frame;
      frameSeries.push(thisFrame);
      i++;
    });
    while (i < endFrame) {
      frameSeries.push({
        frame: i,
        badScore: 0,
        faceCt: 0,
        handCt: 0,
        trackCt: 0,
        isShot: 0,
        movement3d: 0,
        joint_movement3d: 0,
        pose_interest: 0,
        action_interest: 0,
        sync_motion3d: 0,
        sidereal_motion: 0,
        pose_similarity: 0,
        sim_pose: 0,
        sim_action: 0,
        sim_hand: 0,
      });
      i++;
    }
    return frameSeries;
  };

  const smoothTimeseries = (
    frames: Array<Record<string, any>>,
    smoothSeries: boolean = false,
    normalizeSmoothedSeries: boolean = false,
    windowSize: number = $currentVideo.fps,
  ) => {
    if (!smoothSeries) return frames;

    // Assumption: frames are already sorted by fillEmptyFrames()
    const frameSeries: Array<Record<string, any>> = [];
    const smoothedTimeseries: Record<string, number[]> = {};
    seriesToSmooth.forEach((series) => {
      smoothedTimeseries[series] = [];
    });

    // const smoothedTimeseries = Object.fromEntries(
    //   seriesToSmooth.map((key) => [key, []]),
    // );
    frames.forEach((frame: Record<string, any>) => {
      seriesToSmooth.forEach((series) => {
        if (smoothedTimeseries[series])
          smoothedTimeseries[series].push(frame[series]);
      });
    });

    seriesToSmooth.forEach((series) => {
      if (!smoothedTimeseries[series]) return;
      let smoothedSeries = smoothSeriesCenteredWindow(
        smoothedTimeseries[series],
        windowSize,
      );
      const seriesMax = Math.max(...smoothedSeries);
      if (normalizeSmoothedSeries && seriesMax > 0) {
        smoothedSeries = smoothedSeries.map((val) => val / seriesMax);
      }
      smoothedTimeseries[series] = smoothedSeries;
    });

    let i = 0;
    frames.forEach((frame: Record<string, any>) => {
      let newFrame = frame;
      seriesToSmooth.forEach((series) => {
        if (smoothedTimeseries[series])
          newFrame[series] = smoothedTimeseries[series][i];
      });
      //const thisFrame: Record<string, any> = newFrame;
      const thisFrame: Record<string, any> = newFrame;
      frameSeries.push(thisFrame);
      i++;
    });
    return frameSeries;
  };

  const scaleTimeseriesAndMarkMatches = (
    frames: Array<Record<string, any>>,
    similarPoseFrames: { [frameno: number]: number },
    similarActionFrames: { [frameno: number]: number },
    similarHandFrames: { [frameno: number]: number },
  ) => {
    const frameSeries: {}[] = [];
    let i = 1;
    // Assumption: frames are already sorted by fillEmptyFrames()
    frames.forEach((frame: Record<string, any>) => {
      // in the tooltips for frames with matching poses. Either the tooltip
      // code should be customized to hide these, or we shouldn't use this
      // method at all for highlighting matching frames.
      frame["sim_pose"] = i in similarPoseFrames ? maxValue : 0;
      frame["sim_action"] = i in similarActionFrames ? maxValue : 0;
      frame["sim_hand"] = i in similarHandFrames ? maxValue : 0;
      seriesToFit.forEach((series) => {
        frame[series] = scaleToFit(frame[series]);
      });
      seriesToScalePositive.forEach((series) => {
        frame[series] = scalePositiveToFit(frame[series]);
      });
      // seriesToCenter.forEach((series) => {
      //   thisFrame[series] = scaleToCenter(frame[series]);
      // });
      //}
      frameSeries.push(frame);
      i++;
    });
    return frameSeries;
  };

  const formatTitle = (d: string) => `Frame ${d}`;

  $: if ($currentPose) {
    if (
      Object.keys($similarPoseFrames).length &&
      !$seriesNames.includes("sim_pose")
    ) {
      $seriesNames.push("sim_pose");
    } else if (
      !Object.keys($similarPoseFrames).length &&
      $seriesNames.includes("sim_pose")
    ) {
      $seriesNames.splice($seriesNames.indexOf("sim_pose"), 1);
    }
  }

  $: if ($currentActionPose) {
    if (
      Object.keys($similarActionFrames).length &&
      !$seriesNames.includes("sim_action")
    ) {
      $seriesNames.push("sim_action");
    } else if (
      !Object.keys($similarActionFrames).length &&
      $seriesNames.includes("sim_action")
    ) {
      $seriesNames.splice($seriesNames.indexOf("sim_action", 1));
    }
  }

  $: if ($currentHandPose) {
    if (
      Object.keys($similarHandFrames).length &&
      !$seriesNames.includes("sim_hand")
    ) {
      $seriesNames.push("sim_hand");
    } else if (
      !Object.keys($similarHandFrames).length &&
      $seriesNames.includes("sim_hand")
    ) {
      $seriesNames.splice($seriesNames.indexOf("sim_hand", 1));
    }
  }

  // This assumes maxValue comes from the non-scaled time series
  $: maxValue = getMaxValue(timelineData);

  $: framesArray = scaleTimeseriesAndMarkMatches(
    smoothTimeseries(
      fillEmptyFrames(timelineData),
      $smoothSeries,
      $normalizeSmoothedSeries,
      $smoothingWindowInSeconds * $currentVideo.fps,
    ),
    $similarPoseFrames,
    $similarActionFrames,
    $similarHandFrames,
  );

  $: {
    groupedData = groupLonger(framesArray, $seriesNames, {
      groupTo: "series",
      valueTo: "value",
    });
    xTicks = Array.from(
      { length: TOTAL_XTICKS },
      (_, i) => i * (Math.ceil($currentVideo.frame_count / TOTAL_XTICKS)),
    );
  }

  $: {
    const startFrame = Math.ceil($currentVideo.frame_count * (brushMin || 0));
    const endFrame = Math.ceil($currentVideo.frame_count * (brushMax || 1));
    if (startFrame !== endFrame) {
      groupedBrushedData = groupedData.map((o) => ({
        ...o,
        values: o.values.slice(startFrame, endFrame),
      }));
    }
  }
</script>

<div class="chart-container">
  <LayerCake
    padding={{ top: 7, right: 10, bottom: 20, left: 25 }}
    x={"frame"}
    y={"value"}
    z={"series"}
    yDomain={[0, null]}
    zScale={scaleOrdinal()}
    zRange={seriesColors}
    flatData={flatten(groupedBrushedData, "values")}
    data={groupedBrushedData}
  >
    <Svg>
      <AxisX
        gridlines={false}
        ticks={xTicks}
        formatTick={formatTickXAsTime}
        snapTicks={true}
        tickMarks={true}
      />
      <AxisY ticks={5} formatTick={formatTickY} />
      <MultiLine {hiddenSeries} />
      <ProgressLine frameno={$currentFrame || 0} yDomain={[0, maxValue]} />
    </Svg>

    <Html>
      <SharedTooltip
        {formatTitle}
        dataset={timelineData}
        hiddenKeys={[
          "sim_pose",
          "sim_action",
          "sim_hand",
          "isShot",
          "badScore",
          "movement3d",
          "joint_movement3d",
          "pose_interest",
          "action_interest",
          "sync_motion3d",
          "sidereal_motion",
          "pose_similarity",
        ]}
      />
      <Key align="end" bind:hiddenSeries />
    </Html>
  </LayerCake>
</div>

<!-- svelte-ignore a11y-mouse-events-have-key-events -->
<!-- svelte-ignore a11y-no-static-element-interactions -->
<div
  class="brush-container variant-ringed-primary select-none pt-2"
  on:mouseover={() => (brushFaded = false)}
  on:mouseout={() => (brushFaded = true)}
>
  <LayerCake
    padding={{ top: 7, right: 10, bottom: 20, left: 25 }}
    x={"frame"}
    y={"value"}
    z={"series"}
    yDomain={[0, null]}
    zScale={scaleOrdinal()}
    zRange={seriesColors}
    flatData={flatten(groupedData, "values")}
    data={groupedData}
  >
    <Svg pointerEvents={false}>
      <AxisX
        gridlines={false}
        ticks={xTicks}
        formatTick={formatTickX}
        snapTicks={true}
        tickMarks={true}
      />
      <MultiLine faded={brushFaded} />
      <ProgressLine frameno={$currentFrame || 0} />
    </Svg>
    <Html>
      <Brush bind:min={brushMin} bind:max={brushMax} />
    </Html>
  </LayerCake>
</div>

<style>
  .chart-container {
    width: 100%;
    height: 450px;
  }

  .brush-container {
    width: 100%;
    height: 100px;
  }
</style>
