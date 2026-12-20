export type FilmPlanItem = {
  id: string;
  position: number;
  title: string;
  era: string;
  summary: string;
  key_events: string[];
  source_book: string;
  episode_id: string | null;
};

export type FilmPlan = {
  series_id: string;
  plan_status: string;
  plan_error: string;
  items: FilmPlanItem[];
};

export type FilmEpisodeSummary = {
  id: string;
  number: number;
  title: string;
  status: string;
  shots_total: number;
  clips_done: number;
};

export type FilmSeries = {
  id: string;
  title: string;
  plan_status: string;
  plan_error: string;
  /** The fact checker reviews and approves each script by itself. */
  auto_approve: boolean;
  episodes?: FilmEpisodeSummary[];
};

export type FilmAction = { from: number; to: number; text: string };
export type FilmDialogue = { speaker: string; tone: string; line: string };

export type FilmShot = {
  id: string;
  number: number;
  start_seconds: number;
  part_title: string;
  location: string;
  characters: string[];
  camera: string;
  actions: FilmAction[];
  dialogue: FilmDialogue | null;
  narration: string;
  source_ref: string;
  approval: string;
  owner_note: string;
  flow_prompt: string | null;
  clip_asset_id: string | null;
};

/** A verified hadith or Qur'an text the script may cite (R1, R2, ...). */
export type FilmRef = {
  key: string;
  collection: string;
  collection_name: string;
  number: string;
  label: string;
  book: string;
  grade: string;
  event: string;
  summary: string;
  arabic: string;
  indonesian: string;
  search_text: string;
};

export type FilmEpisode = {
  id: string;
  series_id: string;
  number: number;
  title: string;
  lesson: string;
  status: string;
  error: string;
  /** null: written before the hadith library was used. */
  refs: FilmRef[] | null;
  shots: FilmShot[];
};

export type FilmPackShot = {
  id: string;
  number: number;
  start: string;
  end: string;
  approval: string;
  flow_prompt: string | null;
  frame_url: string | null;
  frame_pending: boolean;
  frame_failed: boolean;
  sheet_urls: string[];
  clip_url: string | null;
  mode: string;
  /** The previous shot's number when this one stays in the same place: extend that clip in Flow. */
  continues_from: number | null;
  /** Last picture of the previous clip (same place): upload it to Flow as this shot's start. */
  previous_last_frame_url: string | null;
};

export type FilmPack = {
  episode: {
    id: string;
    series_id: string;
    number: number;
    title: string;
    status: string;
    /** Stage 2: none | assembling | uploading | retrying | published | failed */
    video_status: string;
    video_error: string;
    youtube_video_id: string | null;
    youtube_privacy: string;
  };
  /** Start pictures come from the laptop; off: clips are made in Flow from the prompt. */
  pictures: boolean;
  progress: { done: number; total: number };
  today: string[];
  characters: {
    id: string;
    key: string;
    name: string;
    kind: string;
    sheet_url: string | null;
    /** Copy into Flow's image tool to make this character's picture once. */
    sheet_prompt: string;
  }[];
  shots: FilmPackShot[];
};

export type FilmToday = {
  shots: {
    id: string;
    number: number;
    episode_id: string;
    episode_number: number;
    episode_title: string;
    clip_url: string | null;
  }[];
};

export const MISSING_REF = "[PERLU RUJUKAN]";
