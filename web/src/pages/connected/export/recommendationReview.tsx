import { useEffect, useState } from "react";
import { cx } from "@/utils/cx";

/** The JSON form of `deploy_workflow.recommendation_review.Review` the service sends. */
export type Review = {
  label: string;
  ran: boolean;
  contradictions: { factor: string; level: number; figures: [string, string] }[];
};

const REVIEW_CHIP =
  "cs-num inline-flex min-h-6 max-w-full items-center rounded-ds-full border border-warning-edge bg-warning-fill px-2.5 py-0.5 text-caption font-medium text-warning-text wrap-anywhere";

function isReview(value: unknown): value is Review {
  const v = value as Partial<Review> | null;
  return (
    typeof v === "object" &&
    v !== null &&
    typeof v.label === "string" &&
    typeof v.ran === "boolean" &&
    Array.isArray(v.contradictions)
  );
}

/** The run's D666 cross-check, or undefined while it loads, when it is not asked for or when the
 * service cannot give it: the proposal then carries no new mark, and the service logs why. */
export function useRecommendationReview(folder: string, available: boolean): Review | undefined {
  const [found, setFound] = useState<{ folder: string; review: Review } | undefined>();
  useEffect(() => {
    if (!available) return;
    const controller = new AbortController();
    const url = `/connected/deliverables/${encodeURIComponent(folder)}/recommendation-review.json`;
    fetch(url, { cache: "no-store", signal: controller.signal })
      .then((res) => (res.ok ? res.json() : undefined))
      .then(
        (body: unknown) => {
          if (isReview(body)) setFound({ folder, review: body });
        },
        () => undefined,
      );
    return () => {
      controller.abort();
    };
  }, [folder, available]);
  return available && found?.folder === folder ? found.review : undefined;
}

/** The label and both figures of every contradiction; nothing when there is none or the check did
 * not run. */
export function CreditSnapshotReview({
  review,
  className,
}: {
  review?: Review;
  className?: string;
}) {
  if (!review?.ran || review.contradictions.length === 0) return null;
  return (
    <div
      data-recommendation-review="to-review"
      className={cx("mt-2 grid min-w-0 gap-1", className)}
    >
      <span className={REVIEW_CHIP}>{review.label}</span>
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
