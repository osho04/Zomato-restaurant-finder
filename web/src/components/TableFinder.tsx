"use client";

import { Dialog, DialogBackdrop, DialogPanel, DialogTitle } from "@headlessui/react";
import { SlidersHorizontal, Utensils, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

import type { ApiError, Meta, RecommendationRequest, RecommendationResponse } from "@/lib/types";

import { activeFilterCount, initialValues, PreferenceForm, toRequest, type FormValues } from "./PreferenceForm";
import { Hero, LoadingState, RequestError, Results, Welcome } from "./states";

type Status =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "success"; data: RecommendationResponse }
  | { kind: "error"; error: ApiError; request: RecommendationRequest };

const NETWORK_ERROR: ApiError = {
  code: "network",
  message: "Couldn't reach the server. Check your connection and try again.",
};

export async function fetchRecommendations(
  request: RecommendationRequest,
  signal?: AbortSignal,
): Promise<{ ok: true; data: RecommendationResponse } | { ok: false; error: ApiError }> {
  let response: Response;
  try {
    response = await fetch("/api/recommendations", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(request),
      signal,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    return { ok: false, error: NETWORK_ERROR };
  }
  const body = await response.json().catch(() => null);
  if (response.ok && body && !("error" in body)) return { ok: true, data: body };
  return {
    ok: false,
    error: body?.error ?? { code: "internal_error", message: "Something went wrong, please try again." },
  };
}

export function TableFinder({ meta }: { meta: Meta }) {
  const [values, setValues] = useState<FormValues>(() => initialValues(meta));
  const [status, setStatus] = useState<Status>({ kind: "idle" });
  const [drawerOpen, setDrawerOpen] = useState(false);
  const controller = useRef<AbortController | null>(null);
  const resultsHeading = useRef<HTMLDivElement>(null);

  useEffect(() => () => controller.current?.abort(), []);

  const run = useCallback(async (request: RecommendationRequest) => {
    // A new search replaces the old one: drop its results and ignore its response (UI-03).
    controller.current?.abort();
    const current = new AbortController();
    controller.current = current;
    setStatus({ kind: "loading" });
    setDrawerOpen(false);
    try {
      const outcome = await fetchRecommendations(request, current.signal);
      if (current.signal.aborted) return;
      setStatus(
        outcome.ok
          ? { kind: "success", data: outcome.data }
          : { kind: "error", error: outcome.error, request },
      );
    } catch {
      // Aborted by a newer search.
    }
  }, []);

  const submit = (next: FormValues = values) => {
    const request = toRequest(next);
    if (request) void run(request);
  };

  const pickLocation = (location: string) => {
    const next = { ...values, location };
    setValues(next);
    submit(next);
  };

  // Bring the results into view (useful on mobile, where the form sits above them).
  useEffect(() => {
    if (status.kind === "success" || status.kind === "error") {
      resultsHeading.current?.scrollIntoView({ block: "start", behavior: "smooth" });
      resultsHeading.current?.querySelector<HTMLElement>("#results-heading")?.focus({ preventScroll: true });
    }
  }, [status]);

  const loading = status.kind === "loading";
  const filterCount = activeFilterCount(values);
  const form = (showHeading: boolean) => (
    <PreferenceForm
      meta={meta}
      values={values}
      onChange={setValues}
      onSubmit={() => submit()}
      submitting={loading}
      showHeading={showHeading}
    />
  );

  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[360px_minmax(0,1fr)]">
      {/* Mobile top bar */}
      <nav
        aria-label="App"
        className="sticky top-0 z-20 flex items-center justify-between border-b border-border bg-surface/95 px-4 py-3 backdrop-blur lg:hidden"
      >
        <Brand name={meta.app_name} compact />
        <button
          type="button"
          onClick={() => setDrawerOpen(true)}
          className="inline-flex min-h-11 items-center gap-1.5 rounded-full border border-border bg-surface-raised px-4 py-1.5 text-label-md font-medium text-on-surface transition-transform duration-150 active:scale-[0.97]"
        >
          <SlidersHorizontal className="size-4 text-accent" aria-hidden />
          Filters
          {filterCount > 0 ? (
            <span className="ml-0.5 inline-flex min-w-5 items-center justify-center rounded-full bg-accent px-1.5 text-label-sm font-semibold text-on-accent">
              <span className="sr-only">(</span>
              {filterCount}
              <span className="sr-only"> active)</span>
            </span>
          ) : null}
        </button>
      </nav>

      {/* Desktop sidebar */}
      <aside className="hidden border-r border-border bg-surface lg:sticky lg:top-0 lg:flex lg:h-dvh lg:flex-col lg:gap-6 lg:overflow-y-auto lg:p-6">
        <div className="flex items-center justify-between border-b border-border pb-4">
          <Brand name={meta.app_name} />
          <span className="rounded-full border border-border bg-surface-raised px-2.5 py-0.5 text-label-sm font-medium text-on-surface-secondary">
            BLR
          </span>
        </div>
        {form(true)}
      </aside>

      {/* Mobile drawer */}
      <Dialog open={drawerOpen} onClose={setDrawerOpen} className="relative z-30 lg:hidden">
        <DialogBackdrop
          transition
          className="fixed inset-0 bg-canvas/75 transition-opacity duration-220 ease-(--ease-enter) data-closed:opacity-0"
        />
        <div className="fixed inset-x-0 bottom-0 flex max-h-[88dvh]">
          <DialogPanel
            transition
            className="flex w-full flex-col gap-4 overflow-y-auto rounded-t-lg border-t border-border bg-surface px-4 pt-3 pb-6 transition-transform duration-220 ease-(--ease-enter) data-closed:translate-y-full"
          >
            <div className="mx-auto h-1 w-10 shrink-0 rounded-full bg-border" aria-hidden />
            <div className="flex items-center justify-between">
              <DialogTitle className="text-headline-sm font-semibold text-on-surface">Your preferences</DialogTitle>
              <button
                type="button"
                onClick={() => setDrawerOpen(false)}
                aria-label="Close filters"
                className="inline-flex size-11 items-center justify-center rounded-full border border-border bg-surface-raised text-on-surface-secondary hover:text-on-surface"
              >
                <X className="size-4.5" aria-hidden />
              </button>
            </div>
            {form(false)}
          </DialogPanel>
        </div>
      </Dialog>

      <main className="mx-auto flex w-full max-w-4xl flex-col gap-6 px-4 py-6 sm:px-8 sm:py-8 lg:px-12">
        <Hero note={meta.header_note} />
        <p className="sr-only" aria-live="polite">
          {announcement(status)}
        </p>
        <div ref={resultsHeading} className="scroll-mt-20">
          {status.kind === "idle" ? <Welcome stats={meta.stats} onOpenFilters={() => setDrawerOpen(true)} /> : null}
          {status.kind === "loading" ? <LoadingState /> : null}
          {status.kind === "success" ? <Results data={status.data} maxChars={meta.max_extra_chars} onPickLocation={pickLocation} /> : null}
          {status.kind === "error" ? (
            <div className="border-t border-border pt-4">
              <RequestError error={status.error} onRetry={() => void run(status.request)} />
            </div>
          ) : null}
        </div>
      </main>
    </div>
  );
}

/** A short message for screen readers; the results themselves are not read out in full. */
function announcement(status: Status): string {
  switch (status.kind) {
    case "loading":
      return "Finding the best spots…";
    case "success": {
      const count = status.data.result.recommendations.length;
      return count ? `${count} ${count === 1 ? "pick" : "picks"} found.` : "No matches found.";
    }
    case "error":
      return status.error.message;
    default:
      return "";
  }
}

function Brand({ name, compact = false }: { name: string; compact?: boolean }) {
  return (
    <span className="flex items-center gap-2.5">
      <span
        className={`inline-flex items-center justify-center rounded-sm bg-accent text-on-accent ${compact ? "size-7" : "size-8"}`}
      >
        <Utensils className={compact ? "size-4" : "size-4.5"} aria-hidden />
      </span>
      <span className="font-display text-headline-sm font-semibold text-on-surface">
        {name}
      </span>
    </span>
  );
}
