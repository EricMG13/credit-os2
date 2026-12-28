import { useCallback, useEffect, useState } from "react";

export type ThemeChoice = "system" | "light" | "dark" | "dim";
type ResolvedTheme = "light" | "dark" | "dim";

const THEME_KEY = "credit-os:theme";
const DARK_QUERY = "(prefers-color-scheme: dark)";
const CHOICES: readonly ThemeChoice[] = ["system", "light", "dark", "dim"];

export function readPreference(key: string) {
  try {
    return window.localStorage.getItem(key);
  } catch (error) {
    console.warn(`Could not read display preference ${key}`, error);
    return null;
  }
}

export function writePreference(key: string, value: string) {
  try {
    window.localStorage.setItem(key, value);
  } catch (error) {
    // Fail open if storage quota or privacy mode rejects writes; keep in-memory toggle working.
    console.warn(`Could not save display preference ${key}`, error);
  }
}

function readChoice(): ThemeChoice {
  const stored = readPreference(THEME_KEY);
  return CHOICES.find((choice) => choice === stored) ?? "light";
}

function resolve(choice: ThemeChoice, systemDark: boolean): ResolvedTheme {
  if (choice === "system") return systemDark ? "dark" : "light";
  return choice;
}

/** The stored theme choice (light when none is stored), applied to <html data-theme>; "system" follows the OS while chosen. */
export function useTheme(): [ThemeChoice, (choice: ThemeChoice) => void] {
  const [choice, setChoice] = useState<ThemeChoice>(readChoice);

  useEffect(() => {
    // Every browser has matchMedia; a bare DOM (a test renderer) has none and reads as a light OS.
    const query = typeof window.matchMedia === "function" ? window.matchMedia(DARK_QUERY) : null;
    const apply = () => {
      document.documentElement.dataset.theme = resolve(choice, query?.matches ?? false);
    };
    apply();
    if (choice !== "system" || !query) return;
    query.addEventListener("change", apply);
    return () => {
      query.removeEventListener("change", apply);
    };
  }, [choice]);

  const choose = useCallback((next: ThemeChoice) => {
    writePreference(THEME_KEY, next);
    setChoice(next);
  }, []);
  return [choice, choose];
}
