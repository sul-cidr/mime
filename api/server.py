import asyncio
import json
import logging
import os
from pathlib import Path
from typing import Literal, Set
from uuid import UUID

import cv2
import imageio.v3 as iio
import numpy as np
import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi_utils.timing import add_timing_middleware
from PIL import Image

from lib.json_encoder import MimeJSONEncoder
from lib.pose_drawing import pad_and_excerpt_image
from lib.pose_utils import get_poem_embedding
from mime_db import MimeDb

load_dotenv()
VIDEO_SRC_FOLDER = os.getenv("VIDEO_SRC_FOLDER")
CACHE_FOLDER = os.getenv("CACHE_FOLDER")

try:
    assert VIDEO_SRC_FOLDER
except AssertionError:
    raise SystemExit("Error: VIDEO_SRC_FOLDER is required") from None

try:
    assert CACHE_FOLDER
except AssertionError:
    raise SystemExit("Error: CACHE_FOLDER is required") from None


logging.basicConfig(level=(os.getenv("LOG_LEVEL") or "INFO").upper())
logger = logging.getLogger(__name__)

mime_api = FastAPI(root_path=os.environ.get("PUBLIC_API_BASE", "/"))
add_timing_middleware(mime_api, record=logger.debug, prefix="api")

# Should only be used to meter jobs that might be run in "swarms"
# Could use a Semaphore instead to allowed limited concurrency, but maybe it's
# preferable to make the user wait a bit rather than risk overloading the server.
mime_api.server_lock = asyncio.Semaphore(3)

mime_api.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


async def resize_frame_image(
    video_id: UUID, img: np.ndarray, request: Request
) -> np.ndarray:
    img_width = img.shape[1]
    img_height = img.shape[0]
    video = await request.app.state.db.get_video_by_id(video_id)
    video_width = int(video["width"])
    video_height = int(video["height"])
    # Crop pixel values are always given in the scale of the ingested video.
    # So if the available video is smaller, the frame should be upscaled to the
    # dimensions of the original video.
    if (img_width != video_width) or (img_height != video_height):
        pil_img = Image.fromarray(img)
        resized_pil = pil_img.resize(
            (video_width, video_height), resample=Image.Resampling.LANCZOS
        )
        img = np.array(resized_pil)
        pil_img.close()
    return img


async def get_frame_image(video_id: UUID, frame: int, request: Request) -> np.ndarray:
    frame_image = Path(CACHE_FOLDER, str(video_id), "frames", f"{frame}.jpeg")
    if frame_image.exists():
        return iio.imread(frame_image)
    else:
        video = await request.app.state.db.get_video_by_id(video_id)
        video_name = video["video_name"]
        video_path = f"/videos/{video_name}"
        if not os.path.exists(video_path):
            # Silly hack to try to fall back to non-upscaled versions of videos
            video_name = video_name.replace("_upscaled", "")
            video_path = f"/videos/{video_name}"
        return iio.imread(video_path, index=frame - 1, plugin="pyav")


@mime_api.on_event("startup")
async def startup():
    mime_api.state.db = await MimeDb.create(drop=False)


@mime_api.get("/")
async def root():
    return {"message": "MIME API"}


@mime_api.get("/videos/")
async def videos(request: Request):
    available_videos = await request.app.state.db.get_available_videos()
    return {"videos": available_videos}


@mime_api.get("/frame/{video_id}/{frame}/")
async def get_frame(video_id: UUID, frame: int, request: Request):
    img = await get_frame_image(video_id, frame, request)
    return Response(
        content=iio.imwrite("<bytes>", img, extension=".jpeg"),
        media_type="image/jpeg",
    )


@mime_api.get("/frame/excerpt/{video_id}/{frame}/{xywh}/")
async def get_frame_region(video_id: UUID, frame: int, xywh: str, request: Request):
    img = await get_frame_image(video_id, frame, request)
    img = await resize_frame_image(video_id, img, request)
    x, y, w, h = [round(float(elt)) for elt in xywh.split(",")]
    img_region = pad_and_excerpt_image(img, x, y, w, h)
    return Response(
        content=iio.imwrite("<bytes>", img_region, extension=".jpeg"),
        media_type="image/jpeg",
    )


