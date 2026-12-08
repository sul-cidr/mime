#!/usr/bin/env python3

"""CLI to compute per-frame pose similarity for a video in the db."""

import argparse
import asyncio
import logging
from pathlib import Path

import numpy as np
import pandas as pd
from rich.logging import RichHandler
from sklearn.metrics.pairwise import cosine_similarity

from mime_db import MimeDb


def project_pose(keypoints3d, camera):
    keypoints3d = keypoints3d.to_numpy()
    kp_array = np.array(np.split(keypoints3d, 13))
    kp_camera = np.array(camera)

    return kp_array + kp_camera.T


def pitch_yaw_to_direction_vector(pitch: float, yaw: float) -> np.ndarray:
    """
    Convert pitch and yaw angles (in radians) into a 3D unit direction vector [dx, dy, dz]
    in world space
    """
    dx = np.cos(pitch) * np.sin(yaw)
    dy = np.sin(pitch)
    dz = np.cos(pitch) * np.cos(yaw)

    vector = np.array([dx, dy, dz])
    # Normalize to ensure it's a unit vector
    return vector / np.linalg.norm(vector)


def estimate_gaze_from_landmarks(nose_3d, left_shoulder_3d, right_shoulder_3d):
    """
    Estimate combined 3D gaze origin and direction vector given 3D coordinates.
    """
    # Compute shoulder center midpoint as gaze origin
    shoulder_center = (left_shoulder_3d + right_shoulder_3d) / 2.0

    # Vector from nose to eye center provides head/face orientation reference
    face_vector = shoulder_center - nose_3d
    face_vector /= np.linalg.norm(face_vector)

    # Extract rough pitch and yaw from the reference orientation vector
    yaw = np.arctan2(face_vector[0], face_vector[2])
    pitch = np.arcsin(-face_vector[1])

    gaze_direction = pitch_yaw_to_direction_vector(pitch, yaw)

    return shoulder_center, gaze_direction


def estimate_orientation_from_landmarks(left_shoulder_3d, right_shoulder_3d):
    """
    Estimate 3D body orientation/direction vector given 3D coordinates.
    """

    dx = right_shoulder_3d[0] - left_shoulder_3d[0]
    dy = right_shoulder_3d[1] - left_shoulder_3d[1]

    if dx == 0 and dy == 0:
        # Any horizontal vector is orthogonal to a vertical line
        return np.array([1.0, 0.0, 0.0])

    # Perpendicular vector in 2D shifted to 3D horizontal plane
    ortho_vector = np.array([-dy, dx, 0.0])

    # Optional: Normalize the vector to make it a unit vector
    return ortho_vector / np.linalg.norm(ortho_vector)


def get_projected_pose_centroid(keypoints3d, camera):
    # keypoints3d = keypoints3d.to_numpy()
    # proj_centroid = np.mean(kp_array, axis=0) + kp_camera.T
    proj_centroid = np.mean(project_pose(keypoints3d, camera), axis=0)

    proj_centroid[2] = proj_centroid[2] / 200

    return proj_centroid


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
    video_frame_count = video_metadata["frame_count"]

    logging.info("Getting shots, poses, and frame data from DB")

    video_poses = await db.get_pose_data_from_video(video_id)

    video_shots = await db.get_video_shots(video_id)
    shots_df = pd.DataFrame.from_records(video_shots, columns=video_shots[0].keys())

    poses_df = pd.DataFrame.from_records(video_poses, columns=video_poses[0].keys())
    poses_df = poses_df.merge(shots_df, left_on="frame", right_on="frame")

    poses_by_frame = poses_df.groupby("frame")

    pose_similarities_per_frame = {}
    pose_distances_per_frame = {}
    # pose_gaze_similarities_per_frame = {}
    # pose_orient_similarities_per_frame = {}

    logging.info(
        f"Calculating per-frame similarities for {len(poses_by_frame)} populated frames out of {video_frame_count}"
    )

    for _, frame_poses_df in poses_by_frame:
        if len(frame_poses_df) <= 1:
            continue

        # pose_gaze_vectors = []
        # pose_orient_vectors = []
        # pose_keypoints3d = frame_poses_df["global3d_coco13"]
        # pose_cameras = frame_poses_df["camera"].to_list()
        # for p, pose_kpts3d in enumerate(pose_keypoints3d):
        #    projected_pose = project_pose(pose_kpts3d, pose_cameras[p])
        #    _, direction_vector = estimate_gaze_from_landmarks(
        #        projected_pose[0], projected_pose[1], projected_pose[2]
        #   )
        #   pose_gaze_vectors.append(direction_vector)
        #   orientation_vector = estimate_orientation_from_landmarks(
        #       projected_pose[1], projected_pose[2]
        #   )
        #   pose_orient_vectors.append(orientation_vector)

        # gaze_similarities = cosine_similarity(np.array(pose_gaze_vectors))
        # pose_gaze_similarities_per_frame[poses_by_frame["frame"].iloc[0]] = np.mean(gaze_similarities[0][1:])

        # orient_similarities = cosine_similarity(np.array(pose_orient_vectors))
        # pose_orient_similarities_per_frame[poses_by_frame["frame"].iloc[0] = np.mean(orient_similarities[0][1:])

        # XXX This doesn't work
        #pose_angles = [vector.to_numpy() for vector in frame_poses_df["coco13_angles3d"]]
        #pose_similarities = cosine_similarity(np.array(pose_angles))
        #pose_similarities_per_frame[frame_poses_df["frame"].iloc[0]] = np.mean(
        #    pose_similarities[0][1:]
        #)

        # This works pretty well
        pose_embed = [vector.to_numpy() for vector in frame_poses_df["poem_embedding"]]
        pose_similarities = cosine_similarity(np.array(pose_embed))
        pose_similarities_per_frame[frame_poses_df["frame"].iloc[0]] = np.mean(
            pose_similarities[0][1:]
        )

        # This works OK, but not great
        #pose_coords = [vector.to_numpy() for vector in frame_poses_df["global3d_coco13"]]
        #pose_similarities = cosine_similarity(np.array(pose_coords))
        #pose_similarities_per_frame[frame_poses_df["frame"].iloc[0]] = np.mean(
        #    pose_similarities[0][1:]
        #)

    all_frame_pose_similarities = []
    for f in range(video_frame_count):
        if f in pose_similarities_per_frame:
            all_frame_pose_similarities.append(pose_similarities_per_frame[f])
        else:
            all_frame_pose_similarities.append(0)

    logging.info("Adding per-frame pose similarities to the DB for this video")

    await db.add_frame_pose_similarity(video_id, all_frame_pose_similarities)


if __name__ == "__main__":
    asyncio.run(main())
