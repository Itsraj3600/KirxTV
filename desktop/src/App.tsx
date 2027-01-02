import React, { useEffect, useRef, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import {
  Film,
  Home,
  Search,
  Calendar,
  CreditCard,
  Settings,
  Play,
  Lock,
  Maximize,
  ArrowLeft
} from "lucide-react";
import {
  apiFetch,
  backdropUrl,
  getApiBase,
  getDeviceId,
  HomeData,
  MediaFile,
  posterUrl,
  setApiBase,
  TitleDetail,
  TitleItem
} from "./api";
import { DESKTOP_VERSION_CODE, DESKTOP_VERSION_NAME } from "./version";

type Tab = "home" | "search" | "upcoming" | "plans" | "settings";

async function setCaptureProtection(enabled: boolean) {
  try {
    await invoke("set_capture_protection", { enabled });
  } catch {
    // No-op when running in plain browser preview outside Tauri
  }
}

export default function App() {
  const [authed, setAuthed] = useState(Boolean(localStorage.getItem("kirxtv_access_token")));
  const [pureBlack, setPureBlack] = useState(localStorage.getItem("kirxtv_pure_black") === "1");
  const [tab, setTab] = useState<Tab>("home");
  const [selectedTmdbId, setSelectedTmdbId] = useState<number | null>(null);
  const [forcedUpdate, setForcedUpdate] = useState<{
    version_name: string;
    apk_url: string;
    sha256: string;
    changelog: string;
  } | null>(null);
  const [updating, setUpdating] = useState(false);
  const [updateErr, setUpdateErr] = useState("");

  useEffect(() => {
    apiFetch<{ force_update: boolean; latest: any }>(
      `/api/updates?platform=desktop&current_version_code=${DESKTOP_VERSION_CODE}`
    )
      .then((res) => {
        if (res.force_update && res.latest) setForcedUpdate(res.latest);
      })
      .catch(() => {});
  }, []);

  if (forcedUpdate) {
    const fullUrl = forcedUpdate.apk_url.startsWith("http")
      ? forcedUpdate.apk_url
      : `${getApiBase()}${forcedUpdate.apk_url}`;
    return (
      <div className="flex h-screen w-screen items-center justify-center bg-canvas p-6 text-white">
        <div className="w-full max-w-md rounded-2xl border border-accent/60 bg-card p-8">
          <h1 className="font-display text-2xl font-bold text-accent">Update Required</h1>
          <p className="mt-2 text-sm font-semibold">
            KirxTV PC v{DESKTOP_VERSION_NAME} → v{forcedUpdate.version_name}
          </p>
          {forcedUpdate.changelog && (
            <p className="mt-3 text-sm text-white/70">{forcedUpdate.changelog}</p>
          )}
          {updateErr && <p className="mt-3 text-xs text-warn">{updateErr}</p>}
          <button
            disabled={updating}
            onClick={async () => {
              setUpdating(true);
              setUpdateErr("");
              try {
                await invoke("download_and_install_update", {
                  url: fullUrl,
                  expectedSha256: forcedUpdate.sha256
                });
              } catch (e: any) {
                setUpdateErr(String(e));
                setUpdating(false);
              }
            }}
            className="mt-6 w-full rounded-lg bg-accent py-3 text-sm font-bold text-white hover:opacity-90 disabled:opacity-50"
          >
            {updating ? "Downloading & Verifying..." : `Download & Install v${forcedUpdate.version_name}`}
          </button>
        </div>
      </div>
    );
  }

  // Active player state
  const [playing, setPlaying] = useState<{
    detail: TitleDetail;
    file: MediaFile;
    streamUrl: string;
  } | null>(null);

  if (!authed) {
    return <AuthView onSuccess={() => setAuthed(true)} />;
  }

  if (playing) {
    return (
      <DesktopPlayer
        detail={playing.detail}
        initialFile={playing.file}
        initialUrl={playing.streamUrl}
        onClose={() => setPlaying(null)}
      />
    );
  }

  return (
    <div
      className="flex h-screen w-screen overflow-hidden bg-canvas text-white"
      style={
        pureBlack
          ? undefined
          : { background: "radial-gradient(circle at 60% 0%, rgba(229,9,20,0.14), #000000 50%)" }
      }
    >
      {/* Left Sidebar */}
      <aside className="flex w-56 flex-col border-r border-white/10 bg-card p-4">
        <div className="mb-8 flex items-center gap-2 font-display text-2xl font-bold text-accent">
          <Film className="h-6 w-6" /> KirxTV
        </div>
        <nav className="flex flex-1 flex-col gap-1">
          {(
            [
              ["home", "Home", Home],
              ["search", "Search & Request", Search],
              ["upcoming", "Coming Soon", Calendar],
              ["plans", "Plans & Billing", CreditCard],
              ["settings", "Settings", Settings]
            ] as const
          ).map(([id, label, Icon]) => (
            <button
              key={id}
              onClick={() => {
                setSelectedTmdbId(null);
                setTab(id);
              }}
              className={`flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition ${
                tab === id && selectedTmdbId === null
                  ? "bg-elevated text-white"
                  : "text-white/70 hover:bg-sheet hover:text-white"
              }`}
            >
              <Icon className="h-4 w-4" />
              {label}
            </button>
          ))}
        </nav>
        <div className="mb-2 text-center text-[11px] text-white/40">
          KirxTV PC v{DESKTOP_VERSION_NAME}
        </div>
        <button
          onClick={() => {
            localStorage.removeItem("kirxtv_access_token");
            localStorage.removeItem("kirxtv_refresh_token");
            setAuthed(false);
          }}
          className="rounded-lg border border-white/10 px-3 py-2 text-xs text-white/60 hover:bg-elevated hover:text-white"
        >
          Sign Out
        </button>
      </aside>

      {/* Main Content */}
      <main className="flex-1 overflow-y-auto p-6">
        {selectedTmdbId !== null ? (
          <TitleDetailView
            tmdbId={selectedTmdbId}
            onBack={() => setSelectedTmdbId(null)}
            onPlay={(detail, file, streamUrl) => setPlaying({ detail, file, streamUrl })}
          />
        ) : tab === "home" ? (
          <HomeView onSelect={setSelectedTmdbId} />
        ) : tab === "search" ? (
          <SearchView onSelect={setSelectedTmdbId} />
        ) : tab === "upcoming" ? (
          <UpcomingView />
        ) : tab === "plans" ? (
          <PlansView />
        ) : (
          <SettingsView
            pureBlack={pureBlack}
            onTogglePureBlack={(v) => {
              setPureBlack(v);
              localStorage.setItem("kirxtv_pure_black", v ? "1" : "0");
            }}
          />
        )}
      </main>
    </div>
  );
}

function AuthView({ onSuccess }: { onSuccess: () => void }) {
  const [isReg, setIsReg] = useState(false);
  const [apiUrl, setApiUrl] = useState(getApiBase());
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setApiBase(apiUrl);
    try {
      const path = isReg ? "/api/auth/register" : "/api/auth/login";
      const data = await apiFetch<{ access_token: string; refresh_token: string }>(path, {
        method: "POST",
        body: JSON.stringify({
          email,
          password,
          device_id: getDeviceId(),
          device_name: "KirxTV Windows PC",
          device_class: "pc"
        })
      });
      localStorage.setItem("kirxtv_access_token", data.access_token);
      localStorage.setItem("kirxtv_refresh_token", data.refresh_token);
      onSuccess();
    } catch (err: any) {
      if (String(err.message).includes("PLAN_DEVICE_NOT_ALLOWED")) {
        setError("PC playback requires the Pro Family plan. Upgrade in the KirxTV mobile app.");
      } else {
        setError(err.message || "Authentication failed");
      }
    }
  }

  return (
    <div className="flex h-screen items-center justify-center bg-canvas p-6">
      <form
        onSubmit={submit}
        className="w-full max-w-md rounded-xl border border-white/10 bg-card p-8"
      >
        <h1 className="font-display text-3xl font-bold text-accent">KirxTV Desktop</h1>
        <p className="mt-1 text-sm text-white/65">
          {isReg ? "Create your private account" : "Sign in with your Pro Family account"}
        </p>

        <div className="mt-6 space-y-4">
          <input
            className="w-full rounded-lg border border-white/10 bg-elevated px-3 py-2.5 text-sm"
            value={apiUrl}
            onChange={(e) => setApiUrl(e.target.value)}
            placeholder="Backend URL (https://...)"
          />
          <input
            className="w-full rounded-lg border border-white/10 bg-elevated px-3 py-2.5 text-sm"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="Email"
            type="email"
            required
          />
          <input
            className="w-full rounded-lg border border-white/10 bg-elevated px-3 py-2.5 text-sm"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Password"
            type="password"
            required
          />
        </div>

        {error && <p className="mt-3 text-xs text-accent">{error}</p>}

        <button
          type="submit"
          className="mt-6 w-full rounded-lg bg-accent py-2.5 font-semibold text-white hover:opacity-90"
        >
          {isReg ? "Create Account" : "Sign In"}
        </button>
        <button
          type="button"
          onClick={() => setIsReg(!isReg)}
          className="mt-3 w-full text-center text-xs text-white/60 hover:text-white"
        >
          {isReg ? "Already have an account? Sign In" : "Need an account? Register"}
        </button>
      </form>
    </div>
  );
}

