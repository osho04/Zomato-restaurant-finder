import { ArrowLeft, LoaderCircle, Pencil, SearchX, SlidersHorizontal, Sparkles, Terminal } from "lucide-react";
import type { ReactNode } from "react";

import { describePreferences, formatCount } from "@/lib/format";
import type { ApiError, Meta, RecommendationResponse } from "@/lib/types";

import { NOT_AI_MARKER, RestaurantCard } from "./RestaurantCard";
import { ThemeSwitcher } from "./ThemeSwitcher";
import { ChipList, NoticeBanner, SecondaryButton, Skeleton } from "./ui/display";

export const FALLBACK_NOTICE = "AI explanations unavailable right now. Picks are ranked by rating.";
export const NO_RESULTS_HINT =
  "No matches this time. Try another neighbourhood or budget, or remove the cuisine or rating filter.";
export { NOT_AI_MARKER };

// ---------------------------------------------------------------- Hero

export function Hero({ note }: { note: string }) {
  return (
    <header className="flex items-start justify-between gap-4">
      <div className="flex min-w-0 flex-col gap-2">
        <h1 className="text-headline-lg-mobile font-semibold text-balance text-on-surface sm:text-headline-lg">
          Find your next <span className="text-accent italic">favourite table</span>
        </h1>
        <p className="text-body-md text-on-surface-secondary">{note}</p>
      </div>
      <ThemeSwitcher />
    </header>
  );
}

// ---------------------------------------------------------------- Welcome

const STEPS = [
  {
    icon: SlidersHorizontal,
    title: "1. Set your filters",
    text: "Pick a neighbourhood, budget, cuisines and rating.",
  },
  { icon: Pencil, title: "2. Add your wishes", text: "Say what matters: family-friendly, quiet, quick." },
  { icon: Sparkles, title: "3. Get your shortlist", text: "Top picks, each with a reason it fits you." },
];

export function Welcome({ stats, onOpenFilters }: { stats: Meta["stats"]; onOpenFilters: () => void }) {
  const tiles = [
    [stats.restaurants, "restaurants"],
    [stats.neighbourhoods, "neighbourhoods"],
    [stats.cuisines, "cuisines"],
  ] as const;
  return (
    <section aria-label="Getting started" className="flex flex-col gap-4 sm:gap-6">
      <dl className="grid grid-cols-3 gap-2 sm:gap-4">
        {tiles.map(([count, label]) => (
          <div
            key={label}
            className="flex flex-col-reverse gap-1 rounded-md border border-border bg-surface p-3 sm:p-6"
          >
            <dt className="text-label-md text-on-surface-secondary sm:text-body-md">{label}</dt>
            <dd className="text-headline-sm font-semibold text-on-surface tabular-nums sm:text-headline-md">
              {formatCount(count)}
            </dd>
          </div>
        ))}
      </dl>
      <ol className="grid grid-cols-1 gap-4 md:grid-cols-3">
        {STEPS.map(({ icon: Icon, title, text }) => (
          <li
            key={title}
            className="flex flex-col gap-2 rounded-lg border border-border bg-surface p-6 transition-[transform,border-color,box-shadow] duration-200 ease-(--ease-state) hover:-translate-y-0.5 hover:border-border-strong hover:shadow-lg hover:shadow-shade"
          >
            <span className="inline-flex size-10 items-center justify-center rounded-full bg-accent-tint">
              <Icon className="size-5 text-accent" aria-hidden />
            </span>
            <h3 className="text-headline-sm font-semibold text-on-surface">{title}</h3>
            <p className="text-body-md text-pretty text-on-surface-secondary">{text}</p>
          </li>
        ))}
      </ol>
      <div className="flex items-center gap-4 rounded-md border border-border bg-surface-raised px-6 py-4">
        <ArrowLeft className="hidden size-5 shrink-0 text-accent lg:block" aria-hidden />
        <p className="flex-1 text-body-md text-on-surface">
          Choose your preferences, then select{" "}
          <span className="font-semibold">Get recommendations</span>.
        </p>
        <SecondaryButton onClick={onOpenFilters} className="lg:hidden">
          <SlidersHorizontal className="size-4 text-accent" aria-hidden />
          Filters
        </SecondaryButton>
      </div>
    </section>
  );
}

// ---------------------------------------------------------------- Loading

export function LoadingState() {
  return (
    <section aria-label="Loading recommendations" aria-busy="true" className="flex flex-col gap-4">
      <div className="flex items-center gap-2 border-t border-border pt-4">
        <LoaderCircle className="size-5 animate-spin text-accent" aria-hidden />
        <p className="text-headline-sm font-semibold text-on-surface">Finding the best spots…</p>
      </div>
      {[0, 1, 2].map((i) => (
        <SkeletonCard key={i} />
      ))}
    </section>
  );
}

