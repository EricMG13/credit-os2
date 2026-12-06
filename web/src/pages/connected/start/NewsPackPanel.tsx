import { useId, useRef, useState, type DragEvent } from "react";
import { File05, UploadCloud02 } from "@untitledui/icons";
import { Callout } from "@/components/alert/Alert";
import { Badge } from "@/components/base/badges/badges";
import { ButtonGroup, ButtonGroupItem } from "@/components/base/button-group/button-group";
import { Button } from "@/components/base/buttons/button";
import { cx } from "@/utils/cx";
import type { NewsPackPreviewItem, NewsPackRunLocalItem } from "../api";
import { LOOKBACK_OPTIONS, type NewsPackView } from "./newsPackModel";

const TARGET = "min-h-8";
const FIGURE = "tabular-nums";
const ALERT =
  "rounded-ds-sm border border-error-edge bg-error-fill px-3 py-2 text-small wrap-anywhere text-error-text";

function LookbackControls({ controller }: { controller: NewsPackView }) {
  const { lookback, prior, isBusy, contextReady } = controller;
  const hint = useId();
  return (
    <div className="grid gap-1.5">
      <ButtonGroup
        size="sm"
        aria-label="News pack lookback window"
        aria-describedby={hint}
        isDisabled={isBusy || !contextReady}
        selectedKeys={[lookback]}
        disallowEmptySelection
        onSelectionChange={(keys) => {
          const option = LOOKBACK_OPTIONS.find(({ key }) => keys.has(key));
          if (option) void controller.selectLookback(option.key);
        }}
      >
        {LOOKBACK_OPTIONS.map(({ key, label }) => (
          <ButtonGroupItem
            key={key}
            id={key}
            isDisabled={key === "since_prior_run" && !prior}
            className="text-small selected:bg-action-subtle selected:text-text-link"
          >
            {label}
          </ButtonGroupItem>
        ))}
      </ButtonGroup>
      <p id={hint} className={cx("text-caption text-text-secondary", FIGURE)}>
        {prior
          ? `Prior run as of ${prior}.`
          : "Since prior run requires an earlier completed run for this issuer."}
      </p>
    </div>
  );
}

// Keep this list aligned with deploy_workflow.intel.sanitize.APPROVED_PORTAL_HOSTS.
const APPROVED_PORTAL_HOSTS = [
  "app.creditsights.com",
  "www.creditsights.com",
  "levfininsights.com",
  "www.capitaliq.spglobal.com",
  "www.spglobal.com",
  "www.moodys.com",
  "ratings.moodys.com",
  "www.fitchratings.com",
  "www.fitchsolutions.com",
  "blinks.bloomberg.com",
  "www.bloomberg.com",
  "www.rbccm.com",
  "ny.matrix.ms.com",
  "www.morganstanley.com",
  "neo.ubs.com",
  "www.ubs.com",
  "globalmarkets.bnpparibas.com",
  "marquee.gs.com",
];
const PORTAL_ARTICLE_PARAMS = new Set(["docid", "id", "articleid"]);

