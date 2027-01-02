import { randomId } from "../../packages/editor-core/random";
import createClient from "openapi-fetch";
import type { paths } from "./generated";
export const client = createClient<paths>();
let csrf = "";
export class Failure extends Error {
  constructor(
    public status: number,
    message: string,
    public details: Record<string, number>,
  ) {
    super(message);
  }
}
export async function api(
  path: string,
  method = "GET",
  body?: unknown,
  key = randomId(),
) {
  const headers = new Headers({ "X-CSRF-Token": csrf, "Idempotency-Key": key });
  if (body && !(body instanceof FormData))
    headers.set("Content-Type", "application/json");
  const r = await fetch("/api/" + path, {
    method,
    headers,
    body: body instanceof FormData ? body : JSON.stringify(body),
  });
  if (r.status === 204) return;
  if (r.ok && r.headers.get("Content-Type") === "application/zip")
    return r.blob();
  const data = await r.json();
  if (!r.ok)
    throw new Failure(
      r.status,
      data.error?.message || "操作失败",
      data.error?.details || {},
    );
  if (data.csrf_token) csrf = data.csrf_token;
  return data;
}
