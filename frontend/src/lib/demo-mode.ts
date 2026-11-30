/** URL query switch & guest client identity helpers for demo/trial mode. */

const DEMO_CLIENT_ID_KEY = "athena_demo_client_id";
export const DEMO_JWT_STORAGE_KEY = "athena_demo_jwt";

const TRUTHY_VALUES = new Set(["1", "true", "on", "yes"]);
const FALSY_VALUES = new Set(["0", "false", "off", "no"]);

/**
 * Parse `?demo=1` (or `?trial=1` / `?guest=1`) from URL search string.
 * Returns true only when explicitly enabled; missing or falsy values return false.
 */
export function parseDemoSwitchFromSearch(search: string): boolean {
  const params = new URLSearchParams(search);
  for (const key of ["demo", "trial", "guest"]) {
    const raw = params.get(key);
    if (raw === null) continue;
    const normalized = raw.trim().toLowerCase();
    if (TRUTHY_VALUES.has(normalized)) return true;
    if (FALSY_VALUES.has(normalized)) return false;
  }
  return false;
}

/** Update browser URL query switch without reloading the page. */
export function setDemoUrlSwitch(enabled: boolean): void {
  if (typeof window === "undefined") return;
  const url = new URL(window.location.href);
  if (enabled) {
    url.searchParams.set("demo", "1");
  } else {
    url.searchParams.delete("demo");
    url.searchParams.delete("trial");
    url.searchParams.delete("guest");
  }
  window.history.replaceState({}, "", `${url.pathname}${url.search}${url.hash}`);
}

function generateRandomId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID().replace(/-/g, "").slice(0, 12);
  }
  return Math.random().toString(36).slice(2, 14);
}

/** Get or create a persistent guest client ID for backend demo workspace isolation. */
export function getOrCreateDemoClientId(): string {
  if (typeof window === "undefined") return "demo_ssr";
  const existing = window.localStorage.getItem(DEMO_CLIENT_ID_KEY);
  if (existing && existing.length >= 4) return existing;
  const created = `guest_${generateRandomId()}`;
  window.localStorage.setItem(DEMO_CLIENT_ID_KEY, created);
  return created;
}

/** Rotate guest client ID when the user clicks "重置体验数据". */
export function rotateDemoClientId(): string {
  const next = `guest_${generateRandomId()}`;
  if (typeof window !== "undefined") {
    window.localStorage.setItem(DEMO_CLIENT_ID_KEY, next);
    window.sessionStorage.removeItem(DEMO_JWT_STORAGE_KEY);
  }
  return next;
}
