// The app's colour themes. The CSS tokens for each live in app/globals.css under [data-theme].

export const THEMES = [
  { id: "dark", label: "Dark", canvas: "#131011", accent: "#e23744" },
  { id: "light", label: "Light", canvas: "#f7f4f0", accent: "#c81e33" },
  { id: "masala", label: "Masala", canvas: "#1b130e", accent: "#f0a020" },
  { id: "coffee", label: "Filter Coffee", canvas: "#f3e9dc", accent: "#8a4b22" },
] as const;

export type ThemeId = (typeof THEMES)[number]["id"];

export const THEME_STORAGE_KEY = "table-finder-theme";
export const DEFAULT_THEME: ThemeId = "dark";

export function isThemeId(value: unknown): value is ThemeId {
  return THEMES.some((theme) => theme.id === value);
}

/**
 * Runs in <head> before the first paint: the saved theme, else the system light/dark setting.
 * Without it the page would flash the default theme before React loads.
 */
export const THEME_INIT_SCRIPT = `(function(){try{var t=localStorage.getItem(${JSON.stringify(
  THEME_STORAGE_KEY,
)});if(${JSON.stringify(THEMES.map((t) => t.id))}.indexOf(t)<0)t=matchMedia("(prefers-color-scheme: light)").matches?"light":"dark";document.documentElement.setAttribute("data-theme",t)}catch(e){}})()`;
