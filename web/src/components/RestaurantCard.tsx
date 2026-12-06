import { CalendarCheck, MapPin, ShoppingBag, Star } from "lucide-react";

import { cn } from "@/lib/cn";
import { formatCost, formatVotes, placeLabel, ratingTier } from "@/lib/format";
import type { Recommendation, Restaurant } from "@/lib/types";

import { Chip } from "./ui/display";

export const NOT_AI_MARKER = "Not AI-explained: added from the rating ranking.";

const tierStyle = {
  high: "border-rating-high/30 bg-rating-high-tint text-rating-high",
  mid: "border-rating-mid/30 bg-rating-mid-tint text-rating-mid",
  low: "border-rating-low/30 bg-rating-low-tint text-rating-low",
  new: "border-border bg-surface-raised text-on-surface-secondary",
} as const;

export function RatingBadge({ restaurant }: { restaurant: Pick<Restaurant, "rating" | "votes"> }) {
  const tier = ratingTier(restaurant.rating);
  return (
    <div className="flex shrink-0 flex-col items-end gap-0.5" data-tier={tier}>
      <span
        className={cn(
          "inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-label-md font-semibold tabular-nums",
          tierStyle[tier],
        )}
      >
        {restaurant.rating === null ? (
          "New"
        ) : (
          <>
            <Star className="size-3.5 fill-current" aria-hidden />
            <span>
              <span className="sr-only">Rated </span>
              {restaurant.rating.toFixed(1)}
            </span>
          </>
        )}
      </span>
      <span className="text-label-sm text-on-surface-secondary tabular-nums">
        {restaurant.rating === null ? "no rating yet" : formatVotes(restaurant.votes)}
      </span>
    </div>
  );
}

export function RankBadge({ rank, top }: { rank: number; top: boolean }) {
  return (
    <span
      className={cn(
        "mt-0.5 inline-flex size-8 shrink-0 items-center justify-center rounded-full border text-label-lg font-semibold tabular-nums",
        top
          ? "border-accent bg-accent text-on-accent"
          : "border-border bg-surface-raised text-on-surface-secondary",
      )}
    >
      <span className="sr-only">Rank </span>
      {rank}
    </span>
  );
}

/**
 * One recommendation. Every value is rendered as React text, so dataset and model output can
 * never be read as HTML (LLM-33).
 */
export function RestaurantCard({
  item,
  markNotAi,
}: {
  item: Recommendation;
  /** Show the "not AI-explained" note (only for topped-up cards in an LLM result). */
  markNotAi: boolean;
}) {
  const r = item.restaurant;
  const top = item.rank === 1;
  const cuisines = r.cuisines.length ? r.cuisines : ["Cuisine not listed"];

  return (
    <article
      aria-labelledby={`restaurant-${r.id}`}
      data-top={top || undefined}
      className={cn(
        "flex flex-col gap-4 rounded-lg border bg-surface p-4 transition-[transform,border-color,box-shadow] duration-200 ease-(--ease-state) hover:-translate-y-0.5 hover:shadow-lg hover:shadow-shade sm:p-6 [overflow-wrap:anywhere]",
        top ? "border-accent shadow-md shadow-shade" : "border-border hover:border-border-strong",
      )}
    >
      <header className="flex items-start justify-between gap-4">
        <div className="flex min-w-0 items-start gap-3 sm:gap-4">
          <RankBadge rank={item.rank} top={top} />
          <div className="min-w-0">
            <div className="mb-1 flex flex-wrap items-center gap-2">
              <h3 id={`restaurant-${r.id}`} className="text-headline-sm font-semibold text-on-surface">
                {r.name}
              </h3>
              {top ? (
                <span className="rounded-full border border-accent bg-accent-tint px-2.5 py-0.5 text-label-sm font-medium text-on-accent-tint">
                  Top pick
                </span>
              ) : null}
            </div>
            <p className="flex items-start gap-1.5 text-label-md font-medium text-on-surface-secondary">
              <MapPin
                className={cn("mt-px size-4 shrink-0", top ? "text-accent" : "text-on-surface-secondary")}
                aria-hidden
              />
              <span>{placeLabel(r)}</span>
            </p>
          </div>
        </div>
        <RatingBadge restaurant={r} />
      </header>

      <ul className="flex flex-wrap items-center gap-2" aria-label="Cuisines">
        {cuisines.map((cuisine) => (
          <li key={cuisine}>
            <Chip>{cuisine}</Chip>
          </li>
        ))}
      </ul>

      <div className="flex flex-col gap-1.5 rounded-md border border-border bg-surface-raised p-4">
        <span className="text-label-sm font-medium tracking-wider text-on-surface-secondary uppercase">
          {item.ai_explained ? "Why it fits" : "At a glance"}
        </span>
        <p className="text-body-md text-pretty text-on-surface">{item.explanation}</p>
      </div>

      {markNotAi ? <p className="text-label-sm text-on-surface-secondary">{NOT_AI_MARKER}</p> : null}

      <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3">
        {r.cost_for_two === null ? (
          <span className="text-label-md font-medium text-on-surface-secondary">Cost not listed</span>
        ) : (
          <span className="text-label-md font-semibold text-on-surface tabular-nums">
            {formatCost(r.cost_for_two)}
          </span>
        )}
        <div className="flex flex-wrap items-center gap-2">
          {r.book_table ? (
            <Tag icon={<CalendarCheck className="size-3.5" aria-hidden />}>Table booking</Tag>
          ) : null}
          {r.online_order ? (
            <Tag icon={<ShoppingBag className="size-3.5" aria-hidden />}>Online order</Tag>
          ) : null}
        </div>
      </footer>
    </article>
  );
}

function Tag({ icon, children }: { icon: React.ReactNode; children: React.ReactNode }) {
  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-surface-raised px-2.5 py-1 text-label-sm font-medium text-on-surface-secondary">
      {icon}
      {children}
    </span>
  );
}
