import { useId, useLayoutEffect, useRef, useState } from "react";
import { Button } from "@/components/base/buttons/button";
import { RequestError } from "../../connected/api";
import {
  DistributionError,
  notesApi,
  type ComponentRights,
  type DeliveryReceipt,
  type ExportHtmlReply,
  type Note,
  type WithheldDelivery,
} from "../../connected/api/notesApi";
import { formatUtcTimestamp, TraceValue } from "../PrePublishInspector";
import { sha256Utf8Hex } from "./sha256Utf8Hex";

const RIGHTS = [
  ["display", "Display"],
  ["process", "Process"],
  ["quote", "Quote"],
  ["redistribute", "Redistribute"],
  ["export", "Export"],
] as const;
const DEFINITIVE_REFUSALS = new Set([400, 401, 403, 404, 409, 422]);
const REASONS = new Map([
  ["authority_revoked", "Source access has been revoked."],
  ["authority_unavailable", "Source access could not be verified."],
  ["edition_not_live", "This edition is no longer live."],
  ["private_entitlement_missing", "The recipient lacks access to private sources."],
  ["private_mnpi_restriction", "Private or MNPI material cannot be distributed offline."],
  ["recipient_not_in_audience", "The recipient is outside the intended audience."],
  ["source_access_revoked", "Access to a source has been revoked."],
  ["source_licence_no_export", "A source licence does not allow offline export."],
  ["source_licence_no_process", "A source licence does not allow processing."],
  ["source_licence_no_quote", "A source licence does not allow quoting."],
  ["source_licence_no_redistribute", "A source licence does not allow redistribution."],
  ["source_seal_unavailable", "A source record could not be verified."],
  ["unknown_source_licence", "Source permissions could not be confirmed."],
]);

function reasonText(reason: string) {
  return REASONS.get(reason) ?? "Source permissions restrict this action.";
}

function exportExplanation(rights: ComponentRights) {
  const reasons = rights.components
    .filter((component) => !component.export)
    .flatMap((component) => component.reasons.map(reasonText));
  return [...new Set(reasons)].join(" ") || "Source permissions restrict offline export.";
}

function isRetryable(error: unknown) {
  return (
    error instanceof TypeError ||
    (error instanceof RequestError && error.status >= 500 && error.status < 600)
  );
}

function requestFailure(error: unknown, fallback: string) {
  if (error instanceof RequestError) {
    if (error.status === 409) return "This edition has changed. Reopen it to refresh its status.";
    if (error.status === 401 || error.status === 422) {
      return "This action could not be completed. Reopen the edition to check its status.";
    }
  }
  return isRetryable(error) ? `${fallback} Try again.` : fallback;
}

