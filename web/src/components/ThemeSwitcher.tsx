"use client";

import { Listbox, ListboxButton, ListboxOption, ListboxOptions } from "@headlessui/react";
import { Check, Palette } from "lucide-react";
import { useEffect, useSyncExternalStore } from "react";

import { isThemeId, THEME_STORAGE_KEY, THEMES, type ThemeId } from "@/lib/theme";

// The <html data-theme> attribute is the source of truth: the inline script in the layout sets
// it before paint, and this component reads and changes it.
function subscribe(onChange: () => void): () => void {
  const observer = new MutationObserver(onChange);
  observer.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
  return () => observer.disconnect();
}

function readTheme(): ThemeId | null {
  const value = document.documentElement.dataset.theme;
  return isThemeId(value) ? value : null;
}

export function setTheme(id: ThemeId): void {
  document.documentElement.dataset.theme = id;
  try {
    localStorage.setItem(THEME_STORAGE_KEY, id);
  } catch {
    // Storage blocked (private mode): the choice lasts for this page only.
  }
}

export function ThemeSwitcher() {
  // null on the server and during hydration, so the markup matches; then the real theme.
  const theme = useSyncExternalStore(subscribe, readTheme, () => null);
  const current = THEMES.find((t) => t.id === theme);

  // Keep the mobile browser bar in the theme's colour.
  useEffect(() => {
    if (!current) return;
    document.querySelector('meta[name="theme-color"]')?.setAttribute("content", current.canvas);
  }, [current]);

  return (
    <Listbox value={theme ?? undefined} onChange={setTheme}>
      <ListboxButton
        aria-label={current ? `Theme: ${current.label}` : "Theme"}
        className="inline-flex size-11 shrink-0 cursor-pointer items-center justify-center rounded-full border border-border bg-surface text-on-surface-secondary transition-[color,border-color,transform] duration-150 ease-(--ease-state) hover:-translate-y-px hover:border-border-strong hover:text-on-surface active:translate-y-0 active:scale-95 data-open:border-accent data-open:text-accent"
      >
        <Palette className="size-5" aria-hidden />
      </ListboxButton>
      <ListboxOptions
        anchor="bottom end"
        transition
        className="z-50 w-52 rounded-md border border-border bg-surface-raised p-1 shadow-xl shadow-shade [--anchor-gap:8px] transition duration-150 ease-(--ease-enter) focus:outline-none data-closed:-translate-y-1 data-closed:opacity-0"
      >
        {THEMES.map((option) => (
          <ListboxOption
            key={option.id}
            value={option.id}
            className="group flex min-h-11 cursor-pointer items-center gap-3 rounded-sm px-3 py-2 text-body-md text-on-surface select-none data-focus:bg-border"
          >
            <Swatch canvas={option.canvas} accent={option.accent} />
            <span className="flex-1">{option.label}</span>
            <Check className="size-4 text-accent opacity-0 group-data-selected:opacity-100" aria-hidden />
          </ListboxOption>
        ))}
      </ListboxOptions>
    </Listbox>
  );
}

/** The theme's ground with its accent inset, so each option previews itself in any theme. */
function Swatch({ canvas, accent }: { canvas: string; accent: string }) {
  return (
    <span
      aria-hidden
      className="relative inline-flex size-6 shrink-0 items-center justify-center rounded-full ring-1 ring-border-strong"
      style={{ background: canvas }}
    >
      <span className="size-2.5 rounded-full" style={{ background: accent }} />
    </span>
  );
}
