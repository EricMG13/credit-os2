// Settings, Issuers: how Signal's issuers reach the Library's. The service links automatically by
// SEC number, then ticker, then exact name or alias; an Admin settles the rest. This is the data
// and the controls of that, drawn inside each issuer's row (one list, R17-34): the Library issuer
// the row reaches, how the link was made, and Link or Unlink. Nothing here is fetched for anyone
// but an Admin, and every read of the list is the service's current answer.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Button } from "@/components/base/buttons/button";
import { Select } from "@/components/base/select/select";
import { postJson, pathwayName, request } from "../../connected/api";

/** The service's stored "unlinked on purpose" marker; it is not a Library key and never shown as one. */
export const UNLINKED_KEY = "(not linked)";

type Linked = { id: number; name: string; libraryKey: string; how: "explicit" | "automatic" };
type Unmatched = { id: number; name: string; aliases: string[]; cik: string | null; why: string };
type Choice = { key: string; name: string; pathway?: string; asOf?: string };
type Reply = {
  linked: Linked[];
  unmatched: Unmatched[];
  library: Choice[];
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

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "30 Sep 2024" for the catalogue's "2024-09-30", the same in every browser; other text as written. */
export function shortDate(text: string): string {
  const found = /^(\d{4})-(\d{2})-(\d{2})/.exec(text);
  const month = found === null ? undefined : MONTHS[Number(found[2]) - 1];
  return found === null || month === undefined
    ? text
    : `${String(Number(found[3]))} ${month} ${found[1] ?? ""}`;
}

/** "TransDigm Group Incorporated · Deep credit assessment · 30 Sep 2024": a Library issuer, never its key. */
function choiceLabel(choice: Choice): string {
  const parts = [choice.name];
  if (choice.pathway) parts.push(pathwayName(choice.pathway));
  if (choice.asOf) parts.push(shortDate(choice.asOf));
  return parts.join(" · ");
}

export type IssuerLinks = {
  reply: Reply | null;
  error: string | null;
  /** Link (a key) or unlink (null) the Signal issuer with this id; the service's answer replaces the list. */
  change: (issuer: number, libraryKey: string | null) => Promise<boolean>;
  /** Read the list again: after any issuer write the service may have linked or unlinked it. */
  refetch: () => Promise<void>;
};

/** The Admin's Library links; `enabled` false (a reader, or the design-reference app) reads nothing. */
export function useIssuerLinks(enabled: boolean): IssuerLinks {
  const [reply, setReply] = useState<Reply | null>(null);
  const [error, setError] = useState<string | null>(null);

  const send = useCallback((init?: RequestInit) => {
    return request<unknown>(LINKS, init).then(
      (found) => {
        if (!isReply(found)) {
          console.warn("Signal settings received an unreadable /connected/signal-links reply");
          setError("The Library links could not be read.");
          return false;
        }
        setReply(found);
        setError(null);
        return true;
      },
      (failure: unknown) => {
        console.warn("Signal settings could not use /connected/signal-links", failure);
        setError(failure instanceof Error ? failure.message : "The Library links failed.");
        return false;
      },
    );
  }, []);

  useEffect(() => {
    if (enabled) void send();
  }, [enabled, send]);

  const change = useCallback(
    (issuer: number, libraryKey: string | null) => send(postJson({ issuer, libraryKey })),
    [send],
  );
  const refetch = useCallback(async () => {
    if (enabled) await send();
  }, [enabled, send]);
  return useMemo(() => ({ reply, error, change, refetch }), [reply, error, change, refetch]);
}

/** The Library part of one Signal issuer's row: its Library issuer and how, or why none and the way to link. */
export function LibraryCell({
  id,
  name,
  links,
  onChanged,
}: {
  id: number;
  name: string;
  links: IssuerLinks;
  /** The service accepted a link or unlink: the page reads what it drew from it again. */
  onChanged: () => void;
}) {
  const { reply } = links;
  const [key, setKey] = useState("");
  const choice = useRef<HTMLDivElement>(null);
  const afterUnlink = useRef(false);
  const unmatched = reply?.unmatched.some((one) => one.id === id) === true;
  // After Unlink the row's Library select takes focus: the Unlink button it was on is gone.
  useEffect(() => {
    if (unmatched && afterUnlink.current) {
      afterUnlink.current = false;
      choice.current?.querySelector("button")?.focus();
    }
  }, [unmatched]);
  const items = useMemo(
    () => (reply?.library ?? []).map((one) => ({ id: one.key, label: choiceLabel(one) })),
    [reply],
  );
  if (reply === null) return null;
  const done = (libraryKey: string | null) => {
    void links.change(id, libraryKey).then((accepted) => {
      if (accepted) {
        afterUnlink.current = libraryKey === null;
        setKey("");
        onChanged();
      }
    });
  };
  const linked = reply.linked.find((one) => one.id === id);
  if (linked !== undefined) {
    const held = reply.library.find((one) => one.key === linked.libraryKey);
    const via = reply.via[String(id)];
    return (
      <>
        <div className="min-w-0 flex-1 basis-64">
          <p className="text-small text-text-primary wrap-anywhere">
            Library:{" "}
            <span className="font-semibold">
              {held === undefined ? "an issuer the Library no longer holds" : choiceLabel(held)}
            </span>
          </p>
          <p className="text-small text-text-tertiary">{via ? VIA_WORDS[via] : "Linked"}</p>
        </div>
        <Button
          color="tertiary"
          size="sm"
          aria-label={`Unlink: ${name}`}
          onPress={() => {
            done(null);
          }}
        >
          Unlink
        </Button>
      </>
    );
  }
  const missing = reply.unmatched.find((one) => one.id === id);
  if (missing === undefined) return null;
  return (
    <>
      <div ref={choice} className="min-w-0 flex-1 basis-64">
        <p className="text-small text-text-primary">Library: not linked</p>
        <p className="text-small text-text-tertiary">{missing.why}</p>
        <Select
          aria-label={`Library issuer for ${name}`}
          className="mt-1.5 w-full max-w-80 min-w-0 [&_p]:text-small"
          placeholder="Choose a Library issuer"
          items={items}
          value={key === "" ? null : key}
          onChange={(chosen) => {
            setKey(chosen === null ? "" : String(chosen));
          }}
        >
          {(item) => <Select.Item id={item.id} label={item.label} />}
        </Select>
      </div>
      <Button
        color="secondary"
        size="sm"
        aria-label={`Link: ${name}`}
        isDisabled={key === ""}
        onPress={() => {
          done(key);
        }}
      >
        Link
      </Button>
    </>
  );
}