function RightsMatrix({ rights }: { rights: ComponentRights }) {
  return (
    <div className="min-w-0 overflow-x-auto">
      <table className="w-full border-collapse text-left">
        <caption className="pb-2 text-left font-medium text-text-primary">Component rights</caption>
        <thead className="bg-surface-subtle">
          <tr>
            <th scope="col" className="p-2">
              Component
            </th>
            {RIGHTS.map(([key, label]) => (
              <th key={key} scope="col" className="p-2">
                {label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {[{ componentId: "Edition", ...rights, reasons: [] }, ...rights.components].map(
            (row, index) => (
              <tr
                key={`${row.componentId}:${String(index)}`}
                className="border-b border-border-hairline"
              >
                <th scope="row" className="p-2 align-top font-medium wrap-anywhere">
                  {row.componentId}
                  {row.reasons.length > 0 && (
                    <ul className="mt-1 grid gap-1 font-normal text-text-secondary">
                      {Array.from(new Set(row.reasons)).map((reason) => (
                        <li key={reason}>{reasonText(reason)}</li>
                      ))}
                    </ul>
                  )}
                </th>
                {RIGHTS.map(([key]) => (
                  <td key={key} className="p-2 align-top">
                    {row[key] ? "Allowed" : "Blocked"}
                  </td>
                ))}
              </tr>
            ),
          )}
        </tbody>
      </table>
    </div>
  );
}

function DeliveryRows({ receipts }: { receipts: readonly DeliveryReceipt[] }) {
  if (!receipts.length) return <p className="text-text-secondary">No delivery receipts.</p>;
  return (
    <ul aria-label="Delivery receipts" className="divide-y divide-border-hairline">
      {receipts.map((receipt) => {
        const { status, channel, deliveredAt, editionUrl, noteId, recipientLabel, recipientId } =
          receipt;
        const link = `/iq?mode=note&noteId=${String(noteId)}`;
        return (
          <li key={receipt.deliveryId} className="grid gap-1 py-2">
            <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
              <span className="font-medium wrap-anywhere">
                {recipientLabel || `Recipient ${String(recipientId)}`}
              </span>
              <span className="text-text-secondary">
                {channel === "edition_link" ? "Edition link" : "Offline HTML"}
              </span>
              <span>{status === "delivered" ? "Delivered" : "Withheld"}</span>
              <time className="text-text-secondary tabular-nums" dateTime={deliveredAt}>
                {formatUtcTimestamp(deliveredAt)}
              </time>
            </div>
            {status === "delivered" && channel === "edition_link" && editionUrl === link && (
              <Button className="justify-self-start" href={link} color="tertiary" size="sm">
                Open delivered edition
              </Button>
            )}
          </li>
        );
      })}
    </ul>
  );
}

function matchesExportDigest(
  html: unknown,
  digest: string,
  delivery: DeliveryReceipt | null | undefined,
) {
  return (
    typeof html === "string" && delivery?.exportSha256 === digest && sha256Utf8Hex(html) === digest
  );
}

function downloadHtml({ html, filename }: ExportHtmlReply) {
  const href = URL.createObjectURL(new Blob([html], { type: "text/html;charset=utf-8" }));
  const link = Object.assign(document.createElement("a"), { href, download: filename });
  document.body.append(link);
  try {
    link.click();
  } finally {
    link.remove();
    window.setTimeout(() => {
      URL.revokeObjectURL(href);
    }, 0);
  }
}

function mergeReceipts(current: readonly DeliveryReceipt[], received: readonly DeliveryReceipt[]) {
  return [...new Map([...current, ...received].map((row) => [row.deliveryId, row])).values()];
}

const isAborted = (controller: AbortController) => controller.signal.aborted;

type Props = {
  edition: Pick<Note, "id" | "publicationReceipt"> & {
    snapshot_revision_id?: string | number | null;
    snapshot_html_sha256?: string | null;
  };
  rights: ComponentRights;
  isAuthor: boolean;
  onUnavailable: () => void;
};
type Action = "deliver" | "export";
type ListStatus = "idle" | "loading" | "loaded" | "failed" | "refused";
export default function EditionDistributionPanel({
  edition,
  rights,
  isAuthor,
  onUnavailable,
}: Props) {
  const audience = edition.publicationReceipt?.intendedAudience ?? [];
  const [excluded, setExcluded] = useState<readonly number[]>([]);
  const recipients = audience.filter((id) => !excluded.includes(id));
  const [receipts, setReceipts] = useState<readonly DeliveryReceipt[]>([]);
  const [listStatus, setListStatus] = useState<ListStatus>("idle");
  const listStatusRef = useRef<ListStatus>("idle");
  const [listError, setListError] = useState("");
  const [receiptsOpen, setReceiptsOpen] = useState(false);
  const disclosure = useRef<HTMLDetailsElement>(null);
  const [withheld, setWithheld] = useState<readonly WithheldDelivery[]>([]);
  const [acknowledged, setAcknowledged] = useState(false);
  const [exportDigest, setExportDigest] = useState<string>();
  const [exportRefusal, setExportRefusal] = useState<ComponentRights>();
  const [action, setAction] = useState<Action>();
  const busy = useRef(false);
  const [deliveryError, setDeliveryError] = useState("");
  const [exportError, setExportError] = useState("");
  const attempts = useRef(new Map<Action, { key: string; id: string }>());
  const lifetime = useRef<AbortController | null>(null);
  const title = useId();
  const blocked = useId();
  const effectiveRights = exportRefusal ?? rights;
  const snapshotRevision = String(edition.snapshot_revision_id ?? "");
  const snapshotDigest = edition.snapshot_html_sha256;

  useLayoutEffect(() => {
    const active = new AbortController();
    lifetime.current = active;
    return () => {
      active.abort();
    };
  }, []);

  function reportUnavailable(error: unknown) {
    if (!(error instanceof RequestError) || error.status !== 404) return false;
    lifetime.current?.abort();
    onUnavailable();
    return true;
  }

  async function loadReceipts() {
    if (listStatusRef.current !== "idle" && listStatusRef.current !== "failed") return;
    const active = lifetime.current;
    if (!active || isAborted(active)) return;
    listStatusRef.current = "loading";
    setListStatus("loading");
    try {
      const reply = await notesApi.listDeliveries(edition.id, active.signal);
      if (isAborted(active)) return;
      setReceipts((current) => mergeReceipts(current, reply.deliveries));
      listStatusRef.current = "loaded";
      setListStatus("loaded");
    } catch (error) {
      if (isAborted(active) || reportUnavailable(error)) return;
      const failure = isRetryable(error) ? "failed" : "refused";
      listStatusRef.current = failure;
      setListStatus(failure);
      setListError(requestFailure(error, "Could not load delivery receipts."));
    }
  }

  const retryReceipts = () => {
    void loadReceipts();
  };

  function showActionError(kind: Action, error: unknown) {
    const refusal = error instanceof DistributionError ? error.refusal : null;
    if (refusal?.error === "delivery_rights_denied") {
      setWithheld(refusal.deliveries);
      setDeliveryError("Delivery was withheld for all selected recipients.");
    } else if (refusal?.error === "export_not_permitted") {
      setExportRefusal(refusal.rights);
    } else if (kind === "deliver") {
      setDeliveryError(requestFailure(error, "Could not deliver the edition link."));
    } else {
      setExportError(requestFailure(error, "Could not download offline HTML."));
    }
  }

  async function run(
    kind: Action,
    key: string,
    perform: (id: string, signal: AbortSignal) => Promise<undefined | false>,
  ) {
    const active = lifetime.current;
    if (!active || isAborted(active) || busy.current) return;
    busy.current = true;
    setAction(kind);
    try {
      const previous = attempts.current.get(kind);
      const id = previous?.key === key ? previous.id : crypto.randomUUID();
      attempts.current.set(kind, { id, key });
      const completed = await perform(id, active.signal);
      if (completed !== false) attempts.current.delete(kind);
    } catch (error) {
      if (isAborted(active) || reportUnavailable(error)) return;
      if (error instanceof RequestError && DEFINITIVE_REFUSALS.has(error.status)) {
        attempts.current.delete(kind);
      }
      showActionError(kind, error);
    } finally {
      busy.current = false;
      if (!isAborted(active)) setAction(undefined);
    }
  }

  function deliver() {
    if (!isAuthor || !recipients.length) return;
    setDeliveryError("");
    setWithheld([]);
    void run("deliver", recipients.join(","), async (operationId, signal) => {
      const reply = await notesApi.deliver(edition.id, {
        operationId,
        recipients,
        channel: "edition_link",
      });
      if (signal.aborted) return;
      setReceipts((current) => mergeReceipts(current, reply.deliveries));
      if (disclosure.current) disclosure.current.open = true;
      setReceiptsOpen(true);
      return undefined;
    });
  }

  function exportEdition() {
    if (!acknowledged || !effectiveRights.export) return;
    setExportError("");
    setExportDigest(undefined);
    void run("export", "", async (operationId, signal) => {
      const reply = await notesApi.exportOfflineHtml(edition.id, {
        operationId,
        recallLimitAcknowledged: acknowledged,
      });
      if (signal.aborted) return;
      if (!matchesExportDigest(reply.html, reply.exportSha256, reply.delivery)) {
        setExportError("Offline HTML integrity check failed. Download cancelled.");
        return false;
      }
      downloadHtml(reply);
      setReceipts((current) => mergeReceipts(current, [reply.delivery]));
      setExportDigest(reply.exportSha256);
    });
  }

  function renderOfflineExport() {
    return (
      <div className="grid justify-items-start gap-2 border-t border-border-hairline pt-3">
        <h3 className="font-medium">Offline HTML</h3>
        <label className="flex min-h-8 w-full items-center gap-2 rounded-md border border-warning-edge bg-warning-fill px-3 py-2 text-warning-text">
          <input
            type="checkbox"
            checked={acknowledged}
            disabled={!effectiveRights.export || action !== undefined}
            onChange={(event) => {
              setAcknowledged(event.currentTarget.checked);
            }}
          />
          I understand offline HTML copies cannot be recalled or suppressed if source permissions
          change after download.
        </label>
        {!effectiveRights.export && (
          <p
            id={blocked}
            role={exportRefusal ? "alert" : undefined}
            className="text-text-secondary"
          >
            Offline HTML unavailable. {exportExplanation(effectiveRights)}
          </p>
        )}
        <Button
          type="button"
          color="secondary"
          size="sm"
          isDisabled={!acknowledged || !effectiveRights.export || action !== undefined}
          aria-describedby={effectiveRights.export ? undefined : blocked}
          onPress={exportEdition}
        >
          {action === "export" ? "Preparing offline HTML…" : "Download offline HTML"}
        </Button>
        {exportError && (
          <p role="alert" className="text-error-text">
            {exportError}
          </p>
        )}
        {exportDigest && (
          <>
            <p role="status">Offline HTML download started.</p>
            <details className="w-full min-w-0 text-text-secondary">
              <summary className="min-h-8 cursor-pointer py-1 font-medium">Export trace</summary>
              <dl>
                <TraceValue label="Export SHA-256" value={exportDigest} />
              </dl>
            </details>
          </>
        )}
      </div>
    );
  }

  const recipientName = (id: number) =>
    edition.publicationReceipt?.audienceLabels?.find((option) => option.id === id)?.label ||
    receipts.find((receipt) => receipt.recipientId === id)?.recipientLabel ||
    `Recipient ${String(id)}`;
  return (
    <section
      aria-labelledby={title}
      className="grid min-w-0 gap-4 rounded-lg border border-border-hairline bg-surface-card p-3 text-small text-text-primary"
    >
      <h2 id={title} className="text-body font-medium">
        Edition distribution
      </h2>
      {snapshotRevision.trim() !== "" && (
        <div className="grid min-w-0 gap-1">
          <p className="text-text-secondary">Snapshot revision {snapshotRevision}</p>
          {snapshotDigest && (
            <details className="min-w-0 text-text-secondary">
              <summary className="min-h-8 cursor-pointer py-1 font-medium">Snapshot trace</summary>
              <dl>
                <TraceValue label="Snapshot HTML SHA-256" value={snapshotDigest} />
              </dl>
            </details>
          )}
        </div>
      )}
      {isAuthor && (
        <div className="grid justify-items-start gap-2">
          <fieldset disabled={action !== undefined} className="grid gap-1">
            <legend className="font-medium">Intended audience</legend>
            {audience.map((id) => (
              <label key={id} className="flex min-h-8 items-center gap-2">
                <input
                  type="checkbox"
                  checked={!excluded.includes(id)}
                  onChange={(event) => {
                    const checked = event.currentTarget.checked;
                    setExcluded((current) =>
                      checked ? current.filter((entry) => entry !== id) : [...current, id],
                    );
                  }}
                />
                {recipientName(id)}
              </label>
            ))}
            {!audience.length && <p className="text-text-secondary">No intended recipients.</p>}
          </fieldset>
          <Button
            type="button"
            color="secondary"
            size="sm"
            isDisabled={!recipients.length || action !== undefined}
            onPress={deliver}
          >
            {action === "deliver" ? "Delivering edition link…" : "Deliver edition link"}
          </Button>
          {deliveryError && (
            <p role="alert" className="text-error-text">
              {deliveryError}
            </p>
          )}
          {withheld.length > 0 && (
            <ul aria-label="Withheld recipients" className="grid gap-1">
              {withheld.map(({ recipientId }) => (
                <li key={recipientId}>{recipientName(recipientId)} · Withheld</li>
              ))}
            </ul>
          )}
        </div>
      )}
      <details
        ref={disclosure}
        onToggle={(event) => {
          const open = event.currentTarget.open;
          setReceiptsOpen(open);
          if (open) retryReceipts();
        }}
        className="min-w-0 border-t border-border-hairline pt-2"
      >
        <summary className="min-h-8 cursor-pointer py-1 font-medium">
          Delivery receipts &amp; component rights
        </summary>
        {receiptsOpen && (
          <div className="grid gap-3 pb-1">
            {listStatus === "loading" && <p role="status">Loading delivery receipts…</p>}
            {(listStatus === "failed" || listStatus === "refused") && (
              <div className="grid justify-items-start gap-1">
                <p role="alert">{listError}</p>
                {listStatus === "failed" && (
                  <Button type="button" color="secondary" size="sm" onPress={retryReceipts}>
                    Retry delivery receipts
                  </Button>
                )}
              </div>
            )}
            {(listStatus === "loaded" || receipts.length > 0) && (
              <DeliveryRows receipts={receipts} />
            )}
            <RightsMatrix rights={effectiveRights} />
          </div>
        )}
      </details>
      {renderOfflineExport()}
    </section>
  );
}
