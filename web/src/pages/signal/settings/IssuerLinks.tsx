// Settings, Issuers: how Signal's issuers reach the Library's. An Admin sees the Signal issuers
// with no Library issuer (unmatched) and links each to one, and the linked ones with how the link
// was made (SEC number, ticker, name, or an Admin's own choice) and can unlink them. The service
// links automatically by SEC number, then ticker, then exact name or alias; this list is where an
// Admin settles the rest. Nothing here is fetched for anyone but an Admin.
import { useCallback, useEffect, useId, useState } from "react";
import { Button } from "@/components/base/buttons/button";
import { postJson, request } from "../../connected/api";
import { FIGURE } from "../parts/classes";

/** The service's stored "unlinked on purpose" marker; it is not a Library key and never shown as one. */
export const UNLINKED_KEY = "(not linked)";

type Linked = { id: number; name: string; libraryKey: string; how: "explicit" | "automatic" };
type Unmatched = { id: number; name: string; aliases: string[]; cik: string | null };
type Reply = {
  linked: Linked[];
  unmatched: Unmatched[];
  library: { key: string; name: string; detail?: string }[];
  via: Record<string, "explicit" | "CIK" | "ticker" | "name" | null>;
};

const LINKS = "/connected/signal-links";

const VIA_WORDS = {
  explicit: "Linked by an Admin",
  CIK: "Matched by SEC number",
  ticker: "Matched by ticker",
  name: "Matched by name",
} as const;

function isReply(value: unknown): value is Reply {
  if (typeof value !== "object" || value === null) return false;
  const found = value as Record<string, unknown>;
  return (
    Array.isArray(found.linked) &&
    Array.isArray(found.unmatched) &&
    Array.isArray(found.library) &&
    typeof found.via === "object"
  );
}

function UnmatchedRow({
  issuer,
  library,
  onLink,
}: {
  issuer: Unmatched;
  library: Reply["library"];
  onLink: (issuer: number, key: string) => void;
}) {
  const selectId = useId();
  const [key, setKey] = useState("");
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-border-hairline py-3">
      <div className="min-w-48 flex-1">
        <b className="block text-body font-semibold text-text-primary">{issuer.name}</b>
        <p className="text-small text-text-tertiary">
          {issuer.cik === null ? "No SEC number" : `SEC number ${issuer.cik}`}
          {issuer.aliases.length > 0 ? ` · ${issuer.aliases.join(", ")}` : ""}
        </p>
      </div>
      <label htmlFor={selectId} className="sr-only">
        {`Library issuer for ${issuer.name}`}
      </label>
      <select
        id={selectId}
        value={key}
        onChange={(event) => {
          setKey(event.target.value);
        }}
        className="min-w-56 rounded-ds-sm border border-border-hairline bg-surface-card px-2 py-1.5 text-small text-text-primary"
      >
        <option value="">Choose a Library issuer</option>
        {library.map((one) => (
          <option key={one.key} value={one.key}>
            {one.detail === undefined ? one.name : `${one.name} (${one.detail})`}
          </option>
        ))}
      </select>
      <Button
        color="secondary"
        size="sm"
        aria-label={`Link: ${issuer.name}`}
        isDisabled={key === ""}
        onPress={() => {
          onLink(issuer.id, key);
        }}
      >
        Link
      </Button>
    </li>
  );
}

export function IssuerLinks() {
  const [reply, setReply] = useState<Reply | null>(null);
  const [error, setError] = useState<string | null>(null);

  const send = useCallback((init?: RequestInit) => {
    return request<unknown>(LINKS, init).then(
      (found) => {
        if (!isReply(found)) {
          console.warn("Signal settings received an unreadable /connected/signal-links reply");
          setError("The Library links could not be read.");
          return;
        }
        setReply(found);
        setError(null);
      },
      (failure: unknown) => {
        console.warn("Signal settings could not use /connected/signal-links", failure);
        setError(failure instanceof Error ? failure.message : "The Library links failed.");
      },
    );
  }, []);

  useEffect(() => {
    void send();
  }, [send]);

  const change = (issuer: number, libraryKey: string | null) => {
    void send(postJson({ issuer, libraryKey }));
  };

  if (reply === null && error === null) {
    return (
      <p role="status" className="mb-4 text-small text-text-secondary">
        Loading Library links…
      </p>
    );
  }
  const names = new Map((reply?.library ?? []).map((one) => [one.key, one.name]));
  return (
    <section aria-label="Library links" className="mb-6 grid gap-3">
      <h3 className="text-body font-semibold text-text-primary">Library links</h3>
      <p className="max-w-[72ch] text-small text-text-secondary">
        A Signal issuer links to a Library issuer by SEC number, then ticker, then exact name or
        alias. Link the ones that did not match, or unlink one that matched wrongly.
      </p>
      {error !== null && (
        <p role="alert" className="text-small text-text-primary">
          {error}
        </p>
      )}
      {reply !== null && (
        <>
          <div>
            <h4 className="text-small font-semibold text-text-secondary">
              Not linked ({String(reply.unmatched.length)})
            </h4>
            {reply.unmatched.length === 0 ? (
              <p className="text-small text-text-tertiary">Every Signal issuer is linked.</p>
            ) : (
              <ul>
                {reply.unmatched.map((issuer) => (
                  <UnmatchedRow
                    key={issuer.id}
                    issuer={issuer}
                    library={reply.library}
                    onLink={change}
                  />
                ))}
              </ul>
            )}
          </div>
          <div>
            <h4 className="text-small font-semibold text-text-secondary">
              Linked ({String(reply.linked.length)})
            </h4>
            {reply.linked.length === 0 ? (
              <p className="text-small text-text-tertiary">No Signal issuer is linked yet.</p>
            ) : (
              <ul>
                {reply.linked.map((issuer) => {
                  const via = reply.via[String(issuer.id)];
                  return (
                    <li
                      key={issuer.id}
                      className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-border-hairline py-3"
                    >
                      <div className="min-w-48 flex-1">
                        <b className="block text-body font-semibold text-text-primary">
                          {issuer.name}
                        </b>
                        <p className="text-small text-text-tertiary">
                          <span className={`text-text-secondary ${FIGURE}`}>
                            {names.get(issuer.libraryKey) ?? issuer.libraryKey}
                          </span>
                          {via ? ` · ${VIA_WORDS[via]}` : ""}
                        </p>
                      </div>
                      <Button
                        color="tertiary"
                        size="sm"
                        aria-label={`Unlink: ${issuer.name}`}
                        onPress={() => {
                          change(issuer.id, null);
                        }}
                      >
                        Unlink
                      </Button>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        </>
      )}
    </section>
  );
}