@mime_api.get("/frame/resize/{video_id}/{frame}/{xywh_resize}/")
async def get_frame_region_resized(
    video_id: UUID, frame: int, xywh_resize: str, request: Request
):
    img = await get_frame_image(video_id, frame, request)
    img = await resize_frame_image(video_id, img, request)
    xywh, resize_dims = xywh_resize.split("|")
    x, y, w, h = [round(float(elt)) for elt in xywh.split(",")]
    img_region = pad_and_excerpt_image(img, x, y, w, h)
    rw, rh = [round(float(elt)) for elt in resize_dims.split(",")]
    if rw is not None and rh is not None:
        resized_region = cv2.resize(img_region, (rw, rh))
    elif rw is not None and rh is None:
        resized_region = cv2.resize(img_region, (rw, h))
    elif rw is None and rh is not None:
        resized_region = cv2.resize(img_region, (w, rh))
    else:
        raise ValueError("Invalid resize dimensions specified")
    return Response(
        content=iio.imwrite("<bytes>", resized_region, extension=".jpeg"),
        media_type="image/jpeg",
    )


@mime_api.get("/pose_cluster_image/{video_name}/{cluster_id}/")
async def get_pose_cluster_image(video_name: str, cluster_id: int):
    image_path = f"/app/pose_cluster_images/{video_name}/{cluster_id}.png"
    img = iio.imread(image_path)
    return Response(
        content=iio.imwrite("<bytes>", img, extension=".png"),
        media_type="image/png",
    )


@mime_api.get("/face_image/{video_name}/{image_fn}/")
async def get_face_image(video_name: str, image_fn: str):
    image_path = f"/app/face_images/{video_name}/{image_fn}"
    img = iio.imread(image_path)
    return Response(
        content=iio.imwrite("<bytes>", img, extension=".png"),
        media_type="image/png",
    )


@mime_api.get("/labeled_face_data/{video_name}/")
async def get_labeled_face_data(video_name: str):
    json_path = f"/app/face_images/{video_name}/cluster_id_to_image.json"
    # it probably isn't necessary to round-trip text-json-text, but maybe this
    # provides some kind of santitization?
    json_data = {}
    if os.path.isfile(json_path):
        with open(json_path, "r", encoding="utf-8") as json_file:
            json_data = json.load(json_file)
    return Response(
        content=json.dumps(json_data),
        media_type="application/json",
    )


@mime_api.get("/frame_track_pose/{video_id}/{frameno}/{track_id}")
async def pose(video_id: UUID, frameno: int, track_id: int, request: Request):
    pose_data = await request.app.state.db.get_pose_by_frame_and_track(
        video_id, frameno, track_id
    )
    return Response(
        content=json.dumps(pose_data, cls=MimeJSONEncoder),
        media_type="application/json",
    )


@mime_api.get("/frame_track_face/{video_id}/{frameno}/{track_id}")
async def face(video_id: UUID, frameno: int, track_id: int, request: Request):
    pose_data = await request.app.state.db.get_face_by_frame_and_track(
        video_id, frameno, track_id
    )
    return Response(
        content=json.dumps(pose_data, cls=MimeJSONEncoder),
        media_type="application/json",
    )


@mime_api.get("/poses/{video_id}/")
async def poses(video_id: UUID, request: Request):
    frame_data = Path(CACHE_FOLDER, str(video_id), "pose_data_by_frame.json")
    if frame_data.exists():
        with frame_data.open("r", encoding="utf-8") as _fh:
            frame_data = _fh.read()
    else:
        frame_data = await request.app.state.db.get_pose_data_by_frame(video_id)
        frame_data = json.dumps(frame_data, cls=MimeJSONEncoder)
        cache_dir = Path(CACHE_FOLDER, str(video_id))
        cache_dir.mkdir(parents=True, exist_ok=True)
        with (cache_dir / "pose_data_by_frame.json").open("w") as _fh:
            _fh.write(frame_data)

    return Response(
        content=frame_data,
        media_type="application/json",
    )


@mime_api.get("/shots/{video_id}/")
async def shots(video_id: UUID, request: Request):
    shot_data = await request.app.state.db.get_video_shot_boundaries(video_id)
    return Response(
        content=json.dumps(shot_data, cls=MimeJSONEncoder),
        media_type="application/json",
    )


