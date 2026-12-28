function csrfToken(): string {
  const m = document.cookie.match(/(?:^|; )jl_csrf=([^;]*)/);
  return m ? decodeURIComponent(m[1]) : "";
}

function headers(extra?: Record<string, string>): Record<string, string> {
  return {
    "Content-Type": "application/json",
    "X-CSRF-Token": csrfToken(),
    ...extra,
  };
}

async function request<T>(
  method: string,
  path: string,
  body?: unknown,
): Promise<T> {
  const res = await fetch(path, {
    method,
    credentials: "same-origin",
    headers: headers(),
    ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
  });
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    if (res.status === 401) {
      window.dispatchEvent(new CustomEvent("jlm:session-expired"));
    }
    throw new Error(`${res.status} ${res.statusText}: ${text}`);
  }
  if (res.status === 204 || res.headers.get("content-length") === "0") {
    return undefined as unknown as T;
  }
  return res.json() as Promise<T>;
}

export const api = {
  get: <T>(path: string) => request<T>("GET", path),
  post: <T>(path: string, body?: unknown) => request<T>("POST", path, body),
  put: <T>(path: string, body?: unknown) => request<T>("PUT", path, body),
  patch: <T>(path: string, body?: unknown) => request<T>("PATCH", path, body),
  delete: <T>(path: string) => request<T>("DELETE", path),
  blob: (path: string) =>
    fetch(path, {
      method: "GET",
      credentials: "same-origin",
      headers: { "X-CSRF-Token": csrfToken() },
    }).then(async (res) => {
      if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
      return res.blob();
    }),
};

export async function logout(): Promise<void> {
  try {
    const res = await fetch("/auth/logout", {
      method: "POST",
      credentials: "same-origin",
      headers: { "X-CSRF-Token": csrfToken(), "Accept": "application/json" },
    });
    if (res.ok) {
      const data = await res.json() as { redirect_url?: string };
      window.location.href = data.redirect_url ?? "/";
      return;
    }
    console.warn("[logout] BFF returned", res.status, "— navigating to /");
  } catch {
    console.warn("[logout] network error — navigating anyway");
  }
  window.location.href = "/";
}
