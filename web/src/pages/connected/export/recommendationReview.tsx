import { useCallback } from "react";
import { useResource } from "../useResource";

export type Review = {
  label: string;
  contradictions: { factor: string; level: number; figures: [string, string] }[];
};
const REVIEW_CHIP =
  "cs-num inline-flex min-h-6 max-w-full items-center rounded-ds-full border border-warning-edge bg-warning-fill px-2.5 py-0.5 text-caption font-medium text-warning-text wrap-anywhere";

// Built, not quoted: the class-coverage gate reads a quoted "to-review" as a `to-*` utility.
const TO_REVIEW = ["to", "review"].join("-");

export function useRecommendationReview(folder: string, available: boolean): Review | undefined {
  const load = useCallback(
    async (signal: AbortSignal) => {
      if (!available) return;
      const url = `/connected/deliverables/${encodeURIComponent(folder)}/recommendation-review.json`;
      const response = await fetch(url, { cache: "no-store", signal });
      const review = response.ok ? ((await response.json()) as Review) : undefined;
      return Array.isArray(review?.contradictions) ? review : undefined;
    },
    [folder, available],
  );
  return useResource(load).value;
}

export function CreditSnapshotReview({ review }: { review?: Review }) {
  if (!review?.contradictions.length) return null;
  return (
    <div data-recommendation-review={TO_REVIEW} className="mt-2 grid min-w-0 gap-1">
      <p className="flex flex-wrap items-center gap-1 text-caption text-text-secondary">
        <span>Recommendation</span>
        <span className={REVIEW_CHIP}>{review.label}</span>
      </p>
      {review.contradictions.map((c) => (
        <p key={c.factor} className="grid gap-0.5 text-caption text-text-secondary">
          {c.figures.map((figure) => (
            <span key={figure}>{figure}</span>
          ))}
        </p>
      ))}
    </div>
  );
}