@mime_api.get("/poses/{video_id}/{frame}/")
async def poses_by_frame(video_id: UUID, frame: int, request: Request):
    frame_data = await request.app.state.db.get_frame_data(video_id, frame)
    return Response(
        content=json.dumps(frame_data, cls=MimeJSONEncoder),
        media_type="application/json",
    )


@mime_api.get("/frame_info/{video_id}/{frame}/")
async def get_frame_info(video_id: UUID, frame: int, request: Request):
    frame_info = await request.app.state.db.get_frame_info(video_id, frame)
    return Response(
        content=json.dumps(frame_info, cls=MimeJSONEncoder),
        media_type="application/json",
    )


@mime_api.get("/clustered_faces/{video_id}/")
async def clustered_faces(video_id: UUID, request: Request):
    frame_data = await request.app.state.db.get_clustered_face_data_from_video(video_id)
    return Response(
        content=json.dumps(frame_data, cls=MimeJSONEncoder),
        media_type="application/json",
    )


@mime_api.get("/clustered_poses/{video_id}/")
async def clustered_poses(video_id: UUID, request: Request):
    frame_data = await request.app.state.db.get_clustered_movelet_data_from_video(
        video_id
    )
    return Response(
        content=json.dumps(frame_data, cls=MimeJSONEncoder),
        media_type="application/json",
    )


@mime_api.get("/faces/{video_id}/{frame}/")
async def faces_by_frame(video_id: UUID, frame: int, request: Request):
    frame_data = await request.app.state.db.get_frame_faces(video_id, frame)
    return Response(
        content=json.dumps(frame_data, cls=MimeJSONEncoder),
        media_type="application/json",
    )


@mime_api.get("/hands/{video_id}/{frame}/")
async def hands_by_frame(video_id: UUID, frame: int, request: Request):
    frame_data = await request.app.state.db.get_frame_hands(video_id, frame)
    return Response(
        content=json.dumps(frame_data, cls=MimeJSONEncoder),
        media_type="application/json",
    )


# compares a known pose from the DB to others in the DB (c.f. "search_nearest_")
@mime_api.get(
    "/poses/similar/{max_results}/{metric_and_max}/{video_param}/{frame}/{pose_idx}/{avoid_shot}/{frames_between_matches}/"
)
async def get_nearest_poses(
    max_results: int,
    metric_and_max: str,
    video_param: UUID | str,
    frame: int,
    pose_idx: int,
    avoid_shot: int,
    frames_between_matches: int,
    request: Request,
):
    metric, max_distance = metric_and_max.split("|")

    embedding = "norm"
    if metric == "view_invariant":
        metric = "cosine"
        embedding = "poem_embedding"
    elif metric == "global":
        metric = "cosine"
        embedding = "global3d_coco13"

    frame_data = await request.app.state.db.get_nearest_poses(
        video_param,
        frame,
        pose_idx,
        metric,
        embedding,
        float(max_distance),
        avoid_shot,
        frames_between_matches,
        max_results,
    )

    return Response(
        content=json.dumps(frame_data, cls=MimeJSONEncoder),
        media_type="application/json",
    )


# searches the DB for similar poses to pose coords from webcam or other source
@mime_api.get(
    "/poses/similar/{max_results}/{metric_and_max}/{video_param}/{coords}/{frames_between_matches}/"
)
async def search_nearest_poses(
    max_results: int,
    metric_and_max: str,
    video_param: UUID | str,
    coords: str,
    frames_between_matches: int,
    request: Request,
):
    metric, max_distance = metric_and_max.split("|")

    if metric == "global":
        pose_coords = list(map(float, coords.split(",")))
    else:
        pose_coords = list(map(int, coords.split(",")))

    print(
        "Routed to search_nearest_poses, coords are",
        coords,
        "frames_between_matches are",
        frames_between_matches,
        "metric is",
        metric,
        "max is",
        max_distance,
    )

    query_pose = pose_coords

    embedding = "norm"
    if metric == "view_invariant":
        metric = "cosine"
        embedding = "poem_embedding"
        query_pose = get_poem_embedding(pose_coords)
    elif metric == "global":
        metric = "cosine"
        embedding = "global3d_coco13"

    frame_data = await request.app.state.db.search_by_pose(
        video_param,
        query_pose,
        metric,
        embedding,
        float(max_distance),
        frames_between_matches,
        max_results,
    )

    return Response(
        content=json.dumps(frame_data, cls=MimeJSONEncoder),
        media_type="application/json",
    )


