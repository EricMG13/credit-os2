import { useEffect, useState } from "react";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import {
  approveMcpServer,
  Iq1bError,
  listMcpServers,
  removeMcpServer,
  type IqLabel,
  type McpServer,
} from "./iq1bApi";

const LABEL_CLS = "flex flex-col gap-1 text-caption text-text-small-strong";
const HEAD_ROW = "border-b border-[var(--cs-border)] text-caption text-text-small-strong";
const FIELD =
  "min-h-9 rounded-[var(--cs-radius-control)] border border-[var(--cs-border-control)] " +
  "bg-[var(--cs-surface)] px-3 py-1.5 text-small text-[var(--cs-ink)] " +
  "placeholder:text-[var(--cs-ink-muted)] focus:border-[var(--cs-accent)] focus:outline-none";

function featureOff(error: unknown): boolean {
  return error instanceof Iq1bError && error.status === 409 && error.error === "feature_off";
}

export function McpServers({ readOnly = false }: { readOnly?: boolean }) {
  const [nonce, setNonce] = useState(0);
  const [servers, setServers] = useState<McpServer[] | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [label, setLabel] = useState<IqLabel>("public");
  const [adding, setAdding] = useState(false);
  const [reasons, setReasons] = useState<Partial<Record<number, string>>>({});
  const [submittingIds, setSubmittingIds] = useState<ReadonlySet<number>>(() => new Set<number>());
  const [actionError, setActionError] = useState<string | null>(null);

  useEffect(() => {
    if (readOnly) return;
    const controller = new AbortController();
    void listMcpServers(controller.signal).then(
      (r) => {
        if (controller.signal.aborted) return;
        const valid = Array.isArray(r.servers);
        setServers(valid ? r.servers : null);
        setLoadError(!valid);
      },
      (err: unknown) => {
        if (controller.signal.aborted) return;
        setLoadError(!featureOff(err) && !(err instanceof Iq1bError && err.status === 404));
        setServers(null);
      },
    );
    return () => {
      controller.abort();
    };
  }, [nonce, readOnly]);

  async function runAction(fallback: string, task: () => Promise<void>) {
    setActionError(null);
    try {
      await task();
    } catch (error: unknown) {
      if (!(error instanceof Iq1bError)) {
        console.warn(fallback, error);
        setActionError(fallback);
        return;
      }
      if (featureOff(error) || error.error === "iq_unavailable" || error.status === 403) {
        setServers(null);
        setLoadError(!featureOff(error));
        return;
      }
      setActionError(error.message);
      if (error.error === "revision_conflict" || error.status === 404) setNonce((n) => n + 1);
    }
  }

  async function handleApprove() {
    const [n, u] = [name.trim(), url.trim()];
    if (!n || !u || adding) return;
    setAdding(true);
    await runAction("Could not approve the MCP server.", async () => {
      const created = await approveMcpServer({ name: n, url: u, label });
      setServers((prev) => (prev ? [...prev, created] : [created]));
      setName("");
      setUrl("");
      setLabel("public");
    });
    setAdding(false);
  }

  async function handleRemove(row: McpServer) {
    const reason = (reasons[row.id] ?? "").trim();
    if (!reason || submittingIds.has(row.id)) return;
    setSubmittingIds((prev) => new Set(prev).add(row.id));
    await runAction("Could not remove the MCP server.", async () => {
      await removeMcpServer(row.id, { rev: row.rev, reason });
      setServers((prev) => (prev ? prev.filter((item) => item.id !== row.id) : null));
      setReasons((prev) => ({ ...prev, [row.id]: "" }));
    });
    setSubmittingIds((prev) => new Set([...prev].filter((item) => item !== row.id)));
  }

  if (!readOnly && loadError)
    return (
      <p role="alert" className="text-small text-[var(--color-error-text)]">
        Could not load MCP servers.
      </p>
    );
  if (readOnly || servers === null) return null;

  const textInputs = [
    ["Name", name, "filings", "text", "w-40", setName],
    ["URL", url, "https://mcp.example.org/v1", "url", "w-64", setUrl],
  ] as const;

  return (
    <section aria-labelledby="iq-mcp-title" className="cs-ops-card flex flex-col gap-4">
      <h2 id="iq-mcp-title" className="text-h4 font-semibold text-[var(--cs-ink)]">
        MCP servers
      </h2>
      {actionError !== null && (
        <p role="alert" className="text-small text-[var(--color-error-text)]">
          {actionError}
        </p>
      )}
      <form
        className="flex flex-wrap items-end gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          void handleApprove();
        }}
      >
        {textInputs.map(([labelText, val, ph, kind, w, setVal]) => (
          <label key={labelText} className={LABEL_CLS}>
            {labelText}
            <input
              type={kind}
              value={val}
              placeholder={ph}
              onChange={(e) => {
                setVal(e.target.value);
              }}
              className={`${FIELD} ${w}`}
            />
          </label>
        ))}
        <label className={LABEL_CLS}>
          Label
          <select
            value={label}
            onChange={(e) => {
              setLabel(e.target.value === "private" ? "private" : "public");
            }}
            className={`${FIELD} w-28`}
          >
            <option value="public">Public</option>
            <option value="private">Private</option>
          </select>
        </label>
        <Button type="submit" size="sm" isDisabled={adding || !name.trim() || !url.trim()}>
          Approve server
        </Button>
      </form>
      {servers.length === 0 ? (
        <p className="text-body text-[var(--cs-ink-secondary)]">No approved MCP servers.</p>
      ) : (
        <div className="overflow-x-auto">
          <table aria-labelledby="iq-mcp-title" className="w-full text-left text-small">
            <thead>
              <tr className={HEAD_ROW}>
                {["Name", "Host", "URL", "Label", "Action"].map((c) => (
                  <th key={c} scope="col" className="px-3 py-2 font-medium first:pl-0 last:pr-0">
                    {c}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--cs-border)]">
              {servers.map((row) => {
                const reason = reasons[row.id] ?? "";
                const priv = row.label === "private";
                return (
                  <tr key={row.id} className="align-middle">
                    <td className="py-2.5 pr-3 font-medium text-[var(--cs-ink)]">{row.name}</td>
                    <td className="px-3 py-2.5 text-text-small-strong">{row.host}</td>
                    <td className="px-3 py-2.5 wrap-anywhere text-text-small-strong">{row.url}</td>
                    <td className="px-3 py-2.5">
                      <Badge size="sm" color={priv ? "warning" : "gray"}>
                        {priv ? "Private" : "Public"}
                      </Badge>
                    </td>
                    <td className="py-2.5 pl-3">
                      <div className="flex flex-wrap items-center gap-2">
                        <input
                          value={reason}
                          aria-label={`Reason to remove ${row.name}`}
                          placeholder="Reason to remove"
                          onChange={(e) => {
                            setReasons((p) => ({ ...p, [row.id]: e.target.value }));
                          }}
                          className={`${FIELD} w-48`}
                        />
                        <Button
                          type="button"
                          size="sm"
                          color="secondary"
                          isDisabled={!reason.trim() || submittingIds.has(row.id)}
                          onPress={() => {
                            void handleRemove(row);
                          }}
                        >
                          Remove
                        </Button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
