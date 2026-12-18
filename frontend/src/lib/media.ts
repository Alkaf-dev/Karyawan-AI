import { API_URL } from "@/lib/api";

/** Stored asset URLs look like `/media/...` and are served from the API origin, not under `/api/v1`. */
export function mediaUrl(url: string | null | undefined) {
  if (!url) return "";
  if (/^https?:\/\//.test(url)) return url;
  return `${API_URL.replace(/\/api\/v1$/, "")}${url}`;
}
