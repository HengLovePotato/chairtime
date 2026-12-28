/** Forms marked data-autosubmit submit themselves when a field changes (e.g. the day picker),
 * so no inline onchange handlers are needed. */

export function installAutoSubmit(root: Document = document): void {
  root.addEventListener("change", (event) => {
    const target = event.target;
    if (!(target instanceof HTMLInputElement || target instanceof HTMLSelectElement)) return;
    const form = target.closest<HTMLFormElement>("form[data-autosubmit]");
    if (form) form.requestSubmit();
  });
}
