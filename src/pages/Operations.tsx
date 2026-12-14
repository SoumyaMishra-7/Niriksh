import Commerce from "./Commerce";
import ShelfLab from "./ShelfLab";
import { useEffect, useState } from "react";
import "./operations.css";
import Decisions from "./Decisions";
type Reading = {
  movement?: number;
  drift?: boolean;
  visits: number;
  engaged: number;
  p90_dwell: number;
  transitions: Record<string, number>;
  warmup: boolean;
  wait_estimate: number | null;
  extra_counters: number | null;
  p90_wait_seconds: number;
  longest_wait_seconds: number;
  unconfirmed_exits: number;
  source: string;
  kind: string;
  camera: string;
  at: number;
  availability_percent: number;
  visible_items: number;
  misplaced: number;
  eta: number | null;
  current_length: number;
  forecast: number;
  average_wait_seconds: number;
  arrival_rate: number;
  service_rate: number;
  entries: number;
  exits: number;
  occupancy: number;
  grid: number[][];
  average_dwell_seconds: number;
  status: string;
  uncertain?: boolean;
  reliability?: number;
};
type Job = {
  priority: string;
  impact: number;
  reason: string;
  id: string;
  title: string;
  source: string;
  status: string;
  owner: string;
};
type Snapshot = {
  readings: Reading[];
  jobs: Job[];
  role: string;
  reports: { days: number; raised: number; verified: number }[];
};
function Metric({ r }: { r: Reading }) {
  const max = Math.max(1, ...(r.grid ?? []).flat());
  return (
    <article>
      <small>{r.source.replace("/", " · ")}</small>
      {r.kind === "shelf" && (
        <>
          <strong>{r.availability_percent}% full</strong>
          <progress value={r.availability_percent} max={100} />
          <p>
            {r.visible_items} visible · {r.misplaced} misplaced
          </p>
          {r.movement ? (
            <p>
              {r.movement < 0 ? "Removed" : "Added"} · {Math.abs(r.movement)}
            </p>
          ) : null}
          {r.drift && (
            <p role="alert">
              Detection confidence dropped. Review the camera and model.
            </p>
          )}
          {r.uncertain
            ? "Review visibility"
            : r.eta != null
              ? "Estimated empty in " + r.eta + " min"
              : "Collecting depletion history"}
        </>
      )}
      {r.kind === "queue" && (
        <>
          <strong>{r.current_length} waiting</strong>
          <p>
            {r.warmup
              ? "Learning service rate…"
              : "5 min forecast · " + r.forecast + " people"}
          </p>
          <p>
            Longest active wait {r.longest_wait_seconds}s · P90 served{" "}
            {r.p90_wait_seconds}s · {r.unconfirmed_exits} unconfirmed exits
          </p>
          <p>
            {r.wait_estimate == null
              ? "No observed service"
              : r.wait_estimate + " min estimated wait"}{" "}
            {r.extra_counters ? " · Add " + r.extra_counters + " counters" : ""}
          </p>
          {r.arrival_rate} in / {r.service_rate} served per min ·{" "}
          {r.average_wait_seconds}s mean wait
        </>
      )}
      {r.reliability != null && <p>Signal quality {r.reliability}/100</p>}
      {r.kind === "footfall" && (
        <>
          <strong>{r.entries} entries</strong>
          <p>{r.exits} exits this session</p>
        </>
      )}
      {r.kind === "camera" && <strong>{r.status.replace("_", " ")}</strong>}
      {r.kind === "zone" && (
        <>
          <strong>{r.occupancy} in zone</strong>
          <p>
            {r.visits} visits · {r.engaged} over 15s · P90 dwell {r.p90_dwell}s
          </p>
          {Object.entries(r.transitions ?? {}).map(([z, n]) => (
            <p key={z}>
              To {z} · {n}
            </p>
          ))}
          <p>{r.average_dwell_seconds}s mean dwell · Camera heatmap</p>
          {r.grid.map((row, i) => (
            <div className="heat" key={i}>
              {row.map((v, j) => (
                <i key={j} style={{ opacity: 0.09 + (0.91 * v) / max }} />
              ))}
            </div>
          ))}
        </>
      )}
      <footer>
        {r.camera} · {new Date(r.at * 1000).toLocaleTimeString()}{" "}
        {Date.now() / 1000 - r.at > 20 ? " · Last reported" : ""}
      </footer>
    </article>
  );
}
export default function Operations() {
  const [site, selectSite] = useState("store-hyd");
  const [sites, setSites] = useState<
    { id: string; open: number; last: number | null; through: string | null }[]
  >([]);
  const [mode, setMode] = useState("practice"),
    [data, setData] = useState<Snapshot>(),
    [error, setError] = useState(""),
    [warning, setWarning] = useState(""),
    [key, setKey] = useState(""),
    [name, setName] = useState(""),
    [rev, refresh] = useState(0),
    [busy, setBusy] = useState(false);
  useEffect(() => {
    let active = true;
    async function load() {
      try {
        const res = await fetch("/ops/" + mode, {
          headers: { "X-Niriksh-Store": site, Authorization: "Bearer " + key },
        });
        if (!res.ok) throw Error((await res.json()).detail);
        const value = await res.json();
        if (active) {
          setData(value);
          setError("");
        }
      } catch (e) {
        if (active) {
          setError(e instanceof Error ? e.message : "Server unavailable");
          setData(undefined);
        }
      }
    }
    void load();
    const timer = setInterval(load, 2000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [mode, key, rev, site]);
  useEffect(() => {
    if (!data?.role || data.role === "staff") return;
    let active = true;
    const load = () =>
      fetch("/ops/network/overview", {
        headers: { Authorization: "Bearer " + key },
      })
        .then((r) => (r.ok ? r.json() : []))
        .then((v) => {
          if (active) setSites(v);
        })
        .catch(() => {});
    void load();
    const timer = setInterval(load, 15000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [key, data?.role]);
  async function send(path: string, action?: string) {
    setBusy(true);
    setWarning("");
    try {
      const res = await fetch("/ops/" + mode + "/" + path, {
        method: "POST",
        headers: {
          "X-Niriksh-Store": site,
          Authorization: "Bearer " + key,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ action, owner: name }),
      });
      if (!res.ok) throw Error((await res.json()).detail);
      refresh((x) => x + 1);
    } catch (e) {
      setWarning(e instanceof Error ? e.message : "Please retry");
    } finally {
      setBusy(false);
    }
  }
  const manager = data && data.role !== "staff";
  const open = data?.jobs.filter((j) => j.status !== "verified") ?? [];
  return (
    <div className="ops">
      <main>
        <header>
          <b>
            Niriksh <span>/ Operations</span>
          </b>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              setData(undefined);
              setKey(String(new FormData(e.currentTarget).get("token")));
              e.currentTarget.reset();
            }}
          >
            <input
              aria-label="Access key"
              type="password"
              name="token"
              placeholder="Store access key"
            />
            <button>Connect</button>
          </form>
        </header>
        {manager && sites.length > 1 && (
          <details open>
            <summary>Store network · Live tasks</summary>
            <section>
              {sites.map((s) => (
                <button
                  key={s.id}
                  disabled={busy}
                  aria-pressed={s.id === site}
                  onClick={() => {
                    selectSite(s.id);
                    setData(undefined);
                    setName("");
                    setWarning("");
                  }}
                >
                  {s.id} · {s.open} open ·{" "}
                  {s.last
                    ? new Date(s.last * 1000).toLocaleTimeString()
                    : "No readings"}
                </button>
              ))}
            </section>
          </details>
        )}
        <nav>
          {["practice", "live"].map((m) => (
            <button
              disabled={busy}
              key={m}
              aria-pressed={m === mode}
              onClick={() => {
                setData(undefined);
                setMode(m);
                setWarning("");
                refresh((x) => x + 1);
              }}
            >
              {m === "practice" ? "Practice" : "Video & cameras"}
            </button>
          ))}
        </nav>
        <h1>{mode === "practice" ? "Practice store" : "Store readings"}</h1>
        <p>
          {mode === "practice"
            ? "Simulated observations · Separate from device data"
            : "Latest local observations · Includes file replays"}{" "}
          {data && " · " + data.role}
        </p>
        {(error || warning) && <p role="alert">{error || warning}</p>}
        {mode === "practice" && manager && (
          <section>
            {[
              ["start", "Start scenario"],
              ["low", "Low stock & rush"],
              ["misplace", "Wrong product"],
              ["restore", "Refill & clear queue"],
            ].map(([step, label]) => (
              <button
                key={step}
                disabled={busy}
                onClick={() => {
                  if (
                    step !== "start" ||
                    !data.jobs.length ||
                    confirm("Restart practice and clear practice tasks?")
                  )
                    void send("run/" + step);
                }}
              >
                {label}
              </button>
            ))}
          </section>
        )}
        {data && (
          <>
            {manager && (
              <ShelfLab key={site + mode + key} token={key} site={site} />
            )}
            {manager && mode === "live" && (
              <Commerce key={site + key} token={key} site={site} />
            )}
            {!data.readings.length && (
              <article>
                {mode === "practice"
                  ? "Start a scenario, assign a task, accept it and mark it complete. Send a new observation to verify the outcome."
                  : "Waiting for a local video or camera. Start an edge worker to see observations here."}
              </article>
            )}
            <div className="metrics">
              {data.readings.map((r) => (
                <Metric key={r.source} r={r} />
              ))}
            </div>
            {manager && (
              <Decisions
                site={site}
                key={site + mode + ":" + key}
                mode={mode}
                token={key}
              />
            )}
            <h2 aria-live="polite">Tasks · {open.length} active</h2>
            {manager && (
              <input
                aria-label="Assign to"
                placeholder="Staff member for assignment"
                maxLength={60}
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            )}
            {!open.length && <p>No active tasks</p>}
            {open.map((j) => (
              <article className="task" key={j.id}>
                <div>
                  <small>
                    {j.source} · {j.status}
                  </small>
                  <h3>
                    {j.title} · {j.priority}
                  </h3>
                  <p>
                    {j.reason}{" "}
                    {j.impact > 0 && " · ₹" + j.impact + " estimated exposure"}
                  </p>
                  {j.owner || "Unassigned"}
                  {j.status === "checking" &&
                    " · Waiting for a fresh observation"}
                </div>
                <section>
                  {manager &&
                    ["open", "assigned", "reopened"].includes(j.status) && (
                      <button
                        disabled={busy || !name.trim()}
                        onClick={() => send("jobs/" + j.id, "assign")}
                      >
                        Assign
                      </button>
                    )}
                  {["assigned", "reopened", "working"].includes(j.status) && (
                    <button
                      disabled={busy}
                      onClick={() =>
                        send(
                          "jobs/" + j.id,
                          j.status === "working" ? "complete" : "accept",
                        )
                      }
                    >
                      {j.status === "working" ? "Mark complete" : "Accept"}
                    </button>
                  )}
                </section>
              </article>
            ))}
            <h2>Shift reports</h2>
            <div className="metrics">
              {data.reports.map((r) => (
                <article key={r.days}>
                  <small>Last {r.days * 24} hours</small>
                  <h3>
                    {r.raised} raised · {r.verified} verified
                  </h3>
                </article>
              ))}
            </div>
            <details>
              <summary>Verified tasks</summary>
              {data.jobs
                .filter((j) => j.status === "verified")
                .map((j) => (
                  <p key={j.id}>
                    {j.title} · {j.source} · {j.owner}
                  </p>
                ))}
            </details>
          </>
        )}
      </main>
    </div>
  );
}
