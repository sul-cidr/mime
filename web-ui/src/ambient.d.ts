type FixedLengthArray<
  T,
  N extends number,
  R extends readonly T[] = [],
> = R["length"] extends N ? R : Tuple<T, N, readonly [T, ...R]>;

type Coco13SkeletonWithConfidence = FixedLengthArray<number, 39>;
type Coco13SkeletonNoConfidence = FixedLengthArray<number, 26>;
type Coco13Skeleton3D = FixedLengthArray<number, 39>;
type Coco17SkeletonWithConfidence = FixedLengthArray<number, 51>;
type Coco17SkeletonNoConfidence = FixedLengthArray<number, 34>;
type SmplSkeletonWithConfidence = FixedLengthArray<number, 135>;
type Smpl3DSkeleton = FixedLengthArray<number, 39>;
type SmplSkeletonNoConfidence = FixedLengthArray<number, 90>;
type CocoSkeletonWithConfidence =
  | Coco13SkeletonWithConfidence
  | Coco17SkeletonWithConfidence;
type CocoSkeletonNoConfidence =
  | Coco13SkeletonNoConfidence
  | Coco17SkeletonNoConfidence;
type FaceLandmarks = FixedLengthArray<number, 10>;
type HandJoints2D = FixedLengthArray<number, 42>;
type HandJoints3D = FixedLengthArray<number, 63>;
type FaceEmbedding = FixedLengthArray<number, 4096>;

type VideoRecord = {
  id: string; // TODO UUID
  video_name: string;
  width: number;
  height: number;
  frame_count: number;
  fps: number;
  pose_ct: number;
  poses_per_frame: number;
  face_ct: number;
  hand_ct: number;
  track_ct: number;
  shot_ct: number;
};

type PoseRecord = {
  video_id: string;
  video_name: string;
  frame: number;
  pose_idx: number;
  keypoints: Coco13SkeletonNoConfidence;
  keypointsopp: Coco17SkeletonWithConfidence;
  global3d_coco13: Coco13Skeleton3D;
  keypoints3d: Smpl3DSkeleton;
  bbox: FixedLengthArray<number, 4>; // bbox format is x0, y0, width, height
  camera: FixedLengthArray<number, 3>;
  score: number;
  track_id: number | null;
  norm: Coco13SkeletonNoConfidence;
  face_bbox: FixedLengthArray<number, 4> | undefined; // copied from FaceRecord
  face_landmarks: FaceLandmarks | undefined; // if match is found
  rh_bbox: FixedLengthArray<number, 4> | undefined; // copied from HandRecord
  rh_keypoints_2d: HandJoints2D | undefined; // if match is found
  rh_keypoints_3d: HandJoints3D | undefined; // if match is found
  lh_bbox: FixedLengthArray<number, 4> | undefined; // copied from HandRecord
  lh_keypoints_2d: HandJoints2D | undefined; // if match is found
  lh_keypoints_3d: HandJoints3D | undefined; // if match is found
  keypoints4dh: SmplSkeletonWithConfidence | undefined;
  norm4dh: SmplSkeletonNoConfidence | undefined;
  ava_action: FixedLengthArray<number, 60> | undefined;
  action_labels: string[3] | undefined;
  hidden: boolean | undefined;
  distance?: number;
  shot: number | 0;
  face_cluster_id: number | null;
  pose_interest: number | 0;
  action_interest: number | 0;
  from_webcam: boolean | false;
  search_is_right: boolean | undefined;
  hand_global_orient: FixedLengthArray<number, 3>;
  search_hand_keypoints2d: HandJoints3D | undefined; // for search; should rename
};

type ActionRecord = {
  ava_action: FixedLengthArray<number, 60> | undefined;
  action_labels: string[3] | undefined;
};

type FaceRecord = {
  video_id: number;
  frame: number;
  pose_idx: number;
  bbox: FixedLengthArray<number, 4>;
  confidence: number;
  landmarks: FaceLandmarks;
  embedding: FaceEmbedding;
  track_id: number;
  cluster_id: number;
  time: string | undefined;
};

type HandRecord = {
  video_id: number;
  frame: number;
  pose_idx: number;
  personid: number;
  bbox: FixedLengthArray<number, 4>;
  is_right: boolean;
  confidence: number;
  camera: FixedLengthArray<number, 3>;
  camera_transform: FixedLengthArray<number, 3>;
  keypoints2d: HandJoints2D;
  keypoints3d: HandJoints3D;
  global_orient: FixedLengthArray<number, 3>;
  track_id: number | null;
  cluster_id: number | null;
};

type FrameRecord = {
  frame: number;
  badScore: number;
  faceCt: number;
  handCt: number;
  trackCt: number;
  isShot: number | undefined;
  movement3d: number | undefined;
  joint_movement3d: number | undefined;
  pose_interest: number | undefined;
  action_interest: number | undefined;
  sync_motion3d: number | undefined;
  pose_similarity: number | undefined;
  sidereal_motion: number | undefined;
  sim_pose: number | undefined;
  sim_action: number | undefined;
  sim_hand: number | undefined;
  time: string | undefined;
  shot: number | 0;
};

type ShotRecord = {
  frame: number;
  isShot: number | undefined;
  shot: number | 0;
};

type MoveletRecord = {
  video_id: number;
  track_id: number;
  start_frame: number;
  end_frame: number;
  pose_idx: number;
  prev_norm: Coco13SkeletonNoConfidence;
  norm: Coco13SkeletonNoConfidence;
  hidden: boolean | undefined;
  distance?: number;
  cluster_id: number;
  face_cluster_id: number | null;
  time: string | undefined;
};
