/** Keyboard shortcuts for the front desk: ← / → change day, T today, N new booking,
 * / search clients, Esc closes the side panel. Elements opt in with data-shortcut. */

export type Shortcut = "prev" | "next" | "today" | "new" | "search" | "close";

interface KeyLike {
  key: string;
  altKey?: boolean;
  ctrlKey?: boolean;
  metaKey?: boolean;
  target?: EventTarget | null;
}

export function isTyping(target: EventTarget | null | undefined): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (target.isContentEditable) return true;
  return ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName);
}

export function keyToShortcut(event: KeyLike): Shortcut | null {
  if (event.key === "Escape") return "close";
  if (event.altKey || event.ctrlKey || event.metaKey || isTyping(event.target)) return null;
  switch (event.key) {
    case "ArrowLeft":
      return "prev";
    case "ArrowRight":
      return "next";
    case "t":
    case "T":
      return "today";
    case "n":
    case "N":
      return "new";
    case "/":
      return "search";
    default:
      return null;
  }
}

export function runShortcut(shortcut: Shortcut, root: Document = document): boolean {
  if (shortcut === "close") {
    const panel = root.getElementById("panel");
    if (panel instanceof HTMLDialogElement && panel.open) {
      panel.close();
      return true;
    }
    return false;
  }
  const target = root.querySelector<HTMLElement>(`[data-shortcut="${shortcut}"]`);
  if (!target) return false;
  if (target instanceof HTMLInputElement) target.focus();
  else target.click();
  return true;
}

export function installShortcuts(root: Document = document): void {
  root.addEventListener("keydown", (event) => {
    const shortcut = keyToShortcut(event);
    if (shortcut && runShortcut(shortcut, root)) event.preventDefault();
  });
}
