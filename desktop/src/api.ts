/**
 * KirxTV Desktop API Client (device_class = "pc", automatic JWT refresh).
 */

export interface TitleItem {
  tmdb_id: number;
  media_type: string;
  title: string;
  overview: string;
  release_date: string;
  poster_path: string;
  backdrop_path: string;
  vote_average: number;
  genres: string[];
  trailer_youtube_key: string;
}

export interface MediaFile {
  id: number;
  file_name: string;
  quality: string;
  codec: string;
  audio_langs: string[];
}

export interface TitleDetail extends TitleItem {
  cast: string[];
  can_stream: boolean;
  files: MediaFile[];
}

export interface HomeData {
  hero: TitleItem | null;
  continue_watching: TitleItem[];
  for_you: TitleItem[];
  recently_added: TitleItem[];
  trending: TitleItem[];
}

export function getApiBase(): string {
  return (localStorage.getItem("kirxtv_api_base") || "http://localhost:8000").replace(/\/$/, "");
}

export function setApiBase(url: string) {
  localStorage.setItem("kirxtv_api_base", url.replace(/\/$/, ""));
}

export function getDeviceId(): string {
  let id = localStorage.getItem("kirxtv_pc_device_id");
  if (!id) {
    id = `pc-${crypto.randomUUID()}`;
    localStorage.setItem("kirxtv_pc_device_id", id);
  }
  return id;
}

export function posterUrl(path: string): string {
  if (!path) return "";
  return path.startsWith("http") ? path : `https://image.tmdb.org/t/p/w500${path}`;
}

export function backdropUrl(path: string): string {
  if (!path) return "";
  return path.startsWith("http") ? path : `https://image.tmdb.org/t/p/w1280${path}`;
}

async function refreshSession(): Promise<boolean> {
  const refresh_token = localStorage.getItem("kirxtv_refresh_token");
  if (!refresh_token) return false;
  const res = await fetch(`${getApiBase()}/api/auth/refresh`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh_token })
  });
  if (!res.ok) {
    localStorage.removeItem("kirxtv_access_token");
    localStorage.removeItem("kirxtv_refresh_token");
    return false;
  }
  const data = await res.json();
  localStorage.setItem("kirxtv_access_token", data.access_token);
  localStorage.setItem("kirxtv_refresh_token", data.refresh_token);
  return true;
}

export async function apiFetch<T>(path: string, init: RequestInit = {}, retry = true): Promise<T> {
  const token = localStorage.getItem("kirxtv_access_token");
  const headers = new Headers(init.headers || {});
  if (!headers.has("Content-Type") && init.body) {
    headers.set("Content-Type", "application/json");
  }
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const res = await fetch(`${getApiBase()}${path}`, { ...init, headers });
  if (res.status === 401 && retry) {
    const ok = await refreshSession();
    if (ok) return apiFetch<T>(path, init, false);
  }
  const json = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(json.detail || `HTTP ${res.status}`);
  }
  return json as T;
}
