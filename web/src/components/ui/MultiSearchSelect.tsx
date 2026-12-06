"use client";

import {
  Combobox,
  ComboboxInput,
  ComboboxOption,
  ComboboxOptions,
  Field,
  Label,
} from "@headlessui/react";
import { Check, X } from "lucide-react";
import { useMemo, useState } from "react";

import { filterOptions } from "./SearchSelect";
import { optionClass, optionsPanelClass } from "./styles";

interface MultiSearchSelectProps {
  label: string;
  options: string[];
  value: string[];
  onChange: (value: string[]) => void;
  placeholder?: string;
  emptyText?: string;
}

/** Searchable multi select whose choices show as removable chips (e.g. cuisines). */
export function MultiSearchSelect({
  label,
  options,
  value,
  onChange,
  placeholder = "Search…",
  emptyText = "No matches",
}: MultiSearchSelectProps) {
  const [query, setQuery] = useState("");
  const filtered = useMemo(() => filterOptions(options, query), [options, query]);

  const remove = (item: string) => onChange(value.filter((v) => v !== item));

  return (
    <Field className="flex flex-col gap-1.5">
      <Label className="text-label-md font-medium text-on-surface">{label}</Label>
      <Combobox
        multiple
        value={value}
        onChange={(next: string[]) => {
          onChange(next);
          setQuery("");
        }}
        onClose={() => setQuery("")}
        immediate
      >
        <div className="flex min-h-11 flex-wrap items-center gap-1.5 rounded-md border border-border bg-surface-raised px-2.5 py-1.5 transition-colors duration-120 focus-within:border-accent focus-within:ring-2 focus-within:ring-accent/40 hover:border-border-strong">
          {value.map((item) => (
            <span
              key={item}
              className="inline-flex items-center gap-1 rounded-full border border-border bg-surface py-0.5 pr-1 pl-2.5 text-label-md font-medium text-on-surface"
            >
              {item}
              <button
                type="button"
                onClick={() => remove(item)}
                aria-label={`Remove ${item}`}
                className="inline-flex size-5 items-center justify-center rounded-full text-on-surface-secondary hover:bg-border hover:text-on-surface"
              >
                <X className="size-3.5" aria-hidden />
              </button>
            </span>
          ))}
          <ComboboxInput
            className="min-w-24 flex-1 bg-transparent py-1 text-label-md text-on-surface placeholder:text-on-surface-secondary focus:outline-none"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Backspace" && query === "" && value.length > 0) {
                remove(value[value.length - 1]);
              }
            }}
            placeholder={value.length ? "Add cuisine…" : placeholder}
            autoComplete="off"
          />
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
                <Check
                  className="size-4 shrink-0 text-accent opacity-0 group-data-selected:opacity-100"
                  aria-hidden
                />
              </ComboboxOption>
            ))
          )}
        </ComboboxOptions>
      </Combobox>
    </Field>
  );
}
