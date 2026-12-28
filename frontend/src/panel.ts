/** The appointment side panel is a <dialog>. htmx swaps content into #panel-body;
 * this opens the dialog when content arrives and closes it on request. */

export function openPanel(root: Document = document): void {
  const panel = root.getElementById("panel");
  if (panel instanceof HTMLDialogElement && !panel.open) {
    if (typeof panel.showModal === "function") panel.showModal();
    else panel.setAttribute("open", "");
  }
}

export function closePanel(root: Document = document): void {
  const panel = root.getElementById("panel");
  if (panel instanceof HTMLDialogElement && panel.open) {
    if (typeof panel.close === "function") panel.close();
    else panel.removeAttribute("open");
  }
}

export function installPanel(root: Document = document): void {
  root.body.addEventListener("htmx:afterSwap", (event) => {
    const target = (event as CustomEvent<{ target?: Element }>).detail.target;
    if (target?.id === "panel-body") openPanel(root);
  });
  root.body.addEventListener("close-panel", () => {
    closePanel(root);
  });
  root.addEventListener("click", (event) => {
    const el = event.target;
    if (el instanceof Element && el.closest("[data-close-panel]")) closePanel(root);
    // Clicking the backdrop (the dialog element itself) closes it too.
    if (el instanceof HTMLDialogElement && el.id === "panel") closePanel(root);
  });
  const auto = root.querySelector<HTMLElement>("[data-open-panel]");
  if (auto?.dataset.openPanel) {
    auto.click();
  }
}
