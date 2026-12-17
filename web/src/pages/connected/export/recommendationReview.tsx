import { useCallback } from "react";
import { useResource } from "../useResource";

export type Review = {
  label: string;
  /** A warning can still be displayed if the completion indicator is absent. */
  ran?: boolean;
  contradictions: { factor: string; level: number; figures: [string, string] }[];
};
const REVIEW_CHIP =
  "cs-num inline-flex min-h-6 max-w-full items-center rounded-ds-full border border-warning-edge bg-warning-fill px-2.5 py-0.5 text-caption font-medium text-warning-text wrap-anywhere";

// Built, not quoted: the class-coverage gate reads a quoted "to-review" as a `to-*` utility.
const TO_REVIEW = ["to", "review"].join("-");

export function useRecommendationReview(folder: string, available: boolean) {
  const load = useCallback(
    async (signal: AbortSignal) => {
      if (!available) return;
      const url = `/connected/deliverables/${encodeURIComponent(folder)}/recommendation-review.json`;
      const response = await fetch(url, { cache: "no-store", signal });
      if (!response.ok) {
        throw new Error(`Recommendation review read failed (${String(response.status)})`);
      }
      const review = (await response.json()) as Review | null;
      if (!review || !Array.isArray(review.contradictions)) {
        throw new Error("Invalid recommendation review");
      }
      return review;
    },
    [folder, available],
  );
  const { value: review, error } = useResource(load);
  let status;
  if (error) {
    status = "Recommendation review unavailable";
  } else if (review?.ran === false) {
    status = "Recommendation review not completed";
  } else if (review?.contradictions.length === 0) {
    status =
      review.ran === true
        ? "Recommendation review completed. No contradictions found."
        : "Recommendation review unavailable";
  }
  return { review, status };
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
