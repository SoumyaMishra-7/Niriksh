import { useRef, useState, useEffect } from "react";
type Box = {
  x: number;
  y: number;
  w: number;
  h: number;
  label: string;
  score: number;
  wrong: boolean;
};
type Frame = {
  status: string;
  visible: number;
  empty: number[];
  boxes: Box[];
  wrong: number;
  time: number;
};
export default function ShelfLab({
  token,
  site,
}: {
  token: string;
  site: string;
}) {
  const canvas = useRef<HTMLCanvasElement>(null),
    epoch = useRef(0),
    file = useRef<File | null>(null),
    start = useRef<number[]>([]);
  const [slots, setSlots] = useState(0),
    [expected, setExpected] = useState<string[]>([]),
    [labels, setLabels] = useState<string[]>([]),
    [frames, setFrames] = useState<Frame[]>([]),
    [busy, setBusy] = useState(false),
    [message, note] = useState(""),
    [rect, setRect] = useState([0, 0, 1, 1]);
  const headers = { "X-Niriksh-Store": site, Authorization: "Bearer " + token };
  useEffect(() => {
    fetch("/ops/vision/catalog", {
      headers: { "X-Niriksh-Store": site, Authorization: "Bearer " + token },
    })
      .then((r) => r.json())
      .then((c) => setLabels(c.labels ?? []))
      .catch(() => note("Cannot load catalog"));
    return () => {
      epoch.current++;
    };
  }, [token, site]);
  async function run(preview = false) {
    const f = file.current;
    if (!f) return;
    const id = ++epoch.current,
      url = URL.createObjectURL(f);
    setBusy(true);
    note("");
    setFrames([]);
    const media = f.type.startsWith("video/")
      ? document.createElement("video")
      : new Image();
    try {
      await new Promise<void>((ok, no) => {
        media.onerror = no;
        media.onload = () => ok();
        if (media instanceof HTMLVideoElement) {
          media.onloadeddata = () => ok();
          media.muted = true;
        }
        media.src = url;
      });
      if (epoch.current !== id) return;
      const el = canvas.current!,
        ctx = el.getContext("2d")!;
      const video = media instanceof HTMLVideoElement ? media : null;
      el.width = 900;
      el.height = Math.min(
        1100,
        Math.round(
          (900 * (video ? video.videoHeight : media.height)) /
            (video ? video.videoWidth : media.width),
        ),
      );
      const [x, y, w, h] = rect.map(
        (v, i) => v * (i % 2 ? el.height : el.width),
      );
      const crop = document.createElement("canvas");
      crop.width = w;
      crop.height = h;
      const count =
        preview || !video
          ? 1
          : Math.min(120, Math.max(1, Math.ceil(video.duration * 2)));
      for (let i = 0; i < count; i++) {
        if (video && i)
          await new Promise<void>((ok, no) => {
            video.onseeked = () => ok();
            video.onerror = no;
            video.currentTime = i / 2;
          });
        if (epoch.current !== id) break;
        ctx.drawImage(media, 0, 0, el.width, el.height);
        if (preview) break;
        crop.getContext("2d")!.drawImage(el, x, y, w, h, 0, 0, w, h);
        const body = await new Promise<Blob>((ok, no) =>
          crop.toBlob((b) => (b ? ok(b) : no()), "image/jpeg", 0.92),
        );
        const res = await fetch(
          "/ops/vision/frame?slots=" +
            slots +
            "&expected=" +
            encodeURIComponent(expected.join(",")),
          { method: "POST", headers, body },
        );
        if (!res.ok) throw Error("Check the crop or manager access.");
        if (epoch.current !== id) break;
        const frame: Frame = { ...(await res.json()), time: i / 2 };
        for (const b of frame.boxes) {
          ctx.lineWidth = 3;
          ctx.strokeStyle = b.wrong ? "#ff9759" : "#65ffbf";
          ctx.strokeRect(x + w * b.x, y + h * b.y, w * b.w, h * b.h);
          ctx.fillStyle = "#102e28";
          ctx.fillRect(x + w * b.x, y + h * b.y, 155, 21);
          ctx.fillStyle = "white";
          ctx.font = "14px sans-serif";
          ctx.fillText(
            b.label + " " + Math.round(b.score * 100) + "%",
            x + w * b.x + 3,
            y + h * b.y + 15,
          );
        }
        setFrames((a) => [...a, frame]);
      }
    } catch (e) {
      note(
        e instanceof Error
          ? e.message
          : "Use a browser-readable image or video.",
      );
    } finally {
      URL.revokeObjectURL(url);
      if (epoch.current === id) setBusy(false);
    }
  }
  const last = frames.at(-1);
  const changes: string[] = [];
  let stable: number | undefined;
  for (let i = 2; i < frames.length; i++) {
    const row = frames[i];
    if (
      frames
        .slice(i - 2, i + 1)
        .every((f) => f.status === "OK" && f.visible === row.visible)
    ) {
      if (stable != null && stable !== row.visible)
        changes.push(
          row.time +
            "s · " +
            (row.visible > stable ? "Return or refill" : "Removal") +
            " × " +
            Math.abs(stable - row.visible),
        );
      stable = row.visible;
    }
  }
  return (
    <details>
      <summary>Shelf lab · Image or video</summary>
      <article>
        <p>
          Choose a shelf image or the first minute of a recording. Drag a
          rectangle to select one row. Only this crop goes to the local server.
        </p>
        <input
          type="file"
          aria-label="Shelf media"
          accept="image/*,video/*"
          disabled={busy}
          onChange={(e) => {
            file.current = e.target.files?.[0] ?? null;
            setRect([0, 0, 1, 1]);
            void run(true);
          }}
        />
        <div style={{ position: "relative", marginBlock: 12 }}>
          <canvas
            ref={canvas}
            style={{
              display: "block",
              width: "100%",
              background: "#19392f",
              touchAction: "none",
            }}
            onPointerDown={(e) => {
              if (busy) return;
              const c = e.currentTarget;
              c.setPointerCapture(e.pointerId);
              start.current = [
                e.nativeEvent.offsetX / c.clientWidth,
                e.nativeEvent.offsetY / c.clientHeight,
              ];
            }}
            onPointerMove={(e) => {
              const c = e.currentTarget;
              if (!c.hasPointerCapture(e.pointerId)) return;
              const [a, b] = start.current,
                x = Math.min(
                  1,
                  Math.max(0, e.nativeEvent.offsetX / c.clientWidth),
                ),
                y = Math.min(
                  1,
                  Math.max(0, e.nativeEvent.offsetY / c.clientHeight),
                );
              if (Math.abs(x - a) > 0.05 && Math.abs(y - b) > 0.05)
                setRect([
                  Math.min(a, x),
                  Math.min(b, y),
                  Math.abs(x - a),
                  Math.abs(y - b),
                ]);
            }}
          />
          <div
            style={{
              position: "absolute",
              pointerEvents: "none",
              border: "2px dashed white",
              left: rect[0] * 100 + "%",
              top: rect[1] * 100 + "%",
              width: rect[2] * 100 + "%",
              height: rect[3] * 100 + "%",
            }}
          />
        </div>
        <p>
          Generic detection counts visible regions. YOLO was trained on photo
          tiles. For the six-product sample catalog, choose the number of equal
          slots and their expected labels. Scores are estimates.
        </p>
        <section>
          <label>
            Analysis{" "}
            <select
              aria-label="Analysis"
              disabled={busy}
              value={slots > 0 ? "fixed" : String(slots)}
              onChange={(e) => {
                setSlots(e.target.value === "fixed" ? 3 : +e.target.value);
                setFrames([]);
              }}
            >
              <option value="0">Generic regions</option>
              <option value="-1">Experimental YOLO</option>
              <option value="fixed">Fixed product slots</option>
            </select>
          </label>
          {slots > 0 && (
            <label>
              Slots{" "}
              <input
                type="number"
                min="1"
                max="20"
                value={slots}
                disabled={busy}
                onChange={(e) =>
                  setSlots(
                    Math.min(20, Math.max(1, Math.floor(+e.target.value))),
                  )
                }
              />
            </label>
          )}
          {Array.from({ length: slots }, (_, i) => (
            <select
              key={i}
              disabled={busy}
              aria-label={"Slot " + (i + 1)}
              value={expected[i] ?? ""}
              onChange={(e) => {
                const a = [...expected];
                a[i] = e.target.value;
                setExpected(a);
              }}
            >
              <option value="">Slot {i + 1} · Any</option>
              {labels.map((v) => (
                <option key={v}>{v}</option>
              ))}
            </select>
          ))}
        </section>
        <section>
          <button disabled={busy || !file.current} onClick={() => run()}>
            Analyze shelf
          </button>
          <button disabled={busy} onClick={() => setRect([0, 0, 1, 1])}>
            Full frame
          </button>
          {busy && (
            <button
              onClick={() => {
                epoch.current++;
                setBusy(false);
              }}
            >
              Stop
            </button>
          )}
          {last && (
            <button
              onClick={() => {
                const a = document.createElement("a");
                a.href = URL.createObjectURL(
                  new Blob([JSON.stringify({ frames, changes })], {
                    type: "application/json",
                  }),
                );
                a.download = "shelf-report.json";
                a.click();
                setTimeout(() => URL.revokeObjectURL(a.href), 1000);
              }}
            >
              Download report
            </button>
          )}
        </section>
        {message && <p role="alert">{message}</p>}
        {last && (
          <>
            <p>
              {last.status} · Visible {frames[0].visible} → {last.visible} ·
              Empty slots {last.empty.join(", ") || "—"} · Misplaced{" "}
              {last.wrong}
            </p>
            {changes.map((m) => (
              <p key={m}>{m}</p>
            ))}
          </>
        )}
      </article>
    </details>
  );
}
