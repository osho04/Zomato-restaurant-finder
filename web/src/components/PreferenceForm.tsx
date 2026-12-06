"use client";

import type { FormEvent } from "react";

import type { Budget, Meta, RecommendationRequest } from "@/lib/types";

import { FilterPills, RatingSlider, SegmentedControl, TextField, ToggleSwitch } from "./ui/controls";
import { PrimaryButton } from "./ui/display";
import { MultiSearchSelect } from "./ui/MultiSearchSelect";
import { SearchSelect } from "./ui/SearchSelect";

export interface FormValues {
  location: string | null;
  budget: Budget;
  cuisines: string[];
  minRating: number; // 0 = any
  includeUnrated: boolean;
  extra: string;
  picks: string[];
}

export function initialValues(meta: Meta): FormValues {
  return {
    location: meta.default_location,
    budget: meta.default_budget,
    cuisines: [],
    minRating: 0,
    includeUnrated: false,
    extra: "",
    picks: [],
  };
}

export function toRequest(values: FormValues): RecommendationRequest | null {
  if (!values.location) return null;
  return {
    location: values.location,
    budget: values.budget,
    cuisines: values.cuisines,
    min_rating: Math.round(values.minRating * 10) / 10,
    include_unrated: values.includeUnrated,
    extra: values.extra.trim(),
    picks: values.picks,
  };
}

/** How many optional filters are set (shown on the mobile "Filters" button). */
export function activeFilterCount(values: FormValues): number {
  return (
    values.cuisines.length +
    values.picks.length +
    (values.minRating > 0 ? 1 : 0) +
    (values.includeUnrated ? 1 : 0) +
    (values.extra.trim() ? 1 : 0)
  );
}

interface PreferenceFormProps {
  meta: Meta;
  values: FormValues;
  onChange: (values: FormValues) => void;
  onSubmit: () => void;
  submitting: boolean;
  /** Hide the "Your preferences" heading (the mobile drawer has its own). */
  showHeading?: boolean;
}

export function PreferenceForm({
  meta,
  values,
  onChange,
  onSubmit,
  submitting,
  showHeading = true,
}: PreferenceFormProps) {
  const set = <K extends keyof FormValues>(key: K, value: FormValues[K]) =>
    onChange({ ...values, [key]: value });

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    onSubmit();
  };

  return (
    <form onSubmit={handleSubmit} aria-label="Your preferences" className="flex flex-1 flex-col gap-5">
      {showHeading ? (
        <div>
          <h2 className="text-headline-sm font-semibold text-on-surface">Your preferences</h2>
          <p className="mt-0.5 text-body-md text-on-surface-secondary">Tell us what you fancy.</p>
        </div>
      ) : null}

      <SearchSelect
        label="Neighbourhood"
        options={meta.locations}
        value={values.location}
        onChange={(location) => set("location", location)}
        placeholder="Search neighbourhood…"
        emptyText="No neighbourhood matches"
      />

      <SegmentedControl
        label="Budget for two"
        options={meta.budgets.map((b) => ({ value: b.value, label: b.label }))}
        value={values.budget}
        onChange={(budget) => set("budget", budget)}
        hint={meta.budgets.map((b) => `${b.label}: ${b.range}`).join(" · ")}
      />

      <MultiSearchSelect
        label="Cuisines"
        options={meta.cuisines}
        value={values.cuisines}
        onChange={(cuisines) => set("cuisines", cuisines)}
        placeholder="Any cuisine"
        emptyText="No cuisine matches"
      />

      <RatingSlider
        label="Minimum rating"
        value={values.minRating}
        onChange={(minRating) => set("minRating", minRating)}
      />

      <FilterPills
        label="Nice to have"
        options={meta.quick_picks}
        value={values.picks}
        onChange={(picks) => set("picks", picks)}
      />

      <TextField
        label="Anything else?"
        value={values.extra}
        onChange={(extra) => set("extra", extra)}
        maxLength={meta.max_extra_chars}
        placeholder="e.g. quiet, good for a date"
      />

      <ToggleSwitch
        label="Include new / unrated places"
        checked={values.includeUnrated}
        onChange={(includeUnrated) => set("includeUnrated", includeUnrated)}
      />

      <div className="mt-auto pt-2">
        <PrimaryButton type="submit" loading={submitting} disabled={submitting || !values.location}>
          {submitting ? "Finding the best spots…" : "Get recommendations"}
        </PrimaryButton>
      </div>
    </form>
  );
}
