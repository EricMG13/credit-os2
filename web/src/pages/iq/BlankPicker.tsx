import { useCallback, useState } from "react";
import { Dialog, Heading, Modal } from "react-aria-components";
import { useResource } from "../connected/useResource";
import { chooseSelection, createSelection } from "./apiV2";
import { LIBRARY_UNAVAILABLE, PICKER_FIELDS, selectionMessage } from "./selectionAdapter";
import type { SelectionNeedsIndependentReply, SelectionOutcomeReply } from "./selectionTypes";

type Props = {
  selection: SelectionNeedsIndependentReply;
  writesEnabled: boolean;
  onClose: () => void;
  onPick: (reply: SelectionOutcomeReply) => void;
};
export function BlankPicker({ selection, writesEnabled, onClose, onPick }: Props) {
  const [query, setQuery] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const options = useResource(useCallback((signal) => chooseSelection({ query }, signal), [query]));
  const context = selection.pickerContext;
  function pick(issuerId: string, instrumentId: string) {
    if (!writesEnabled || !options.value || busy) return;
    const { operationId, chooserRef: sourceRef } = options.value;
    const dimensions = Object.fromEntries(
      PICKER_FIELDS.flatMap(([field]) => {
        const value = context?.[field];
        return field !== "termsDescription" && value ? [[field, value]] : [];
      }),
    );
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
              <dd className="wrap-anywhere">{context?.[field]}</dd>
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
          <fieldset
            key={issuerId}
            disabled={busy || !writesEnabled}
            className="flex flex-wrap gap-2"
          >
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
        {(options.error || notice) && (
          <p role="alert">{options.error ? LIBRARY_UNAVAILABLE : notice}</p>
        )}
        <button type="button" className="cs-util-btn min-h-9" disabled={busy} onClick={onClose}>
          Cancel
        </button>
      </Dialog>
    </Modal>
  );
}
