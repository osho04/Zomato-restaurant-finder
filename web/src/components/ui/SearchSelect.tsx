"use client";

import {
  Combobox,
  ComboboxButton,
  ComboboxInput,
  ComboboxOption,
  ComboboxOptions,
  Field,
  Label,
} from "@headlessui/react";
import { Check, ChevronDown, Search } from "lucide-react";
import { useMemo, useState } from "react";

import { optionClass, optionsPanelClass } from "./styles";

interface SearchSelectProps {
  label: string;
  options: string[];
  value: string | null;
  onChange: (value: string) => void;
  placeholder?: string;
  emptyText?: string;
}

/** Searchable single select (e.g. the neighbourhood picker). */
export function SearchSelect({
  label,
  options,
  value,
  onChange,
  placeholder = "Search…",
  emptyText = "No matches",
}: SearchSelectProps) {
  const [query, setQuery] = useState("");
  const filtered = useMemo(() => filterOptions(options, query), [options, query]);

  return (
    <Field className="flex flex-col gap-1.5">
      <Label className="text-label-md font-medium text-on-surface">{label}</Label>
      <Combobox
        value={value}
        onChange={(next: string | null) => next && onChange(next)}
        onClose={() => setQuery("")}
        immediate
      >
        <div className="relative flex items-center">
          <Search
            className="pointer-events-none absolute left-3 size-4.5 text-on-surface-secondary"
            aria-hidden
          />
          <ComboboxInput
            className="w-full rounded-md border border-border bg-surface-raised py-2.5 pr-9 pl-9 text-body-md text-on-surface transition-colors duration-120 placeholder:text-on-surface-secondary hover:border-border-strong focus:border-accent focus:outline-none data-focus:ring-2 data-focus:ring-accent/40"
            displayValue={(item: string | null) => item ?? ""}
            onChange={(event) => setQuery(event.target.value)}
            placeholder={placeholder}
            autoComplete="off"
          />
          <ComboboxButton className="absolute right-1.5 rounded-full p-1.5 text-on-surface-secondary hover:text-on-surface">
            <ChevronDown className="size-4.5" aria-hidden />
          </ComboboxButton>
        </div>
        <ComboboxOptions anchor="bottom start" className={optionsPanelClass}>
          {filtered.length === 0 ? (
            <div className="px-3 py-2 text-label-md text-on-surface-secondary">{emptyText}</div>
          ) : (
            filtered.map((option) => (
              <ComboboxOption
                // Keyed by the query too: Headless UI orders options by registration, so they
                // must re-register in display order for Enter to pick the first visible match.
                key={`${query}|${option}`}
                value={option}
                className={optionClass}
              >
                <span className="truncate">{option}</span>
                <Check className="size-4 shrink-0 text-accent opacity-0 group-data-selected:opacity-100" aria-hidden />
              </ComboboxOption>
            ))
          )}
        </ComboboxOptions>
      </Combobox>
    </Field>
  );
}

/** Case-insensitive; options that start with the query come first. */
export function filterOptions(options: string[], query: string): string[] {
  const needle = query.trim().toLowerCase();
  if (!needle) return options;
  const starts: string[] = [];
  const contains: string[] = [];
  for (const option of options) {
    const haystack = option.toLowerCase();
    if (haystack.startsWith(needle)) starts.push(option);
    else if (haystack.includes(needle)) contains.push(option);
  }
  return [...starts, ...contains];
}

