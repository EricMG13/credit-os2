// Settings, Issuers: the watchlist as writers keep it. Each issuer a row with its name, its
// aliases as tags, its SEC number and library key, and the service's sentence on its filing
// source; the service's sentence on whether filings are fetched stands once above the list. New
// issuer, Edit and Delete write: in the sample they are disabled with the reason in view; on a
// service New issuer and Edit open the issuer's form and Delete asks first. The owner approves a
// filing source and sets the contact the SEC asks for on the command line, never here. Readers do
// not see this section: an issuer's page and its follow star are theirs.
import { useCallback, useRef, useState } from "react";
import { Plus } from "@untitledui/icons";
import { Button } from "@/components/base/buttons/button";
import { useSignalActions } from "../actions";
import {
  useHasLibraryBridge,
  useLibraryIssuer,
  useRefreshLibraryLinks,
} from "../live/libraryBridge";
import { FIGURE } from "../parts/classes";
import { useOpener } from "../parts/focus";
import { FormDialog, type FormField, type FormValues } from "../parts/FormDialog";
import { Tags } from "../parts/Tags";
import type { SignalSettingsIssuer } from "../slice";
import { writes, type IssuerForm } from "../writes";
import { LibraryCell, shortDate, useIssuerLinks, type IssuerLinks } from "./IssuerLinks";
import { Section } from "./Section";
import { SampleReason, useSampleOff } from "./SampleReason";

const REASON_ID = "signal-issuers-write-reason";

/** The form holds no Library key: an Admin links only in the issuers list below (R17-35), and the service keeps the stored key on an edit. */
function fieldsFor(issuer: SignalSettingsIssuer | null): FormField[] {
  const fields: FormField[] = [
    {
      key: "name",
      kind: "text",
      label: "Name",
      value: issuer?.name,
      missing: "Enter the issuer's name.",
      maxLength: 80,
    },
    {
      key: "aliases",
      kind: "text",
      label: "Aliases",
      hint: "Other names and tickers, separated by commas. A story joins the issuer when its headline or summary holds the name or an alias as whole words.",
      value: issuer?.aliases.join(", "),
    },
    {
      key: "cik",
      kind: "text",
      label: "SEC number (CIK)",
      hint: "10 digits. With one, the issuer's SEC filings are proposed as a source for the owner to approve.",
      value: issuer?.cik ?? "",
      maxLength: 10,
    },
  ];
  return fields;
}

/** What the form posts: the name, aliases and SEC number; the Library key is left out and the service keeps it. */
function formOf({ text }: FormValues): IssuerForm {
  const typed = (key: string) => (text[key] ?? "").trim();
  const aliases = typed("aliases")
    .split(",")
    .map((alias) => alias.trim());
  return {
    name: typed("name"),
    aliases: aliases.filter((alias) => alias !== ""),
    cik: typed("cik") === "" ? null : typed("cik"),
  };
}

/** Which dialog is open: a new issuer's form (no issuer), or an issuer's form or its removal. */
type Open = { open: boolean; issuer: SignalSettingsIssuer | null; purpose: "edit" | "delete" };

/** The dialog a service's New issuer, Edit and Delete open; a refusal is the service's sentence, in the dialog. */
function IssuerDialog({
  form,
  onWritten,
  onClose,
  onGone,
}: {
  form: Open;
  /** The service accepted a write: what the page drew from the Library links is read again. */
  onWritten: () => void;
  onClose: () => void;
  onGone: () => void;
}) {
  const actions = useSignalActions();
  if (actions === null) return null;
  const { issuer, purpose } = form;
  const sent = (request: Parameters<typeof actions.write>[0]) =>
    actions.write(request).then((answer) => {
      // A new or renamed issuer may now match a Library issuer, and a deleted one no longer does.
      if (answer.refusal === null) onWritten();
      return answer.refusal;
    });
  if (issuer !== null && purpose === "delete") {
    return (
      <FormDialog
        open={form.open}
        title={`Delete ${issuer.name}?`}
        intro="The issuer leaves the watchlist for everyone: its page, its follows and its place in digests go, and its filings are no longer fetched. Stories already in the feed stay. This cannot be undone."
        fields={[]}
        action="Delete issuer"
        destructive
        onSend={() => sent(writes.dropIssuer(issuer.id))}
        onClose={onClose}
        onGone={onGone}
      />
    );
  }
  return (
    <FormDialog
      open={form.open}
      title={issuer === null ? "New issuer" : `Edit ${issuer.name}`}
      fields={fieldsFor(issuer)}
      action={issuer === null ? "Add issuer" : "Save issuer"}
      onSend={(values) => sent(writes.issuer(issuer?.id ?? null, formOf(values)))}
      onClose={onClose}
      onGone={onGone}
    />
  );
}

/** A non-Admin's read-only Library line: the linked Library issuer's name, pathway and date, or none; never the stored key. Nothing where no Library is reachable (the design-reference app). */
function ReadOnlyLibrary({ name }: { name: string }) {
  const bridge = useHasLibraryBridge();
  const found = useLibraryIssuer(name);
  if (!bridge) return null;
  return (
    <p className="text-small text-text-tertiary wrap-anywhere">
      Library:{" "}
      {found === null ? (
        "not linked"
      ) : (
        <span className="text-text-secondary">
          {[found.name, found.pathway, shortDate(found.date)].join(" · ")}
        </span>
      )}
    </p>
  );
}

