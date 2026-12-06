import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { THEME_INIT_SCRIPT, THEME_STORAGE_KEY } from "@/lib/theme";

import { ThemeSwitcher } from "./ThemeSwitcher";

const html = document.documentElement;

beforeEach(() => {
  html.dataset.theme = "dark";
  localStorage.clear();
});

afterEach(() => {
  delete html.dataset.theme;
});

describe("ThemeSwitcher", () => {
  it("names the current theme", async () => {
    render(<ThemeSwitcher />);
    expect(await screen.findByRole("button", { name: "Theme: Dark" })).toBeInTheDocument();
  });

  it("applies and remembers the chosen theme", async () => {
    const user = userEvent.setup();
    render(<ThemeSwitcher />);
    await user.click(await screen.findByRole("button", { name: "Theme: Dark" }));
    await user.click(screen.getByRole("option", { name: "Filter Coffee" }));

    expect(html.dataset.theme).toBe("coffee");
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("coffee");
    await waitFor(() => expect(screen.getByRole("button", { name: "Theme: Filter Coffee" })).toBeInTheDocument());
  });

  it("follows a theme change made elsewhere", async () => {
    render(<ThemeSwitcher />);
    html.dataset.theme = "masala";
    expect(await screen.findByRole("button", { name: "Theme: Masala" })).toBeInTheDocument();
  });
});

describe("theme init script", () => {
  const run = () => new Function(THEME_INIT_SCRIPT)();

  it("restores a saved theme", () => {
    localStorage.setItem(THEME_STORAGE_KEY, "masala");
    run();
    expect(html.dataset.theme).toBe("masala");
  });

  it("falls back to the system setting for a missing or unknown value", () => {
    localStorage.setItem(THEME_STORAGE_KEY, "violet");
    window.matchMedia = ((query: string) => ({ matches: query.includes("light") })) as typeof window.matchMedia;
    run();
    expect(html.dataset.theme).toBe("light");
  });
});
