/**
 * Theme hook for the Black-Glass Dark / Daylight Light dual-theme shell.
 *
 * The initial value comes from `localStorage` (seeded by the blocking inline
 * script in `index.html`), falling back to the `.dark` class already present on
 * `<html>`. Every change persists the choice and toggles the class before the
 * browser paints the next frame.
 */

import { useCallback, useEffect, useState } from "react";

export type Theme = "dark" | "light";

export const THEME_STORAGE_KEY = "quantloom-theme";

/** Resolve the theme to render on first paint. */
export function resolveInitialTheme(): Theme {
  try {
    const stored = window.localStorage.getItem(THEME_STORAGE_KEY);
    if (stored === "dark" || stored === "light") return stored;
  } catch {
    // localStorage can be unavailable (private mode / blocked storage).
  }
  if (typeof document !== "undefined" && document.documentElement.classList.contains("dark")) {
    return "dark";
  }
  return "dark";
}

export interface UseThemeResult {
  theme: Theme;
  setTheme: (next: Theme) => void;
  toggleTheme: () => void;
}

export function useTheme(): UseThemeResult {
  const [theme, setThemeState] = useState<Theme>(resolveInitialTheme);

  useEffect(() => {
    const root = document.documentElement;
    root.classList.toggle("dark", theme === "dark");
    root.dataset.theme = theme;
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, theme);
    } catch {
      // Ignore storage write failures; the class toggle still applies.
    }
  }, [theme]);

  const setTheme = useCallback((next: Theme) => {
    setThemeState(next);
  }, []);

  const toggleTheme = useCallback(() => {
    setThemeState((current) => (current === "dark" ? "light" : "dark"));
  }, []);

  return { theme, setTheme, toggleTheme };
}
