"use client";

import { Field, Label, Radio, RadioGroup, Switch } from "@headlessui/react";
import { Check } from "lucide-react";
import { useId, type ReactNode } from "react";

import { cn } from "@/lib/cn";

// ---------------------------------------------------------------- SegmentedControl

interface SegmentedOption<T extends string> {
  value: T;
  label: string;
}

/** Pill track with one filled option; arrow keys move between options. */
export function SegmentedControl<T extends string>({
  label,
  options,
  value,
  onChange,
  hint,
}: {
  label: string;
  options: SegmentedOption<T>[];
  value: T;
  onChange: (value: T) => void;
  hint?: ReactNode;
}) {
  return (
    <RadioGroup value={value} onChange={onChange} aria-label={label} className="flex flex-col gap-1.5">
      <span className="text-label-md font-medium text-on-surface" aria-hidden>
        {label}
      </span>
      <div
        className="grid rounded-full border border-border bg-surface-raised p-1"
        style={{ gridTemplateColumns: `repeat(${options.length}, minmax(0, 1fr))` }}
      >
        {options.map((option) => (
          <Radio
            key={option.value}
            value={option.value}
            className="cursor-pointer rounded-full px-3 py-1.5 text-center text-label-md font-medium text-on-surface-secondary transition-colors duration-120 select-none hover:text-on-surface data-checked:bg-accent data-checked:font-semibold data-checked:text-on-accent data-focus:outline-2 data-focus:outline-offset-2 data-focus:outline-accent"
          >
            {option.label}
          </Radio>
        ))}
      </div>
      {hint ? <p className="text-label-sm text-on-surface-secondary tabular-nums">{hint}</p> : null}
    </RadioGroup>
  );
}

// ---------------------------------------------------------------- ToggleSwitch

export function ToggleSwitch({
  label,
  checked,
  onChange,
}: {
  label: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
}) {
  return (
    <Field className="flex items-center justify-between gap-4 py-1">
      <Label className="cursor-pointer text-body-md text-on-surface">{label}</Label>
      <Switch
        checked={checked}
        onChange={onChange}
        className="group relative inline-flex h-6 w-11 shrink-0 cursor-pointer items-center rounded-full border border-border bg-surface-raised transition-colors duration-120 data-checked:border-transparent data-checked:bg-accent data-focus:outline-2 data-focus:outline-offset-2 data-focus:outline-accent"
      >
        <span className="inline-block size-5 translate-x-0.5 rounded-full bg-on-surface transition-transform duration-120 group-data-checked:translate-x-5" />
      </Switch>
    </Field>
  );
}

// ---------------------------------------------------------------- FilterPills

/** Multi-select toggle pills (aria-pressed buttons). */
export function FilterPills({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: string[];
  value: string[];
  onChange: (value: string[]) => void;
}) {
  const id = useId();
  const toggle = (option: string) =>
    onChange(value.includes(option) ? value.filter((v) => v !== option) : [...value, option]);

  return (
    <div role="group" aria-labelledby={id} className="flex flex-col gap-2">
      <span id={id} className="text-label-md font-medium text-on-surface">
        {label}
      </span>
      <div className="flex flex-wrap gap-2">
        {options.map((option) => {
          const pressed = value.includes(option);
          return (
            <button
              key={option}
              type="button"
              aria-pressed={pressed}
              onClick={() => toggle(option)}
              className={cn(
                "inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-label-md font-medium transition-colors duration-120",
                pressed
                  ? "border-accent bg-accent-tint text-on-accent-tint"
                  : "border-border bg-surface-raised text-on-surface-secondary hover:text-on-surface",
              )}
            >
              {pressed ? <Check className="size-3.5 text-accent" aria-hidden /> : null}
              {option}
            </button>
          );
        })}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- RatingSlider

export function RatingSlider({
  label,
  value,
  onChange,
}: {
  label: string;
  value: number;
  onChange: (value: number) => void;
}) {
  const id = useId();
  const shown = value === 0 ? "Any" : value.toFixed(1);
  return (
    <div className="flex flex-col gap-2">
      <div className="flex items-center justify-between">
        <label htmlFor={id} className="text-label-md font-medium text-on-surface">
          {label}
        </label>
        <output htmlFor={id} className="text-label-md font-semibold text-on-surface tabular-nums">
          {shown}
        </output>
      </div>
      <input
        id={id}
        type="range"
        min={0}
        max={5}
        step={0.1}
        value={value}
        onChange={(event) => onChange(Number(event.target.value))}
        aria-valuetext={value === 0 ? "Any rating" : `${value.toFixed(1)} stars or more`}
        className="range-input w-full"
        style={{ "--fill": `${(value / 5) * 100}%` } as React.CSSProperties}
      />
      <div className="flex justify-between text-label-sm text-on-surface-secondary tabular-nums">
        <span>0.0 (Any)</span>
        <span>5.0</span>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- TextField

export function TextField({
  label,
  value,
  onChange,
  maxLength,
  placeholder,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  maxLength: number;
  placeholder?: string;
}) {
  const id = useId();
  const counterId = `${id}-count`;
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex items-center justify-between">
        <label htmlFor={id} className="text-label-md font-medium text-on-surface">
          {label}
        </label>
        <span id={counterId} className="text-label-sm text-on-surface-secondary tabular-nums">
          {value.length} / {maxLength}
        </span>
      </div>
      <input
        id={id}
        type="text"
        value={value}
        maxLength={maxLength}
        onChange={(event) => onChange(event.target.value)}
        placeholder={placeholder}
        aria-describedby={counterId}
        autoComplete="off"
        className="w-full rounded-md border border-border bg-surface-raised px-3.5 py-2.5 text-body-md text-on-surface transition-colors duration-120 placeholder:text-on-surface-secondary hover:border-border-strong focus:border-accent focus:ring-2 focus:ring-accent/40 focus:outline-none"
      />
    </div>
  );
}
