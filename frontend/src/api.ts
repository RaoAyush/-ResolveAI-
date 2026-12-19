import type { components } from "./types";
import { QueryClient } from "@tanstack/react-query";
export const client = new QueryClient({
  defaultOptions: { queries: { retry: false } },
});
export type Session = components["schemas"]["Tokens"];
let token = "";
let pending: Promise<Session> | undefined;
export function setToken(value: string) {
  token = value;
}
export function renew(): Promise<Session> {
  return (pending ??= request<Session>("/auth/refresh", {}, false)
    .then((s) => {
      setToken(s.access_token);
      return s;
    })
    .finally(() => (pending = undefined)));
}
export async function request<T>(
  path: string,
  data?: unknown,
  retry = true,
  method = "POST",
): Promise<T> {
  const r = await fetch("/api/v1" + path, {
    method: data ? method : "GET",
    body:
      data instanceof FormData ? data : data ? JSON.stringify(data) : undefined,
    headers: {
      ...(data instanceof FormData
        ? {}
        : { "Content-Type": "application/json" }),
      ...(token ? { Authorization: "Bearer " + token } : {}),
    },
  });
  if (r.status === 401 && retry && !path.startsWith("/auth/")) {
    try {
      await renew();
    } catch {
      window.dispatchEvent(new Event("expired"));
      throw Error("Session expired");
    }
    return request<T>(path, data, false, method);
  }
  const body = await r.json();
  if (!r.ok) throw Error(body.message || "Request failed.");
  return body;
}
export function money(value: number, currency: string) {
  return new Intl.NumberFormat("en-IN", { style: "currency", currency }).format(
    value / 100,
  );
}
