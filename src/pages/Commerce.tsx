import { useState } from "react";
export default function Commerce({
  site,
  token,
}: {
  site: string;
  token: string;
}) {
  const [batch, change] = useState(""),
    [kind, select] = useState("pos/receipts"),
    [response, show] = useState(""),
    [busy, loading] = useState(false);
  async function send() {
    loading(true);
    show("");
    try {
      const res = await fetch("/ops/" + kind, {
        headers: {
          "Content-Type": "application/json",
          "X-Niriksh-Store": site,
          Authorization: "Bearer " + token,
        },
        method: kind === "erp/orders" ? "GET" : "POST",
        body:
          kind === "erp/orders" ? undefined : JSON.stringify(JSON.parse(batch)),
      });
      const data = await res.json();
      if (!res.ok)
        throw Error(
          typeof data.detail === "string"
            ? data.detail
            : "Check dates, types and SKU names.",
        );
      show(JSON.stringify(data, null, 2));
    } catch (e) {
      show(e instanceof Error ? e.message : "Sync unavailable");
    } finally {
      loading(false);
    }
  }
  return (
    <details className="decisions">
      <summary>POS & ERP · {site}</summary>
      <p>
        Load live SKU history first. Import anonymized receipts before closing
        the next business day. Discrepancies can include deliveries and returns.
      </p>
      <section>
        {[
          ["pos/receipts", "Import receipts"],
          ["erp/close", "Reconcile day"],
          ["erp/orders", "Order suggestions"],
        ].map(([k, v]) => (
          <button
            key={k}
            disabled={busy}
            aria-pressed={k === kind}
            onClick={() => {
              select(k);
              show("");
              change("");
            }}
          >
            {v}
          </button>
        ))}
      </section>
      {kind !== "erp/orders" && (
        <textarea
          aria-label="Commerce JSON"
          placeholder={
            kind === "pos/receipts"
              ? '[{"reference":"R1","day":"YYYY-MM-DD","units":{"Tea":3}}]'
              : '{"day":"YYYY-MM-DD","stock":{"Tea":{"on_hand":9,"inbound":2}},"traffic":[22,18,42]}'
          }
          value={batch}
          onChange={(e) => change(e.target.value)}
        />
      )}
      <button
        disabled={busy}
        onClick={() => {
          if (
            kind !== "erp/close" ||
            confirm("Close this day? Closed sales cannot be overwritten.")
          )
            void send();
        }}
      >
        {kind === "erp/orders" ? "Review orders" : "Submit to store"}
      </button>
      {response && (
        <pre style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>
          {response}
        </pre>
      )}
    </details>
  );
}