function HomeView({ onSelect }: { onSelect: (id: number) => void }) {
  const [home, setHome] = useState<HomeData | null>(null);
  useEffect(() => {
    apiFetch<HomeData>("/api/home").then(setHome).catch(() => {});
  }, []);

  if (!home) return <div className="text-white/60">Loading library...</div>;

  return (
    <div className="space-y-8">
      {home.hero && (
        <div
          onClick={() => onSelect(home.hero!.tmdb_id)}
          className="relative h-72 cursor-pointer overflow-hidden rounded-xl border border-white/10 bg-card"
        >
          {home.hero.backdrop_path && (
            <img
              src={backdropUrl(home.hero.backdrop_path)}
              alt={home.hero.title}
              className="h-full w-full object-cover opacity-70"
            />
          )}
          <div className="absolute inset-0 bg-gradient-to-t from-black via-black/40 to-transparent p-6 flex flex-col justify-end">
            <h2 className="font-display text-3xl font-bold">{home.hero.title}</h2>
            <p className="mt-1 max-w-2xl text-sm text-white/70 line-clamp-2">{home.hero.overview}</p>
          </div>
        </div>
      )}

      {[
        ["Continue Watching", home.continue_watching],
        ["For You", home.for_you],
        ["Recently Added", home.recently_added],
        ["Trending", home.trending]
      ].map(([heading, items]) =>
        (items as TitleItem[]).length > 0 ? (
          <section key={heading as string}>
            <h3 className="mb-3 font-display text-lg font-semibold">{heading as string}</h3>
            <div className="grid grid-cols-2 gap-4 sm:grid-cols-4 lg:grid-cols-6">
              {(items as TitleItem[]).map((t) => (
                <div
                  key={t.tmdb_id}
                  onClick={() => onSelect(t.tmdb_id)}
                  className="cursor-pointer rounded-lg border border-white/10 bg-card p-2 transition hover:border-accent"
                >
                  <img
                    src={posterUrl(t.poster_path)}
                    alt={t.title}
                    className="h-44 w-full rounded object-cover bg-sheet"
                  />
                  <div className="mt-2 truncate text-xs font-medium">{t.title}</div>
                </div>
              ))}
            </div>
          </section>
        ) : null
      )}
    </div>
  );
}

