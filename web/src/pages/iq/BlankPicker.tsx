import { useCallback, useEffect, useState } from "react";
import { Dialog, Heading, Modal } from "react-aria-components";
import { useResource } from "../connected/useResource";
import { chooseSelection, createSelection } from "./apiV2";
import { LIBRARY_UNAVAILABLE, PICKER_FIELDS, selectionMessage } from "./selectionAdapter";
import type {
  PickerContext,
  SelectionNeedsIndependentReply,
  SelectionOutcomeReply,
} from "./selectionTypes";

type Props = {
  selection: SelectionNeedsIndependentReply;
  writesEnabled: boolean;
  onClose: () => void;
  onReturn: () => void;
  returning: boolean;
  onPick: (reply: SelectionOutcomeReply) => void;
};
const required = ["metric", "periodKind", "cutOff"] as const;

export function BlankPicker({
  selection,
  writesEnabled,
  onClose,
  onPick,
  onReturn,
  returning,
}: Props) {
  const [query, setQuery] = useState("");
  const [search, setSearch] = useState(query);
  const [input, setInput] = useState<PickerContext>({});
  const [notice, setNotice] = useState("");
  const [picking, setBusy] = useState(false);
  const busy = picking || returning;
  useEffect(() => {
    if (query === search) return;
    const timer = setTimeout(() => {
      setSearch(query);
    }, 200);
    return () => {
      clearTimeout(timer);
    };
  }, [query, search]);
  const options = useResource(
    useCallback((signal) => chooseSelection({ query: search }, signal), [search]),
  );
  const context = selection.pickerContext;
  const dimensions = Object.fromEntries(
    PICKER_FIELDS.flatMap(([field]) => {
      if (field === "termsDescription") return [];
      const resolved = context?.[field];
      const value = resolved?.trim() ? resolved : input[field]?.trim();
      return value ? [[field, value]] : [];
    }),
  );
  const canPick =
    writesEnabled && query === search && !busy && required.every((field) => dimensions[field]);

  function pick(issuerId: string, instrumentId: string) {
    if (!canPick || !options.value) return;
    const { operationId, chooserRef: sourceRef } = options.value;
    setNotice("");
    setBusy(true);
    void createSelection({
      operationId,
      sourceRef,
      continuesRef: selection.selectionRef,
      ...dimensions,
      subjectIssuerId: issuerId,
      memberChoices: [{ issuerId, instrumentIds: instrumentId ? [instrumentId] : [] }],
    })
      .then(onPick, (error: unknown) => {
        setNotice(selectionMessage(error));
      })
      .finally(() => {
        setBusy(false);
      });
  }
  return (
    <Modal
      isOpen
      isKeyboardDismissDisabled={busy}
      onOpenChange={onClose}
      className="fixed inset-0 z-50 m-auto h-fit max-h-[90dvh] w-[min(30rem,95vw)] overflow-auto rounded-xl bg-surface-card p-5 shadow-xl"
    >
      <Dialog className="grid gap-3">
        <Heading slot="title" className="font-display text-h4">
          Choose an independent selection
        </Heading>
        <dl className="grid grid-cols-[auto_1fr] gap-x-3 text-small tabular-nums">
          {PICKER_FIELDS.map(([field, label]) => (
            <div key={field} className="contents">
              <dt className="text-text-small-strong">{label}</dt>
              <dd className="wrap-anywhere">
                {required.some((key) => key === field) && !context?.[field]?.trim() ? (
                  <input
                    aria-label={label}
                    value={input[field] ?? ""}
                    disabled={busy}
                    onChange={({ target }) => {
                      setInput((previous) => ({ ...previous, [field]: target.value }));
                    }}
                    className="min-h-9 w-full rounded border px-2"
                  />
                ) : (
                  context?.[field]
                )}
              </dd>
            </div>
          ))}
        </dl>
        <input
          aria-label="Search issuers"
          placeholder="Search issuers"
          value={query}
          disabled={busy}
          onChange={({ target }) => {
            setQuery(target.value);
          }}
          className="min-h-9 rounded border px-2"
        />
        {options.value?.entries.map(({ issuerId, displayName, distinguisher, instruments }) => (
          <fieldset key={issuerId} disabled={!canPick} className="flex flex-wrap gap-2">
            <legend>{[displayName, distinguisher].filter(Boolean).join(" · ")}</legend>
            {[{ instrumentId: "", displayName: "Issuer" }, ...instruments].map((item) => (
              <button
                key={item.instrumentId}
                type="button"
                className="cs-util-btn min-h-9"
                onClick={pick.bind(null, issuerId, item.instrumentId)}
              >
                {item.displayName}
              </button>
            ))}
          </fieldset>
        ))}
        {query === search && options.value?.more && (
          <p className="text-small">Refine your search to see more issuers.</p>
        )}
        {query === search && options.error && (
          <p role="alert">
            {LIBRARY_UNAVAILABLE}{" "}
            <button type="button" className="cs-util-btn min-h-9" onClick={options.retry}>
              Retry
            </button>
          </p>
        )}
        {notice && <p role="alert">{notice}</p>}
        <button type="button" className="cs-util-btn min-h-9" disabled={busy} onClick={onReturn}>
          Return
        </button>
        <button type="button" className="cs-util-btn min-h-9" disabled={busy} onClick={onClose}>
          Cancel
        </button>
      </Dialog>
    </Modal>
  );
}
