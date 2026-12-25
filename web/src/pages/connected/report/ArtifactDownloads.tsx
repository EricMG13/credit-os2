import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "@/components/base/buttons/button";
import { GapText } from "@/pages/library/parts/GapText";
import { useResource } from "../useResource";
import { fetchArtifactList, preloadedArtifactList } from "./artifactList";
import { Tile } from "./overview/Tile";

/** How long "Copied" stays after a successful copy. */
const COPIED_MS = 2000;

/** The 12-character prefix, the full hash by title, and a named control that copies all 64. */
function FileHash({ value, name }: { value: string; name: string }) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      clearTimeout(timer.current);
    };
  }, []);
  const copy = async () => {
    clearTimeout(timer.current);
    try {
      await navigator.clipboard.writeText(value);
      if (!mounted.current) return;
      setState("copied");
      timer.current = setTimeout(() => {
        setState("idle");
      }, COPIED_MS);
    } catch (error) {
      console.warn("Clipboard unavailable for SHA-256 copy.", error);
      setState("failed");
    }
  };
  return (
    <span className="flex items-center gap-2">
      <span title={value} className="font-mono text-small text-text-secondary">
        {value.slice(0, 12)}
      </span>
      <Button
        size="sm"
        color="secondary"
        onClick={() => {
          void copy();
        }}
        aria-label={`Copy SHA-256 for ${name}`}
      >
        Copy
      </Button>
      <span
        aria-live="polite"
        className="inline-block min-w-[11ch] text-caption text-text-secondary"
      >
        {state === "copied" ? "Copied" : state === "failed" ? "Copy failed" : ""}
      </span>
    </span>
  );
}

export function ArtifactDownloads({ folder }: { folder: string }) {
  const preloaded = preloadedArtifactList(folder);
  // Read when the effect runs: the shared preload can settle between the commit and the effect.
  const load = useCallback(
    (signal: AbortSignal) => {
      const ready = preloadedArtifactList(folder);
      return ready ? Promise.resolve(ready) : fetchArtifactList(folder, signal);
    },
    [folder],
  );
  const resource = useResource(load);
  const files = resource.value ?? preloaded;
  const { error, retry } = resource;
  return (
    <Tile
      span={12}
      label="Model and calculation files"
      kicker="Delivered with the report"
      title="Model and calculation files"
    >
      {!files && !error && (
        <p role="status" className="text-text-secondary">
          Loading the model and calculation files…
        </p>
      )}
      {error && (
        <div className="grid justify-items-start gap-3">
          <p role="status">{error}</p>
          <Button color="secondary" size="sm" onClick={retry}>
            Try again
          </Button>
        </div>
      )}
      {files && files.length > 0 && (
        <ul
          aria-label="Model and calculation file list"
          className="divide-y divide-border-hairline rounded-ds-md border border-border-hairline"
        >
          {files.map(({ label, href, sha256 }, index) => (
            <li
              key={`${href}:${String(index)}`}
              className="flex flex-wrap items-center justify-between gap-3 px-4 py-2"
            >
              <Button
                href={href}
                download
                color="tertiary"
                className="min-h-8 max-[480px]:min-h-11"
              >
                {label}
              </Button>
              {sha256 ? (
                <FileHash value={sha256} name={label} />
              ) : (
                <GapText>No hash published</GapText>
              )}
            </li>
          ))}
        </ul>
      )}
      {files?.some((file) => file.label === "Annual model handoff") && (
        <p className="text-small text-text-secondary">
          The annual model handoff is the Financial foundation handoff used as the model input.
        </p>
      )}
      {files && !files.some((file) => file.label === "HTML Model") && (
        <p className="text-small text-text-secondary">
          The original HTML Model is unavailable for this run.
        </p>
      )}
      {files?.length === 0 && (
        <p className="text-small text-text-secondary">
          The original calculation files are unavailable for this run.
        </p>
      )}
    </Tile>
  );
}