function SearchView({ onSelect }: { onSelect: (id: number) => void }) {
  const [q, setQ] = useState("");
  const [mode, setMode] = useState<"library" | "tmdb">("library");
  const [results, setResults] = useState<TitleItem[]>([]);
  const [tmdbResults, setTmdbResults] = useState<any[]>([]);
  const [msg, setMsg] = useState("");

  useEffect(() => {
    if (!q.trim()) {
      setResults([]);
      setTmdbResults([]);
      return;
    }
    const timer = setTimeout(() => {
      if (mode === "library") {
        apiFetch<{ results: TitleItem[] }>(`/api/search?q=${encodeURIComponent(q)}`)
          .then((d) => setResults(d.results))
          .catch(() => {});
      } else {
        apiFetch<{ results: any[] }>(`/api/requests/tmdb-search?q=${encodeURIComponent(q)}`)
          .then((d) => setTmdbResults(d.results))
          .catch(() => {});
      }
    }, 200);
    return () => clearTimeout(timer);
  }, [q, mode]);

  return (
    <div className="space-y-4">
      <div className="flex gap-3">
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Search movies, cast, or request from TMDb..."
          className="flex-1 rounded-lg border border-white/10 bg-elevated px-4 py-2.5 text-sm"
        />
        <button
          onClick={() => setMode("library")}
          className={`rounded-lg px-4 py-2 text-sm ${mode === "library" ? "bg-accent" : "bg-sheet"}`}
        >
          Library
        </button>
        <button
          onClick={() => setMode("tmdb")}
          className={`rounded-lg px-4 py-2 text-sm ${mode === "tmdb" ? "bg-accent" : "bg-sheet"}`}
        >
          Request from TMDb
        </button>
      </div>
      {msg && <p className="text-xs text-success">{msg}</p>}

      {mode === "library" ? (
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-4 lg:grid-cols-6">
          {results.map((t) => (
            <div
              key={t.tmdb_id}
              onClick={() => onSelect(t.tmdb_id)}
              className="cursor-pointer rounded-lg border border-white/10 bg-card p-2 hover:border-accent"
            >
              <div className="truncate text-sm font-medium">{t.title}</div>
              <div className="text-xs text-white/50">{t.release_date.slice(0, 4)}</div>
            </div>
          ))}
        </div>
      ) : (
        <div className="space-y-2">
          {tmdbResults.map((item) => (
            <div
              key={item.tmdb_id}
              className="flex items-center justify-between rounded-lg border border-white/10 bg-card p-4"
            >
              <div>
                <div className="font-medium">{item.title}</div>
                <div className="text-xs text-white/50">
                  {item.media_type} • {item.release_year || ""}
                </div>
              </div>
              <button
                onClick={async () => {
                  await apiFetch("/api/requests", {
                    method: "POST",
                    body: JSON.stringify(item)
                  });
                  setMsg(`Requested "${item.title}"!`);
                }}
                className="rounded-lg bg-accent px-4 py-1.5 text-xs font-semibold"
              >
                Request
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function UpcomingView() {
  const [items, setItems] = useState<TitleItem[]>([]);
  useEffect(() => {
    apiFetch<{ upcoming: TitleItem[] }>("/api/upcoming").then((d) => setItems(d.upcoming)).catch(() => {});
  }, []);

  return (
    <div className="space-y-4">
      <h2 className="font-display text-2xl font-bold">Coming Soon</h2>
      {items.map((t) => (
        <div key={t.tmdb_id} className="flex items-center justify-between rounded-lg border border-white/10 bg-card p-4">
          <div>
            <div className="font-medium">{t.title}</div>
            <div className="text-xs text-white/50">{t.release_date}</div>
          </div>
          <button
            onClick={() => apiFetch(`/api/upcoming/${t.tmdb_id}/remind`, { method: "POST" })}
            className="rounded-lg border border-white/15 px-3 py-1.5 text-xs hover:bg-elevated"
          >
            Remind Me
          </button>
        </div>
      ))}
    </div>
  );
}

function PlansView() {
  const [plans, setPlans] = useState<any[]>([]);
  const [voucher, setVoucher] = useState("");
  const [msg, setMsg] = useState("");
  useEffect(() => {
    apiFetch<{ plans: any[] }>("/api/plans").then((d) => setPlans(d.plans)).catch(() => {});
  }, []);

  return (
    <div className="space-y-6">
      <h2 className="font-display text-2xl font-bold">Plans & Vouchers</h2>
      {msg && <p className="text-sm text-success">{msg}</p>}
      <div className="grid gap-4 md:grid-cols-2">
        {plans.map((p) => (
          <div key={p.code} className="rounded-xl border border-white/10 bg-card p-6">
            <h3 className="font-display text-xl font-bold">{p.name}</h3>
            <div className="mt-2 font-display text-3xl text-accent">
              {(p.amount_minor / 100).toFixed(2)} {p.currency}
            </div>
            <p className="mt-2 text-xs text-white/60">
              {p.max_screens} screens • Up to {p.max_resolution}p • {p.allow_pc ? "PC & TV Included" : "Phone Only"}
            </p>
          </div>
        ))}
      </div>
      <div className="rounded-xl border border-white/10 bg-card p-6">
        <h3 className="font-display text-lg font-semibold">Redeem Voucher Key</h3>
        <div className="mt-3 flex gap-3">
          <input
            value={voucher}
            onChange={(e) => setVoucher(e.target.value)}
            placeholder="KX-XXXX-XXXX-XXXX"
            className="flex-1 rounded-lg border border-white/10 bg-elevated px-3 py-2 text-sm"
          />
          <button
            onClick={async () => {
              try {
                await apiFetch("/api/vouchers/redeem", {
                  method: "POST",
                  body: JSON.stringify({ code: voucher })
                });
                setMsg("Voucher redeemed!");
                setVoucher("");
              } catch (e: any) {
                setMsg(e.message);
              }
            }}
            className="rounded-lg bg-accent px-5 py-2 text-sm font-semibold"
          >
            Redeem
          </button>
        </div>
      </div>
    </div>
  );
}

function SettingsView({
  pureBlack,
  onTogglePureBlack
}: {
  pureBlack: boolean;
  onTogglePureBlack: (v: boolean) => void;
}) {
  return (
    <div className="max-w-lg space-y-6">
      <h2 className="font-display text-2xl font-bold">Settings</h2>
      <label className="flex items-center justify-between rounded-xl border border-white/10 bg-card p-4">
        <div>
          <div className="font-medium">Pure Black AMOLED Mode</div>
          <div className="text-xs text-white/60">Disable ambient glow for strict #000000</div>
        </div>
        <input
          type="checkbox"
          checked={pureBlack}
          onChange={(e) => onTogglePureBlack(e.target.checked)}
          className="h-5 w-5 accent-accent"
        />
      </label>
    </div>
  );
}

function TitleDetailView({
  tmdbId,
  onBack,
  onPlay
}: {
  tmdbId: number;
  onBack: () => void;
  onPlay: (detail: TitleDetail, file: MediaFile, streamUrl: string) => void;
}) {
  const [detail, setDetail] = useState<TitleDetail | null>(null);
  const [err, setErr] = useState("");

  useEffect(() => {
    apiFetch<TitleDetail>(`/api/titles/${tmdbId}`).then(setDetail).catch((e) => setErr(e.message));
  }, [tmdbId]);

  if (!detail) return <div className="text-white/60">{err || "Loading..."}</div>;

  async function startFile(file: MediaFile) {
    setErr("");
    try {
      const auth = await apiFetch<{ stream_url: string }>("/api/stream/authorize", {
        method: "POST",
        body: JSON.stringify({ media_file_id: file.id })
      });
      onPlay(detail!, file, `${getApiBase()}${auth.stream_url}`);
    } catch (e: any) {
      setErr(e.message);
    }
  }

  return (
    <div className="space-y-6">
      <button onClick={onBack} className="flex items-center gap-2 text-sm text-white/70 hover:text-white">
        <ArrowLeft className="h-4 w-4" /> Back
      </button>
      <div className="rounded-xl border border-white/10 bg-card p-6">
        <h2 className="font-display text-3xl font-bold">{detail.title}</h2>
        <p className="mt-2 text-sm text-white/70">{detail.overview}</p>
        {err && <p className="mt-3 text-sm text-accent">{err}</p>}
        <div className="mt-5 flex flex-wrap gap-3">
          {detail.can_stream && detail.files[0] ? (
            <button
              onClick={() => startFile(detail.files[0])}
              className="flex items-center gap-2 rounded-lg bg-accent px-5 py-2.5 text-sm font-semibold"
            >
              <Play className="h-4 w-4" /> Watch Now ({detail.files[0].quality})
            </button>
          ) : (
            <button
              disabled
              className="flex items-center gap-2 rounded-lg bg-sheet px-5 py-2.5 text-sm text-white/50"
            >
              <Lock className="h-4 w-4" /> Subscribe to Watch
            </button>
          )}
          {detail.trailer_youtube_key && (
            <a
              href={`https://www.youtube.com/watch?v=${detail.trailer_youtube_key}`}
              target="_blank"
              rel="noreferrer"
              className="rounded-lg border border-white/15 px-5 py-2.5 text-sm hover:bg-elevated"
            >
              Watch Trailer (Free)
            </a>
          )}
        </div>
      </div>
    </div>
  );
}

function DesktopPlayer({
  detail,
  initialFile,
  initialUrl,
  onClose
}: {
  detail: TitleDetail;
  initialFile: MediaFile;
  initialUrl: string;
  onClose: () => void;
}) {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const [activeFile, setActiveFile] = useState(initialFile);
  const [srcUrl, setSrcUrl] = useState(initialUrl);

  // Enable Win32 WDA_EXCLUDEFROMCAPTURE while player is open
  useEffect(() => {
    setCaptureProtection(true);
    return () => {
      setCaptureProtection(false);
    };
  }, []);

  // Keyboard shortcuts: Space (play/pause), Left/Right (+/-10s), F (fullscreen), Esc (close)
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      const v = videoRef.current;
      if (!v) return;
      if (e.code === "Space") {
        e.preventDefault();
        v.paused ? v.play() : v.pause();
      } else if (e.code === "ArrowRight") {
        v.currentTime += 10;
      } else if (e.code === "ArrowLeft") {
        v.currentTime = Math.max(0, v.currentTime - 10);
      } else if (e.key.toLowerCase() === "f") {
        document.fullscreenElement ? document.exitFullscreen() : v.requestFullscreen();
      } else if (e.code === "Escape" && !document.fullscreenElement) {
        onClose();
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  // 15s progress heartbeat
  useEffect(() => {
    const id = setInterval(() => {
      const v = videoRef.current;
      if (v && !v.paused && v.duration > 0) {
        apiFetch("/api/progress", {
          method: "POST",
          body: JSON.stringify({
            tmdb_id: detail.tmdb_id,
            position_ms: Math.floor(v.currentTime * 1000),
            duration_ms: Math.floor(v.duration * 1000),
            completed: v.currentTime / v.duration >= 0.92
          })
        }).catch(() => {});
      }
    }, 15_000);
    return () => clearInterval(id);
  }, [detail.tmdb_id]);

  // 7-min silent signed token refresh at exact currentTime
  useEffect(() => {
    const id = setInterval(async () => {
      const v = videoRef.current;
      if (!v) return;
      const pos = v.currentTime;
      const wasPlaying = !v.paused;
      try {
        const auth = await apiFetch<{ stream_url: string }>("/api/stream/authorize", {
          method: "POST",
          body: JSON.stringify({ media_file_id: activeFile.id })
        });
        setSrcUrl(`${getApiBase()}${auth.stream_url}`);
        v.currentTime = pos;
        if (wasPlaying) v.play();
      } catch {
        // ignore transient refresh errors
      }
    }, 420_000);
    return () => clearInterval(id);
  }, [activeFile.id]);

  async function switchQuality(file: MediaFile) {
    const v = videoRef.current;
    const pos = v?.currentTime || 0;
    const auth = await apiFetch<{ stream_url: string }>("/api/stream/authorize", {
      method: "POST",
      body: JSON.stringify({ media_file_id: file.id })
    });
    setActiveFile(file);
    setSrcUrl(`${getApiBase()}${auth.stream_url}`);
    if (v) {
      v.currentTime = pos;
      v.play();
    }
  }

  return (
    <div className="flex h-screen w-screen flex-col bg-black">
      <div className="flex items-center justify-between border-b border-white/10 bg-sheet px-4 py-3">
        <button onClick={onClose} className="flex items-center gap-2 text-sm text-white/80 hover:text-white">
          <ArrowLeft className="h-4 w-4" /> {detail.title}
        </button>
        <div className="flex items-center gap-2">
          {detail.files.map((f) => (
            <button
              key={f.id}
              onClick={() => switchQuality(f)}
              className={`rounded px-2.5 py-1 text-xs ${
                f.id === activeFile.id ? "bg-accent text-white" : "bg-elevated text-white/70"
              }`}
            >
              {f.quality}
            </button>
          ))}
          <button
            onClick={() => videoRef.current?.requestFullscreen()}
            className="rounded bg-elevated p-1.5 text-white/80 hover:text-white"
          >
            <Maximize className="h-4 w-4" />
          </button>
        </div>
      </div>
      <video
        ref={videoRef}
        src={srcUrl}
        controls
        autoPlay
        className="flex-1 w-full bg-black"
      />
    </div>
  );
}