function SkeletonCard() {
  return (
    <div className="flex flex-col gap-4 rounded-lg border border-border bg-surface p-6" aria-hidden>
      <div className="flex items-start justify-between gap-4">
        <div className="flex flex-1 items-start gap-4">
          <Skeleton className="size-8 shrink-0 rounded-full" />
          <div className="flex max-w-xs flex-1 flex-col gap-2">
            <Skeleton className="h-5 w-3/4" />
            <Skeleton className="h-4 w-full" />
          </div>
        </div>
        <Skeleton className="h-7 w-16 rounded-full" />
      </div>
      <div className="flex gap-2">
        <Skeleton className="h-6 w-24 rounded-full" />
        <Skeleton className="h-6 w-20 rounded-full" />
      </div>
      <div className="flex flex-col gap-2 rounded-md border border-border bg-surface-raised p-4">
        <Skeleton className="h-3 w-20" />
        <Skeleton className="h-4 w-full" />
        <Skeleton className="h-4 w-5/6" />
      </div>
      <div className="flex items-center justify-between border-t border-border pt-3">
        <Skeleton className="h-4 w-24" />
        <Skeleton className="h-6 w-24 rounded-full" />
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- Results

export function Results({
  data,
  maxChars,
  onPickLocation,
}: {
  data: RecommendationResponse;
  maxChars: number;
  onPickLocation: (location: string) => void;
}) {
  const { preferences, result, notices, popular_locations, wishes_truncated } = data;
  const found = result.recommendations.length > 0;

  return (
    <section aria-labelledby="results-heading" className="flex flex-col gap-4 sm:gap-6">
      <div className="flex flex-col gap-2 border-t border-border pt-4">
        <h2
          id="results-heading"
          tabIndex={-1}
          className="text-headline-sm font-semibold text-on-surface focus:outline-none sm:text-headline-md"
        >
          {found ? "Top picks in" : "No picks found in"} {preferences.location}
        </h2>
        <ChipList items={describePreferences(preferences)} label="Your search" />
        {wishes_truncated ? (
          <p className="text-label-sm text-on-surface-secondary">
            Only the first {maxChars} characters of your wishes count.
          </p>
        ) : null}
      </div>

      {notices.map((notice) => (
        <NoticeBanner key={notice} variant="info">
          {notice}
        </NoticeBanner>
      ))}

      {!found ? (
        <EmptyState popular={popular_locations} onPick={onPickLocation} />
      ) : (
        <>
          {result.source === "fallback" ? (
            <NoticeBanner variant="warning">{FALLBACK_NOTICE}</NoticeBanner>
          ) : null}
          {result.summary ? <SummaryPanel>{result.summary}</SummaryPanel> : null}
          <ol className="flex flex-col gap-4" aria-label="Recommended restaurants">
            {result.recommendations.map((item) => (
              <li key={item.restaurant.id}>
                <RestaurantCard
                  item={item}
                  // A fallback notice covers every card, so only topped-up cards are marked.
                  markNotAi={result.source === "llm" && !item.ai_explained}
                />
              </li>
            ))}
          </ol>
        </>
      )}
    </section>
  );
}

export function SummaryPanel({ children }: { children: ReactNode }) {
  return (
    <div className="flex flex-col gap-1.5 rounded-lg border border-border bg-surface-raised p-4 sm:p-6">
      <span className="text-label-sm font-semibold tracking-wider text-on-accent-tint uppercase">Summary</span>
      <p className="text-body-md text-pretty text-on-surface">{children}</p>
    </div>
  );
}

export function EmptyState({ popular, onPick }: { popular: string[]; onPick: (location: string) => void }) {
  return (
    <div role="status" className="flex items-start gap-4 rounded-lg border border-border bg-surface p-4 sm:p-6">
      <SearchX className="mt-0.5 size-6 shrink-0 text-on-surface-secondary" aria-hidden />
      <div className="flex flex-col gap-3">
        <p className="text-body-lg text-on-surface">{NO_RESULTS_HINT}</p>
        {popular.length ? (
          <div className="flex flex-col gap-2">
            <p className="text-body-md text-on-surface-secondary">Popular neighbourhoods:</p>
            <ul className="flex flex-wrap gap-2">
              {popular.map((location) => (
                <li key={location}>
                  <SecondaryButton onClick={() => onPick(location)}>{location}</SecondaryButton>
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- Errors

export function RequestError({ error, onRetry }: { error: ApiError; onRetry: () => void }) {
  return (
    <NoticeBanner
      variant="error"
      action={<SecondaryButton onClick={onRetry}>Try again</SecondaryButton>}
    >
      <p>{error.message}</p>
      {error.suggestions?.length ? (
        <p className="text-on-surface-secondary">Did you mean: {error.suggestions.join(", ")}?</p>
      ) : null}
    </NoticeBanner>
  );
}

/** Shown instead of the app when the API is down or misconfigured (UI-01). */
export function SetupError({ error }: { error: ApiError }) {
  return (
    <section className="flex flex-col gap-4 rounded-lg border border-error/30 bg-surface p-6" role="alert">
      <h2 className="text-headline-sm font-semibold text-on-surface">{error.message}</h2>
      {error.command ? (
        <div className="flex items-center gap-3 rounded-md border border-border bg-surface-raised px-4 py-3">
          <Terminal className="size-4 shrink-0 text-on-surface-secondary" aria-hidden />
          <code className="font-mono text-[13px] leading-5 text-on-surface">{error.command}</code>
        </div>
      ) : null}
      {error.problems?.length ? (
        <ul className="list-disc pl-5 font-mono text-[13px] leading-5 text-on-surface-secondary">
          {error.problems.map((problem) => (
            <li key={problem}>{problem}</li>
          ))}
        </ul>
      ) : null}
      {error.detail ? <p className="text-label-sm text-on-surface-muted">{error.detail}</p> : null}
    </section>
  );
}
