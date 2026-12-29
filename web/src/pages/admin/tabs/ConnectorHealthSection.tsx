import { useId, useRef, useState } from "react";
import { Button } from "@/components/base/buttons/button";
import { focusAgainIfLost } from "../../signal/parts/focus";
import { FormDialog } from "../../signal/parts/FormDialog";
import {
  applyConnectorRepair,
  dataSourcesError,
  isAdminAuthError,
  isStalePreview,
  loadAdminConnectors,
  previewConnectorImpact,
  type AdminConnector,
  type ConnectorAction,
  type ConnectorImpact,
} from "./dataSourcesApi";

const actionLabels = { apply_repair: "Repair", suspend: "Suspend", approve: "Approve" };
const completedActions = { apply_repair: "repaired", suspend: "suspended", approve: "approved" };
const stalePreview = "This source has changed. Review the latest impact.";
const selectClass =
  "min-h-8 w-full rounded-ds-sm border border-border-control bg-surface-card px-2 text-text-primary outline-focus-ring focus-visible:outline-2";

function Impact({ impact }: { impact: ConnectorImpact }) {
  return (
    <span className="grid gap-2 text-small">
      <span className="grid grid-cols-2 gap-2">
        {[
          ["Current status", impact.currentStatus],
          ["Proposed action", actionLabels[impact.proposedAction]],
          ["Affected drafts", impact.affectedDraftCount],
          ["Affected editions", impact.affectedEditionCount],
          ["Cache invalidations", impact.cacheInvalidationCount],
        ].map(([label, value]) => (
          <span key={label}>
            {label}
            <strong className="block font-medium tabular-nums">{value}</strong>
          </span>
        ))}
      </span>
      <strong className="font-medium">Permission changes</strong>
      {impact.permissionDelta.length === 0 ? (
        <span>No permission changes.</span>
      ) : (
        <span className="wrap-anywhere text-text-secondary">
          {impact.permissionDelta.map(([key, { before, after }]) => (
            <span key={key} className="block">
              {key.replaceAll("_", " ")} {JSON.stringify(before)} → {JSON.stringify(after)}
            </span>
          ))}
        </span>
      )}
    </span>
  );
}

type Review = { name: string; impact: ConnectorImpact; operationId: string };

function connectorLabel(row: AdminConnector, rows?: AdminConnector[]) {
  const duplicate = rows?.some(
    (other) => other.display_name === row.display_name && other.connector_id !== row.connector_id,
  );
  return duplicate ? `${row.display_name} (${row.connector_id})` : row.display_name;
}