# compares a known hand from the DB to others in the DB
@mime_api.get(
    "/hands/similar/{max_results}/{metric_and_max}/{video_param}/{frame}/{pose_idx}/{is_right}/{avoid_shot}/{frames_between_matches}/"
)
async def get_nearest_hands(
    max_results: int,
    metric_and_max: str,
    video_param: UUID | str,
    frame: int,
    pose_idx: int,
    is_right: bool,
    avoid_shot: int,
    frames_between_matches: int,
    request: Request,
):
    metric, max_distance = metric_and_max.split("|")

    embedding = "joint_angles3d"
    if metric == "cosine":
        embedding = "class_weights"
    elif metric == "joint_angles":
        metric = "cosine"
        embedding = "joint_angles3d"
    elif metric == "global3d":
        metric = "cosine"
        embedding = "rectified3d"

    hand_data = await request.app.state.db.get_nearest_hands(
        video_param,
        frame,
        pose_idx,
        is_right,
        metric,
        embedding,
        float(max_distance),
        avoid_shot,
        frames_between_matches,
        max_results,
    )

    return Response(
        content=json.dumps(hand_data, cls=MimeJSONEncoder),
        media_type="application/json",
    )


@mime_api.get(
    "/actions/similar/{max_results}/{metric_and_max}/{video_param}/{frame}/{track_id}/{avoid_shot}/{frames_between_matches}/"
)
async def get_nearest_actions(
    max_results: int,
    metric_and_max: str,
    video_param: UUID | str,
    frame: int,
    track_id: int,
    avoid_shot: int,
    frames_between_matches: int,
    request: Request,
):
    # metric is probably always cosine
    _, max_distance = metric_and_max.split("|")

    frame_data = await request.app.state.db.get_nearest_actions(
        video_param,
        frame,
        track_id,
        float(max_distance),
        avoid_shot,
        frames_between_matches,
        max_results,
    )

    return Response(
        content=json.dumps(frame_data, cls=MimeJSONEncoder),
        media_type="application/json",
    )


# XXX Movelets search functions probably will be removed soon, so not maintained
@mime_api.get("/movelets/pose/{video_id}/{frame}/{track_id}/")
async def get_movelet_from_pose(
    video_id: UUID, frame: int, track_id: int, request: Request
):
    movelet_data = await request.app.state.db.get_movelet_from_pose(
        video_id, frame, track_id
    )
    return Response(
        content=json.dumps(movelet_data, cls=MimeJSONEncoder),
        media_type="application/json",
    )


@mime_api.get(
    "/movelets/similar/{max_results}/{metric_and_max}/{video_id}/{frame}/{track_id}/{avoid_shot}/"
)
async def get_nearest_movelets(
    max_results: int,
    metric_and_max: str,
    video_id: UUID,
    frame: int,
    track_id: int,
    avoid_shot: int,
    request: Request,
):
    metric, max_distance = metric_and_max.split("|")

    movelet_data = await request.app.state.db.get_nearest_movelets(
        video_id, frame, track_id, metric, float(max_distance), avoid_shot, max_results
    )
    return Response(
        content=json.dumps(movelet_data, cls=MimeJSONEncoder),
        media_type="application/json",
    )


@mime_api.get("/pose-search/")
async def pose_search(
    request: Request,
    pose: str,
    search_type: Literal["cosine", "euclidean", "view_invariant", "3d"] = "cosine",
    videos: Set[str] = Query(None),  # noqa: B008
    limit: int = 50,
    exclude_within_frames: int = 30,
):
    pose_coords = json.loads(pose)
    results = await request.app.state.db.search_poses(
        pose_coords=pose_coords,
        search_type=search_type,
        videos=videos,
        limit=limit,
        exclude_within_frames=exclude_within_frames,
    )
    return Response(
        content=json.dumps(results, cls=MimeJSONEncoder),
        media_type="application/json",
    )


