import { useEffect, useState } from "react";
import "./decisions.css";
type Day = {
  day: string;
  units: number;
  festival: string | null;
  confidence: number;
  drivers: Record<string, number>;
};
type Product = {
  sku: string;
  shelf: string;
  days: Day[];
  impact: number;
  order: number;
  empty: string | null;
  shortfall: number;
  rationale: string;
  method: string;
  mae: number;
  baseline_mae: number;
  ridge_mae: number;
  holdout: number;
};
type Score = { n: number; mae: number | null; wape: number | null };
type Plan = {
  revision: number;
  settings: { products: { sku: string; on_hand: number; inbound: number }[] };
  through: string;
  samples: number;
  trained_at: number;
  stale: boolean;
  products: Product[];
  roster: {
    day: string;
    shift: string;
    customers: number;
    needed: number;
    staff: string[];
    gap: number;
    confidence: number;
  }[];
  actuals: Record<string, Score>;
  monitor: { source: string; n: number; mae: number | null }[];
  versions: { revision: number; through: string; samples: number }[];
};
const template = {
  settings: {
    products: [
      {
        sku: "Tea",
        shelf: "shelf-a3",
        on_hand: 0,
        inbound: 0,
        margin: 18,
        lead_days: 2,
        capacity: 120,
        pack: 6,
        service_level: 0.9,
      },
    ],
    workers: [
      {
        name: "Staff 1",
        shifts: ["Morning", "Afternoon"],
        max_days: 5,
        unavailable: [],
      },
    ],
    festivals: {},
    customers_per_worker: 30,
    basket_margin: 50,
  },
  days: [],
};
const pretty = (value: unknown) => JSON.stringify(value, null, 2);
function next(day: string) {
  const d = new Date(day + "T00:00:00Z");
  d.setUTCDate(d.getUTCDate() + 1);
  return d.toISOString().slice(0, 10);
}
function editor(plan: Plan) {
  return pretty(
    plan.revision
      ? { settings: plan.settings, revision: plan.revision, days: [] }
      : template,
  );
}
function message(e: unknown) {
  return e instanceof Error ? e.message : "Cannot load prediction engine";
}
export default function Decisions({
  mode,
  token,
  site,
}: {
  mode: string;
  token: string;
  site: string;
}) {
  const [plan, setPlan] = useState<Plan>(),
    [draft, setDraft] = useState(""),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [index, pick] = useState(0);
  const url = "/ops/" + mode;
  useEffect(() => {
    let active = true;
    function load(initial = false) {
      void fetch(url + "/plan", {
        headers: { "X-Niriksh-Store": site, Authorization: "Bearer " + token },
      })
        .then(async (r) => {
          if (!r.ok) throw Error("Manager access required");
          const p: Plan = await r.json();
          if (active) {
            setPlan((old) => (old && old.revision > p.revision ? old : p));
            if (initial) setDraft(editor(p));
          }
        })
        .catch((e) => {
          if (active) setError(message(e));
        });
    }
    load(true);
    const timer = setInterval(() => load(), 15000);
    return () => {
      clearInterval(timer);
      active = false;
    };
  }, [url, token, site]);
  async function submit(sample = false, simulatedDay = false, batch?: unknown) {
    setBusy(true);
    setError("");
    try {
      const res = await fetch(url + (sample ? "/sample" : "/plan"), {
        method: "POST",
        headers: {
          "X-Niriksh-Store": site,
          Authorization: "Bearer " + token,
          "Content-Type": "application/json",
        },
        body: sample
          ? undefined
          : simulatedDay && plan
            ? JSON.stringify({
                revision: plan.revision,
                days: [
                  {
                    day: next(plan.through),
                    sales: Object.fromEntries(
                      plan.settings.products.map((p, i) => [
                        p.sku,
                        i ? 15 : 24,
                      ]),
                    ),
                    traffic: [24, 37, 55],
                  },
                ],
              })
            : JSON.stringify(batch ?? JSON.parse(draft)),
      });
      const p = await res.json();
      if (!res.ok)
        throw Error(
          Array.isArray(p.detail)
            ? p.detail
                .map(
                  (x: { loc: string[]; msg: string }) =>
                    x.loc.join(".") + " " + x.msg,
                )
                .join(" / ")
            : p.detail,
        );
      setPlan(p);
      setDraft(editor(p));
      pick(0);
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }
  const selected = plan?.products?.[index];
  const [shift, setShift] = useState(0);
  function addDay() {
    if (!plan?.revision) return;
    try {
      const body = JSON.parse(draft);
      const day = next(body.days.at(-1)?.day ?? plan.through);
      body.days.push({
        day,
        sales: Object.fromEntries(
          plan.settings.products.map((p) => [p.sku, null]),
        ),
        traffic: [null, null, null],
      });
      setDraft(pretty(body));
    } catch (e) {
      setError(message(e));
    }
  }
  return (
    <div className="decisions">
      <section>
        <h2>Demand & staffing</h2>
        <small>{mode === "practice" ? "Practice data" : "Store history"}</small>
      </section>
      {plan && !plan.revision && (
        <article>
          <h3>Train a seven-day forecast</h3>
          <p>
            Import at least 28 consecutive closed days of sales and customer
            counts. Include event dates and available staff in settings.
          </p>
          {mode === "practice" && (
            <button disabled={busy} onClick={() => submit(true)}>
              Train on 540 simulated days
            </button>
          )}
        </article>
      )}
      {plan && selected && (
        <>
          <p>
            Model v{plan.revision} · {plan.samples} days through {plan.through}{" "}
            · {new Date(plan.trained_at * 1000).toLocaleString()}
          </p>
          {mode === "practice" && (
            <button
              disabled={busy || draft !== editor(plan)}
              onClick={() => submit(false, true)}
            >
              Simulate next close & retrain
            </button>
          )}
          <details key={plan.revision}>
            <summary>Close sales day · {next(plan.through)}</summary>
            <form
              className="daily"
              onSubmit={(event) => {
                event.preventDefault();
                const form = new FormData(event.currentTarget);
                const read = (name: string) => Number(form.get(name));
                const products = plan.settings.products.map((p, i) => ({
                  ...p,
                  on_hand: read("stock" + i),
                  inbound: read("incoming" + i),
                }));
                const sales = Object.fromEntries(
                  products.map((p, i) => [p.sku, read("sold" + i)]),
                );
                if (
                  confirm(
                    "Save this closed day? Recorded sales and traffic cannot be overwritten.",
                  )
                )
                  void submit(false, false, {
                    revision: plan.revision,
                    settings: { ...plan.settings, products },
                    days: [
                      {
                        day: next(plan.through),
                        sales,
                        traffic: [0, 1, 2].map((i) => read("traffic" + i)),
                      },
                    ],
                  });
              }}
            >
              {plan.settings.products.map((p, i) => (
                <fieldset key={p.sku}>
                  <legend>{p.sku}</legend>
                  <label>
                    Units sold
                    <input name={"sold" + i} type="number" min="0" required />
                  </label>
                  <label>
                    Closing stock
                    <input name={"stock" + i} type="number" min="0" required />
                  </label>
                  <label>
                    Inbound
                    <input
                      name={"incoming" + i}
                      type="number"
                      min="0"
                      defaultValue={p.inbound}
                      required
                    />
                  </label>
                </fieldset>
              ))}
              <fieldset>
                <legend>Customer counts</legend>
                {["Morning", "Afternoon", "Evening"].map((s, i) => (
                  <label key={s}>
                    {s}
                    <input
                      name={"traffic" + i}
                      type="number"
                      min="0"
                      required
                    />
                  </label>
                ))}
              </fieldset>
              <button disabled={busy || draft !== editor(plan)}>
                Save day & retrain
              </button>
              {draft !== editor(plan) && (
                <p>Save or discard import edits before closing a day.</p>
              )}
            </form>
          </details>
          {plan.stale && (
            <p role="alert">
              History is behind. Add missing days before acting on this plan.
            </p>
          )}
          <section>
            {plan.products.map((p, i) => (
              <button
                key={p.sku}
                aria-pressed={i === index}
                onClick={() => pick(i)}
              >
                {p.sku} · ₹{p.impact} at risk
              </button>
            ))}
          </section>
          <article className="forecast">
            <small>
              {selected.shelf} · {selected.method}
            </small>
            <h3>
              {selected.order
                ? "Order " + selected.order + " units"
                : "No pack to order"}{" "}
              ·{" "}
              {selected.empty
                ? "Stock-out by " + selected.empty
                : "Stock covers the week"}
            </h3>
            <p>{selected.rationale}</p>
            {selected.shortfall > 0 && (
              <p role="alert">
                {selected.shortfall} units still uncovered. Check pack size and
                storage capacity.
              </p>
            )}
            <div className="bars">
              {selected.days.map((d) => (
                <div key={d.day}>
                  <b>{d.units}</b>
                  <i
                    className={d.festival ? "festival" : ""}
                    style={{
                      height: Math.max(
                        1,
                        (90 * d.units) /
                          Math.max(1, ...selected.days.map((x) => x.units)),
                      ),
                    }}
                  />
                  {d.day.slice(5)}
                  <span>{d.confidence}/100</span>
                </div>
              ))}
            </div>
            <p>
              Daily units · Reliability score below each date. Gold marks a
              festival.
            </p>
            <details>
              <summary>Why these predictions?</summary>
              <p>
                Score uses history length, holdout error and festival examples.
                It is not a probability. Contributions are in units, rounded and
                floored at zero after summing.
              </p>
              {selected.days.map((d) => (
                <p key={d.day}>
                  <b>
                    {d.day} {d.festival}
                  </b>
                  <br />
                  {Object.entries(d.drivers)
                    .map(([k, v]) => k + " " + (v > 0 ? "+" : "") + v)
                    .join(" · ")}
                </p>
              ))}
            </details>
          </article>
          <h3>Staff coverage</h3>
          <section>
            {selected.days.map((d, i) => (
              <button
                key={d.day}
                aria-pressed={shift === i}
                onClick={() => setShift(i)}
              >
                {d.day.slice(5)}
              </button>
            ))}
          </section>
          <div className="metrics">
            {plan.roster.slice(shift * 3, shift * 3 + 3).map((r) => (
              <article key={r.shift}>
                <small>
                  {r.shift} · {r.confidence}/100
                </small>
                <h3>{r.staff.join(", ") || "No assignment"}</h3>
                {r.customers} expected · {r.needed} needed
                {r.gap > 0 && <p role="alert">Unfilled positions · {r.gap}</p>}
              </article>
            ))}
          </div>
          <details>
            <summary>Forecast errors & training history</summary>
            <p>
              Last {selected.holdout} held-out days for {selected.sku} · Average
              absolute error in units. Ridge {selected.ridge_mae} · Weekly{" "}
              {selected.baseline_mae}
            </p>
            {Object.entries(plan.actuals).map(([k, v]) => (
              <p key={k}>
                {k} · {v.n} matched forecasts · MAE {v.mae ?? "pending"} · WAPE{" "}
                {v.wape == null ? "unavailable" : v.wape + "%"}
              </p>
            ))}
            {plan.versions.map((v) => (
              <p key={v.revision}>
                v{v.revision} · {v.samples} days through {v.through}
              </p>
            ))}
          </details>
        </>
      )}
      {plan && plan.monitor.length > 0 && (
        <details>
          <summary>Five-minute forecast errors</summary>
          {plan.monitor.map((m) => (
            <p key={m.source}>
              {m.source} · {m.n} matched · MAE {m.mae ?? "pending"}{" "}
              {m.source.startsWith("queue/") ? "people" : "percentage points"}
            </p>
          ))}
        </details>
      )}
      {plan && (
        <details>
          <summary>Import sales, edit festivals & staff</summary>
          <p>
            Use the JSON template or upload a batch. Enter daily units by SKU
            and traffic for morning, afternoon and evening. Use YYYY-MM-DD for
            festival dates and days off. Update on-hand stock when closing a
            day. Closed sales are locked.
          </p>
          <input
            aria-label="Import JSON"
            type="file"
            accept=".json"
            onChange={async (e) => {
              const file = e.target.files?.[0];
              if (file) setDraft(await file.text());
            }}
          />
          <textarea
            aria-label="Planning JSON"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
          />
          <section>
            {!!plan.revision && (
              <button disabled={busy} onClick={addDay}>
                Add next day
              </button>
            )}
            <button disabled={busy} onClick={() => submit()}>
              Save & retrain
            </button>
            <button
              onClick={() => {
                setDraft(editor(plan));
                setError("");
              }}
            >
              Discard edits
            </button>
          </section>
        </details>
      )}
      {error && <p role="alert">{error}</p>}
    </div>
  );
}
