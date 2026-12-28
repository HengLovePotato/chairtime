/** Small, accessible toasts. The server sends them through the `HX-Trigger` response header
 * (`{"toast": {"message": "...", "level": "success"}}`) or renders Django messages into
 * `#toasts[data-messages]` on full page loads. */

export type ToastLevel = "success" | "error" | "info";

export interface ToastDetail {
  message: string;
  level?: ToastLevel;
}

const STYLES: Record<ToastLevel, string> = {
  success: "border-emerald-200 bg-emerald-50 text-emerald-900",
  error: "border-rose-200 bg-rose-50 text-rose-900",
  info: "border-plum-200 bg-plum-50 text-plum-900",
};

export function normaliseLevel(level: string | undefined): ToastLevel {
  if (level === "error" || level === "info" || level === "success") return level;
  if (level === "warning") return "error";
  return "info";
}

export function showToast(
  detail: ToastDetail,
  root: Document = document,
  ttlMs = 4500,
): HTMLElement {
  let container = root.getElementById("toasts");
  if (!container) {
    container = root.createElement("div");
    container.id = "toasts";
    root.body.append(container);
  }
  const level = normaliseLevel(detail.level);
  const toast = root.createElement("div");
  toast.setAttribute("role", level === "error" ? "alert" : "status");
  toast.className = `pointer-events-auto rounded-xl border px-4 py-3 text-sm font-medium shadow-lg ${STYLES[level]}`;
  toast.textContent = detail.message;
  container.append(toast);
  if (ttlMs > 0) {
    window.setTimeout(() => {
      toast.remove();
    }, ttlMs);
  }
  return toast;
}

export function flushInitialMessages(root: Document = document): number {
  const container = root.getElementById("toasts");
  const raw = container?.dataset.messages;
  if (!container || !raw) return 0;
  delete container.dataset.messages;
  let messages: unknown;
  try {
    messages = JSON.parse(raw);
  } catch {
    return 0;
  }
  if (!Array.isArray(messages)) return 0;
  let shown = 0;
  for (const item of messages as unknown[]) {
    if (item && typeof item === "object" && typeof (item as ToastDetail).message === "string") {
      showToast(item as ToastDetail, root);
      shown += 1;
    }
  }
  return shown;
}

export function installToasts(root: Document = document): void {
  root.body.addEventListener("toast", (event) => {
    const detail = (event as CustomEvent<ToastDetail>).detail;
    if (typeof detail.message === "string") showToast(detail, root);
  });
  flushInitialMessages(root);
}