@mime_api.get("/pose-prevalence/")
async def pose_prevalence(
    request: Request,
    video_id: str,
    pose: str,
    search_type: Literal["cosine", "euclidean", "view_invariant", "3d"] = "cosine",
):
    pose_coords = [float(coord) for coord in pose.split(",")]

    async with mime_api.server_lock:
        results = await request.app.state.db.pose_or_hand_prevalence(
            video=video_id,
            pose_or_hand="pose",
            pose_coords=pose_coords,
            search_type=search_type,
        )

        return Response(
            content=json.dumps(results, cls=MimeJSONEncoder),
            media_type="application/json",
        )


@mime_api.get("/hand-search/")
async def hand_search(
    request: Request,
    embedding: str,
    search_type: Literal["joint_angles3d", "embedding", "global3d"],
    videos: Set[str] = Query(None),  # noqa: B008
    limit: int = 50,
    exclude_within_frames: int = 30,
):
    embedding = json.loads(embedding)
    results = await request.app.state.db.search_hands(
        embedding=embedding,
        search_type=search_type,
        videos=videos,
        limit=limit,
        exclude_within_frames=exclude_within_frames,
    )
    return Response(
        content=json.dumps(results, cls=MimeJSONEncoder),
        media_type="application/json",
    )


@mime_api.get("/hand-prevalence/")
async def hand_prevalence(
    request: Request,
    video_id: str,
    hand: str,
    search_type: Literal["view_invariant", "3d"] = "view_invariant",
):
    hand_coords = [float(coord) for coord in hand.split(",")]
    results = await request.app.state.db.pose_or_hand_prevalence(
        video=video_id,
        pose_or_hand="hand",
        coords=hand_coords,
        search_type=search_type,
    )
    return Response(
        content=json.dumps(results, cls=MimeJSONEncoder),
        media_type="application/json",
    )


@mime_api.get("/analyze_video_motion/{dims}/{video_ids}/")
async def analyze_video_motion(dims: str, video_ids: str, request: Request):
    video_uuid_strings = tuple(video_ids.split("|"))
    is_3d = dims == "3d"
    data = await request.app.state.db.analyze_video_motion(video_uuid_strings, is_3d)
    return Response(
        content=json.dumps(data, cls=MimeJSONEncoder),
        media_type="application/json",
    )


@mime_api.get("/viz_video_motion/{dims}/{video_id}/")
async def viz_video_motion(dims: str, video_id: str, request: Request):
    is_3d = dims == "3d"
    img = await request.app.state.db.viz_video_motion(video_id, is_3d)
    return Response(
        content=iio.imwrite("<bytes>", img, extension=".png"),
        media_type="image/png",
    )


@mime_api.get("/analyze_video_spacing/{video_ids}/")
async def analyze_video_spacing(video_ids: str, request: Request):
    video_uuid_strings = tuple(video_ids.split("|"))
    data = await request.app.state.db.analyze_video_spacing(video_uuid_strings)
    return Response(
        content=json.dumps(data, cls=MimeJSONEncoder),
        media_type="application/json",
    )


@mime_api.get("/viz_video_spacing/{video_id}/")
async def viz_video_spacing(video_id: str, request: Request):
    img = await request.app.state.db.viz_video_spacing(video_id)
    return Response(
        content=iio.imwrite("<bytes>", img, extension=".png"),
        media_type="image/png",
    )


@mime_api.get("/analyze_video_sidereal/{video_ids}/")
async def analyze_video_sidereal(video_ids: str, request: Request):
    video_uuid_strings = tuple(video_ids.split("|"))
    data = await request.app.state.db.analyze_video_sidereal(video_uuid_strings)
    return Response(
        content=json.dumps(data, cls=MimeJSONEncoder),
        media_type="application/json",
    )


@mime_api.get("/viz_video_sidereal/{video_id}/")
async def viz_video_sidereal(video_id: str, request: Request):
    img = await request.app.state.db.viz_video_sidereal(video_id)
    return Response(
        content=iio.imwrite("<bytes>", img, extension=".png"),
        media_type="image/png",
    )


@mime_api.get("/profile/{poses_or_hands}/{metric}/{video_id}/")
async def generate_profile(
    poses_or_hands: str, metric: str, video_id: str, request: Request
):
    img = await request.app.state.db.generate_profile(poses_or_hands, metric, video_id)
    return Response(
        content=iio.imwrite("<bytes>", img, extension=".png"),
        media_type="image/png",
    )


if __name__ == "__main__":
    uvicorn.run("server:mime_api", host="0.0.0.0", port=5000, reload=True)