/** A stored code (the SEC number) with its label, or the words saying there is none. */
function Code({ label, value, none }: { label: string; value: string | null; none: string }) {
  if (value === null) return <span>{none}</span>;
  return (
    <span>
      {label} <span className={`wrap-anywhere text-text-secondary ${FIGURE}`}>{value}</span>
    </span>
  );
}

function Row({
  issuer,
  links,
  onChanged,
  onOpen,
}: {
  issuer: SignalSettingsIssuer;
  /** An Admin's Library links; null for anyone else, whose row shows the stored key as before. */
  links: IssuerLinks | null;
  onChanged: () => void;
  onOpen: (purpose: Open["purpose"]) => void;
}) {
  const off = useSampleOff(REASON_ID);
  const id = Number(issuer.id);
  return (
    <li className="flex flex-wrap items-start gap-x-4 gap-y-2 border-t border-border-hairline py-4">
      <div className="grid min-w-48 flex-1 gap-2">
        <b className="block text-body font-semibold text-text-primary">{issuer.name}</b>
        {issuer.aliases.length === 0 ? (
          <span className="text-small text-text-tertiary">No aliases</span>
        ) : (
          <Tags tags={issuer.aliases} label={`Aliases: ${issuer.name}`} />
        )}
        <p className="flex flex-wrap gap-x-4 gap-y-1 text-small text-text-tertiary">
          <Code label="SEC number" value={issuer.cik} none="No SEC number" />
        </p>
        {links === null && <ReadOnlyLibrary name={issuer.name} />}
        {issuer.aiMatch && issuer.aiMatch.checked > 0 ? (
          <p className="text-small text-text-secondary">
            {issuer.aiMatch.doubted} of {issuer.aiMatch.checked} matched stories doubted by AI
          </p>
        ) : null}
        {issuer.source === null ? null : (
          <p className="max-w-[72ch] text-small text-text-secondary">
            Filings: {issuer.source.note}
          </p>
        )}
      </div>
      {links !== null && Number.isInteger(id) && (
        <LibraryCell id={id} name={issuer.name} links={links} onChanged={onChanged} />
      )}
      <div className="flex flex-wrap gap-x-1">
        <Button
          color="tertiary"
          aria-label={`Edit: ${issuer.name}`}
          {...off}
          onPress={() => {
            onOpen("edit");
          }}
        >
          Edit
        </Button>
        <Button
          color="tertiary"
          aria-label={`Delete: ${issuer.name}`}
          {...off}
          onPress={() => {
            onOpen("delete");
          }}
        >
          Delete
        </Button>
      </div>
    </li>
  );
}

export function IssuersSection({
  issuers,
  filings,
  admin = false,
}: {
  issuers: SignalSettingsIssuer[];
  /** A signed-in Admin on a live service: each row's Library link is theirs to read and change. */
  admin?: boolean;
  /** The service's sentence on whether filings are fetched; null where it sent none. */
  filings: string | null;
}) {
  const off = useSampleOff(REASON_ID);
  // A deleted issuer's row goes with its Delete: New issuer then takes focus.
  const first = useRef<HTMLButtonElement>(null);
  const opener = useOpener(() => first.current);
  const [form, setForm] = useState<Open>({ open: false, issuer: null, purpose: "edit" });
  const actions = useSignalActions();
  const links = useIssuerLinks(admin);
  const refreshBridge = useRefreshLibraryLinks();
  const { refetch } = links;
  // Anything the Library links list or the unfurls drew came from the issuers as they were: after
  // an issuer write each reads the service again, so nothing on the page is stale.
  const written = useCallback(() => {
    void refetch();
    refreshBridge();
  }, [refetch, refreshBridge]);
  const changed = useCallback(() => {
    refreshBridge();
    actions?.refresh();
  }, [actions, refreshBridge]);
  const open = (issuer: SignalSettingsIssuer | null, purpose: Open["purpose"] = "edit") => {
    opener.remember();
    setForm({ open: true, issuer, purpose });
  };
  return (
    <Section
      title="Issuers"
      hint="A story that names an issuer, or one of its aliases, joins the issuer's page."
      action={
        <Button
          ref={first}
          color="primary"
          iconLeading={Plus}
          {...off}
          onPress={() => {
            open(null);
          }}
        >
          New issuer
        </Button>
      }
    >
      <SampleReason id={REASON_ID}>Sample data: issuers cannot be changed here.</SampleReason>
      {filings === null ? null : (
        <p className="mb-4 max-w-[72ch] text-small text-text-secondary">{filings}</p>
      )}
      {links.error !== null && (
        <p role="alert" className="mb-2 text-small text-text-primary">
          {links.error}
        </p>
      )}
      <IssuerDialog
        key={form.issuer === null ? "new" : `${form.purpose} ${form.issuer.id}`}
        form={form}
        onWritten={written}
        onClose={() => {
          setForm({ ...form, open: false });
        }}
        onGone={opener.restore}
      />
      {issuers.length === 0 ? (
        <p className="text-small text-text-tertiary">No Signal issuers yet</p>
      ) : (
        <ul>
          {issuers.map((issuer) => (
            <Row
              key={issuer.id}
              issuer={issuer}
              links={admin ? links : null}
              onChanged={changed}
              onOpen={(purpose) => {
                open(issuer, purpose);
              }}
            />
          ))}
        </ul>
      )}
    </Section>
  );
}
