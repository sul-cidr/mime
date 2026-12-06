<script lang="ts">
  import { SlideToggle } from "@skeletonlabs/skeleton";
  import {
    normalizeSmoothedSeries,
    smoothSeries,
    smoothingWindowInSeconds,
  } from "@svelte/stores";

  export let videoName;
</script>

<div class="flex flex-row justify-between items-center">
  <h2>{videoName}</h2>
  <div class="flex gap-2">
    Series:
    <SlideToggle
      name="slider-label"
      bind:checked={$smoothSeries}
      on:change={() =>
        ($normalizeSmoothedSeries = $normalizeSmoothedSeries && $smoothSeries)}
      size="sm"
    >
      Smooth
    </SlideToggle>
    <div class="flex">
      <label hidden={!$smoothSeries}>
        <input
          type="number"
          name="smooth_window"
          value={$smoothingWindowInSeconds}
          on:change={(e) =>
            ($smoothingWindowInSeconds = parseInt(e.currentTarget.value))}
          size="2"
          min="1"
          max="99"
          step="1"
        />s
      </label>
    </div>
    <SlideToggle
      name="slider-label"
      bind:checked={$normalizeSmoothedSeries}
      disabled={!$smoothSeries}
      size="sm"
    >
      Normalize
    </SlideToggle>
  </div>
</div>

<style>
</style>