export function ConnectorHealthSection() {
  const heading = useId();
  const refreshButton = useRef<HTMLButtonElement>(null);
  const opener = useRef<HTMLButtonElement>(null);
  const busy = useRef(false);
  const firstReason = useRef<string>(undefined);
  const completion = useRef("");
  const [rows, setRows] = useState<AdminConnector[]>();
  const [selected, setSelected] = useState("");
  const [action, setAction] = useState<ConnectorAction>("apply_repair");
  const [review, setReview] = useState<Review>();
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const connector = rows?.find((row) => row.connector_id === selected) ?? rows?.[0];

  function closeReview() {
    firstReason.current = undefined;
    setReview(undefined);
  }

  function refuseAdmin(failure: unknown) {
    setRows(undefined);
    closeReview();
    completion.current = "";
    setStatus("");
    setError(dataSourcesError(failure, "Connector health"));
    if (!review) refreshButton.current?.focus();
  }

  async function load(source?: AdminConnector, { announcement = "", conflict = "" } = {}) {
    if (busy.current || (review && !announcement && !conflict)) return;
    busy.current = true;
    setError(conflict);
    setStatus(announcement || "Loading connector information…");
    try {
      if (source) {
        const impact = await previewConnectorImpact(source.connector_id, action);
        const name = connectorLabel(source, rows);
        setReview({ name, impact, operationId: crypto.randomUUID() });
      } else {
        setRows(await loadAdminConnectors());
      }
    } catch (failure) {
      if (isAdminAuthError(failure)) {
        refuseAdmin(failure);
        return;
      }
      if (!source) {
        if (document.activeElement === opener.current) refreshButton.current?.focus();
        setRows(undefined);
      }
      const message = dataSourcesError(failure, source ? "Connector impact" : "Connector health");
      setError(conflict ? `${conflict} ${message}` : message);
    } finally {
      busy.current = false;
      if (!announcement) setStatus("");
    }
  }

  async function apply(current: Review, reason: string) {
    const { impact, operationId, name } = current;
    if (firstReason.current !== undefined && firstReason.current !== reason) {
      return "Use the original reason to retry, or start a fresh preview.";
    }
    firstReason.current = reason;
    try {
      await applyConnectorRepair(impact.connectorId, {
        expectedRev: impact.currentRev,
        expectedImpactDigest: impact.impactDigest,
        action: impact.proposedAction,
        operationId,
        reason,
      });
      completion.current = `${name} ${completedActions[impact.proposedAction]}.`;
    } catch (failure) {
      if (isAdminAuthError(failure)) {
        refuseAdmin(failure);
      } else if (isStalePreview(failure)) {
        setRows(undefined);
        void load(undefined, { conflict: stalePreview });
      } else {
        return dataSourcesError(failure, "The connector change");
      }
    }
    return null;
  }

  return (
    <section aria-labelledby={heading} className="cs-ops-card grid min-w-0 gap-3 text-text-primary">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 id={heading} className="text-h4 font-semibold">
          Connector health
        </h3>
        <Button ref={refreshButton} size="sm" color="secondary" onPress={() => void load()}>
          Refresh connectors
        </Button>
      </div>
      {error && (
        <p role="alert" className="text-small text-error-text">
          {error}
        </p>
      )}
      {(rows !== undefined || Boolean(error) || Boolean(status)) && (
        <p role="status" className="text-small empty:sr-only">
          {status}
        </p>
      )}
      {rows?.length === 0 && <p className="text-small">No connectors are registered.</p>}
      {connector && (
        <>
          <div className="flex flex-wrap items-end gap-3 text-small">
            <label className="grid min-w-0 gap-1 font-medium">
              Connector
              <select
                className={selectClass}
                value={connector.connector_id}
                onChange={(event) => {
                  setSelected(event.currentTarget.value);
                }}
              >
                {rows?.map((row, _index, connectors) => (
                  <option key={row.connector_id} value={row.connector_id}>
                    {connectorLabel(row, connectors)}
                  </option>
                ))}
              </select>
            </label>
            <label className="grid gap-1 font-medium">
              Action
              <select
                className={selectClass}
                value={action}
                onChange={(event) => {
                  const next = event.currentTarget.value;
                  if (Object.hasOwn(actionLabels, next)) setAction(next as ConnectorAction);
                }}
              >
                {Object.entries(actionLabels).map(([key, label]) => (
                  <option key={key} value={key}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <Button ref={opener} size="sm" color="secondary" onPress={() => void load(connector)}>
              Preview impact
            </Button>
          </div>
          <p className="text-small text-text-secondary">
            Status {connector.status} · Last successful check {connector.last_success_at ?? "–"}
          </p>
        </>
      )}
      {review && (
        <FormDialog
          open
          lockWhileSending
          title={`Review impact for ${review.name}`}
          intro={<Impact impact={review.impact} />}
          fields={[{ key: "reason", kind: "text", label: "Reason", missing: "Enter a reason." }]}
          action="Apply"
          onSend={({ text }) => apply(review, text.reason?.trim() ?? "")}
          onClose={closeReview}
          onGone={() => {
            focusAgainIfLost(() => opener.current ?? refreshButton.current);
            if (completion.current && opener.current) {
              void load(undefined, { announcement: completion.current });
            }
            completion.current = "";
          }}
        />
      )}
    </section>
  );
}