function approvedPortalUrl(raw: string | null | undefined) {
  if (!raw?.startsWith("https://") || /[\s\\#;]/.test(raw) || raw.length > 2048) return null;
  const authority = raw.slice(8).split(/[/?#]/, 1)[0];
  const url = URL.parse(raw);
  const dnsAuthority = /^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9]+(?::443)?$/i;
  if (!url || !authority || !dnsAuthority.test(authority)) return null;
  if (!APPROVED_PORTAL_HOSTS.includes(url.hostname)) return null;
  for (const [name, value] of url.searchParams) {
    if (!PORTAL_ARTICLE_PARAMS.has(name.toLowerCase()) || !/^[A-Za-z0-9_-]+$/.test(value))
      return null;
  }
  return raw;
}

function ArchiveItemRow({
  item,
  disabled,
  onToggle,
}: {
  item: NewsPackPreviewItem;
  disabled: boolean;
  onToggle: (itemId: string, selected: boolean) => void;
}) {
  const vendorUrl = approvedPortalUrl(item.display_only_url);
  const isVendor = item.source_kind === "vendor_email";
  const previewOnly = isVendor && !item.ai_permitted;
  const metadata = [item.source_name, item.published_at].filter(Boolean).join(" · ");
  const hasSummary =
    (!isVendor || item.shared_excerpt_permitted === true) && item.summary.trim() !== "";
  return (
    <li className="grid gap-1.5 py-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <label className="flex min-w-0 flex-1 items-start gap-2.5 text-small text-text-primary">
          <input
            type="checkbox"
            className="mt-1 size-4 shrink-0 accent-action"
            aria-label={item.title}
            checked={item.selected && !previewOnly}
            disabled={disabled || previewOnly}
            onChange={(event) => {
              onToggle(item.item_id, event.target.checked);
            }}
          />
          <span className="grid min-w-0 gap-0.5">
            <span className="font-medium wrap-anywhere text-text-primary">{item.title}</span>
            {metadata && (
              <span className={cx("text-caption wrap-anywhere text-text-secondary", FIGURE)}>
                {metadata}
              </span>
            )}
          </span>
        </label>
        <div className="flex flex-wrap items-center gap-2">
          {previewOnly && (
            <Badge size="sm" color="warning">
              AI off — preview only
            </Badge>
          )}
          {vendorUrl && (
            <span className="inline-flex items-center gap-2">
              <Badge size="sm" color="brand">
                Vendor login
              </Badge>
              <a
                href={vendorUrl}
                target="_blank"
                rel="noopener noreferrer"
                aria-label={`Open ${item.title} under vendor login (opens in a new tab)`}
                className={cx(
                  "inline-flex items-center text-caption font-medium text-text-link underline outline-focus-ring focus-visible:outline-2 focus-visible:outline-offset-2",
                  TARGET,
                )}
              >
                Open at vendor
              </a>
            </span>
          )}
        </div>
      </div>
      {previewOnly && (
        <p className="pl-6 text-caption text-text-secondary">Will not be sent to the model.</p>
      )}
      {hasSummary && (
        <p className="pl-6 text-small wrap-anywhere text-text-secondary">{item.summary}</p>
      )}
    </li>
  );
}

function RunLocalAttachmentRow({
  item,
  disabled,
  onRemove,
}: {
  item: NewsPackRunLocalItem;
  disabled: boolean;
  onRemove: (itemId: string) => void;
}) {
  const title = item.subject || item.filename;
  const meta = [item.date_utc, item.filename, item.sender_domain].filter(Boolean).join(" · ");
  const hasSummary = item.summary.trim() !== "";
  return (
    <li className="flex min-w-0 items-start gap-3 py-3 text-small">
      <File05 aria-hidden="true" className="mt-1 size-5 shrink-0 text-text-tertiary" />
      <div className="grid min-w-0 flex-1 gap-0.5">
        <p className="font-medium wrap-anywhere text-text-primary">{title}</p>
        {meta && (
          <p className={cx("text-caption wrap-anywhere text-text-secondary", FIGURE)}>{meta}</p>
        )}
        {hasSummary && <p className="wrap-anywhere text-text-secondary">{item.summary}</p>}
      </div>
      <Button
        size="sm"
        color="secondary"
        className={TARGET}
        aria-label={`Remove ${title}`}
        isDisabled={disabled}
        onPress={() => {
          onRemove(item.item_id);
        }}
      >
        Remove
      </Button>
    </li>
  );
}

/**
 * Pre-submit News Pack panel for runs that include Issuer news (`CP-NEWS`):
 * lookback window selection, missing-Signal-DB guidance, matched Signal archive
 * selection, and private run-local `.eml` / `.json` email attachments.
 */
export function NewsPackPanel({ controller }: { controller: NewsPackView }) {
  const titleId = useId();
  const localInputRef = useRef<HTMLInputElement>(null);
  const [draggingOver, setDraggingOver] = useState(false);

  const { state, isBusy, loading } = controller;
  const windowRange =
    state && state.window_from && state.window_to
      ? `${state.window_from} to ${state.window_to}`
      : "";

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    event.stopPropagation();
    setDraggingOver(false);
    if (isBusy) return;
    void controller.attach(event.dataTransfer.files);
  }

  return (
    <section aria-labelledby={titleId} className="grid gap-3 sm:col-span-2">
      <div className="grid gap-1">
        <h3 id={titleId} className="text-h4 font-medium">
          Issuer news pack
        </h3>
        <p className="reading-copy text-small text-text-secondary">
          Choose which Signal archive stories to include as of the case date.
        </p>
      </div>

      <div className="grid gap-4 rounded-ds-md border border-border-hairline px-4 py-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <LookbackControls controller={controller} />
          <Button
            color="secondary"
            size="sm"
            className={TARGET}
            isDisabled={isBusy || !controller.contextReady}
            onPress={() => {
              void controller.startPreview();
            }}
          >
            {loading ? "Loading preview…" : state ? "Refresh preview" : "Preview news pack"}
          </Button>
        </div>

        {!controller.contextReady && (
          <p className="text-small text-text-secondary">
            Enter an issuer ID and as-of date to preview the archive or attach emails.
          </p>
        )}

        {loading && (
          <p role="status" className="text-small text-text-secondary">
            Loading Signal news pack preview…
          </p>
        )}

        {controller.error && (
          <div
            role="status"
            className={cx(ALERT, "flex flex-wrap items-center justify-between gap-2")}
          >
            <span>{controller.error}</span>
            <Button
              size="sm"
              color="secondary"
              className={TARGET}
              isDisabled={isBusy}
              onPress={() => {
                void controller.startPreview();
              }}
            >
              Try again
            </Button>
          </div>
        )}

        {state?.signal_db_available === false && (
          <Callout title="Signal archive unavailable">
            <p>
              {state.signal_db_warning ??
                "The shared Signal news archive database is not available on this host."}
            </p>
            <p className="mt-1 text-small">
              Check that signal/signal.db is present and readable in the workflow workspace.
            </p>
            <p className="mt-1 text-small">
              Private .eml/.json uploads and public web/SEC search still work.
            </p>
          </Callout>
        )}

        {state && (
          <div className="grid gap-2">
            <p className={cx("text-small font-medium text-text-primary", FIGURE)}>
              {state.window_label}
              {windowRange ? ` · ${windowRange}` : ""}
              {state.as_of ? ` (≤ ${state.as_of})` : ""}
            </p>
            {state.window_disclosure && (
              <p className="text-small text-text-secondary">{state.window_disclosure}</p>
            )}
            {state.items.length > 0 ? (
              <ul
                aria-label="Matched news archive items"
                className="divide-y divide-border-hairline rounded-ds-md border border-border-hairline bg-surface-card px-4"
              >
                {state.items.map((item) => (
                  <ArchiveItemRow
                    key={item.item_id}
                    item={item}
                    disabled={isBusy}
                    onToggle={(itemId, selected) => {
                      void controller.toggleItem(itemId, selected);
                    }}
                  />
                ))}
              </ul>
            ) : state.signal_db_available ? (
              <p className="text-small text-text-secondary">
                No archived Signal stories matched this issuer in the selected window.
              </p>
            ) : null}
          </div>
        )}

        <div className="grid gap-2 border-t border-border-hairline pt-3">
          <div className="grid gap-0.5">
            <h4 className="text-body font-medium text-text-primary">Private run-local emails</h4>
            <p className="text-small text-text-secondary">
              Private to this run only — never written to shared Signal archive.
            </p>
          </div>

          <input
            ref={localInputRef}
            type="file"
            accept=".eml,.json"
            multiple
            disabled={isBusy || !controller.contextReady}
            className="sr-only"
            aria-label="Attach private run-local email"
            tabIndex={-1}
            onChange={(event) => {
              void controller.attach(event.target.files);
              event.target.value = "";
            }}
          />

          <div
            onDragOver={(event) => {
              event.preventDefault();
              event.stopPropagation();
              if (!isBusy) setDraggingOver(true);
            }}
            onDragEnter={(event) => {
              event.preventDefault();
              event.stopPropagation();
              if (!isBusy) setDraggingOver(true);
            }}
            onDragLeave={(event) => {
              event.preventDefault();
              event.stopPropagation();
              setDraggingOver(false);
            }}
            onDrop={handleDrop}
            className={cx(
              "flex flex-wrap items-center justify-between gap-3 rounded-ds-md border border-dashed border-border-container bg-surface-subtle px-4 py-3",
              draggingOver && "bg-surface-selected",
            )}
          >
            <div className="flex min-w-0 items-center gap-3">
              <UploadCloud02 aria-hidden="true" className="size-5 shrink-0 text-text-tertiary" />
              <p className="text-small text-text-secondary">
                Drop .eml or import_envelope/1 .json files (.eml up to 1.5 MB, .json up to 2 MiB).
                Outlook .msg files are not supported.
              </p>
            </div>
            <Button
              size="sm"
              color="secondary"
              className={TARGET}
              isDisabled={isBusy || !controller.contextReady}
              onPress={() => {
                localInputRef.current?.click();
              }}
            >
              Attach .eml or .json
            </Button>
          </div>

          {controller.editError && (
            <p role="alert" className={ALERT}>
              {controller.editError}
            </p>
          )}

          {controller.attachments.length > 0 && (
            <ul
              aria-label="Private run-local emails attached"
              className="divide-y divide-border-hairline rounded-ds-md border border-border-hairline bg-surface-card px-4"
            >
              {controller.attachments.map((item) => (
                <RunLocalAttachmentRow
                  key={item.item_id}
                  item={item}
                  disabled={isBusy}
                  onRemove={(itemId) => {
                    void controller.remove(itemId);
                  }}
                />
              ))}
            </ul>
          )}
        </div>
      </div>
    </section>
  );
}
