#!/usr/bin/env python3

"""CLI to compute per-frame pose similarity, sidereal motion for a video in the db."""

import argparse
import asyncio
import logging
from pathlib import Path

import numpy as np
import pandas as pd
from rich.logging import RichHandler
from scipy.spatial.distance import euclidean

from mime_db import MimeDb

MAX_3D_MOVEMENT = 10  # in meters/second (more or less), > is probably noise


def project_pose(keypoints3d, camera):
    keypoints3d = keypoints3d.to_numpy()
    kp_array = np.array(np.split(keypoints3d, 13))
    kp_camera = np.array(camera)

    return kp_array + kp_camera.T


def get_projected_pose_centroid(keypoints3d, camera):
    proj_centroid = np.mean(project_pose(keypoints3d, camera), axis=0)

    proj_centroid[2] = proj_centroid[2] / 200

    return proj_centroid


def get_sidereal_motion(movelet, poses_df, video_fps):
    # There shouldn't ever be more than one pose centroid that matches these queries (?)
    movelet_start = poses_df[
        (poses_df["track_id"] == movelet["track_id"])
        & (poses_df["frame"] == movelet["start_frame"])
    ]

    movelet_end = poses_df[
        (poses_df["track_id"] == movelet["track_id"])
        & (poses_df["frame"] == movelet["end_frame"])
    ]

    start_centroid = movelet_start["centroid_3d"].iloc[0]
    end_centroid = movelet_end["centroid_3d"].iloc[0]

    start_time = movelet_start["frame"].iloc[0] / video_fps
    end_time = movelet_end["frame"].iloc[0] / video_fps

    time_elapsed = end_time - start_time

    if time_elapsed == 0:
        return 0

    speed = euclidean(start_centroid, end_centroid) / time_elapsed

    if speed > MAX_3D_MOVEMENT:  # Faster than Usain Bolt (m/s), probably noise
        return 0

    return speed


async def main() -> None:
    """Command-line entry-point."""

    parser = argparse.ArgumentParser(description="Description: {}".format(__doc__))
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        default=False,
        help="Enable debug logging",
    )

    parser.add_argument("--video-path", action="store", required=True)
    parser.add_argument(
        "--tick-interval",
        action="store",
        type=float,
        required=False,
        default=0.0,
    )

    args = parser.parse_args()

    log_level = logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(
        level=log_level,
        format="%(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=[RichHandler(rich_tracebacks=True)],
    )

    video_path = Path(args.video_path)

    # Connect to the database
    db = await MimeDb.create()

    # Get video metadata and add to database
    video_name = video_path.name
    video_id = await db.get_video_id(video_name)
    video_metadata = await db.get_video_by_id(video_id)
    video_fps = video_metadata["fps"]
    video_frame_count = video_metadata["frame_count"]

    logging.info("Getting shots, poses, movelets and frame data from DB")

    video_movelets = await db.get_movelet_data_from_video(video_id)

    video_poses = await db.get_pose_data_from_video(video_id)

    video_shots = await db.get_video_shots(video_id)
    shots_df = pd.DataFrame.from_records(video_shots, columns=video_shots[0].keys())

    poses_df = pd.DataFrame.from_records(video_poses, columns=video_poses[0].keys())
    poses_df = poses_df.merge(shots_df, left_on="frame", right_on="frame")

    movelets_df = pd.DataFrame.from_records(
        video_movelets, columns=video_movelets[0].keys()
    )
    nonnull_movelets_df = movelets_df.copy()
    nonnull_movelets_df["movement"] = nonnull_movelets_df["movement"].fillna(-1)

    sidereal_movelets_df = nonnull_movelets_df.copy()
    sidereal_movelets_df = sidereal_movelets_df[
        sidereal_movelets_df["movement3d"] <= MAX_3D_MOVEMENT
    ]

    logging.info("Calculating all pose centroids and sidereal motion per movelet")

    poses_df["centroid_3d"] = poses_df.apply(
        lambda x: get_projected_pose_centroid(x.keypoints3d, x.camera), axis=1
    )

    sidereal_movelets_df["sidereal"] = sidereal_movelets_df.apply(
        lambda x: get_sidereal_motion(x, poses_df, video_fps), axis=1
    )

    start_frames = movelets_df.start_frame.unique()
    frame_sidereal_speeds = {}

    logging.info("Computing per-frame sidereal motion per movelet")

    for start_frame in start_frames:
        end_frames = movelets_df[movelets_df["start_frame"] == start_frame][
            "end_frame"
        ].unique()
        if len(end_frames) == 0:
            continue
        for end_frame in end_frames:
            if end_frame <= start_frame:
                continue
            frame_diff = end_frame - start_frame

            sidereal_dfs = sidereal_movelets_df[
                (sidereal_movelets_df["start_frame"] == start_frame)
                & (sidereal_movelets_df["end_frame"] == end_frame)
            ]

            if len(sidereal_dfs) > 0:
                sidereal_motions = sidereal_dfs["sidereal"].values
                if len(sidereal_motions.nonzero()[0]) > 0:
                    for f in range(start_frame, end_frame + 1):
                        if f not in frame_sidereal_speeds:
                            frame_sidereal_speeds[f] = sidereal_motions / frame_diff
                        else:
                            frame_sidereal_speeds[f] = np.concatenate(
                                (
                                    frame_sidereal_speeds[f],
                                    (sidereal_motions / frame_diff),
                                )
                            )

    avg_sidereal_motion_per_frame = []

    for f in range(1, video_frame_count + 1):
        if f in frame_sidereal_speeds:
            avg_sidereal_motion_per_frame.append(np.mean(frame_sidereal_speeds[f]))
        else:
            avg_sidereal_motion_per_frame.append(0.0)

    logging.info("Adding per-frame sidereal motion to the DB for this video")

    await db.add_frame_sidereal_motion(video_id, avg_sidereal_motion_per_frame)


if __name__ == "__main__":
    asyncio.run(main())
