/** Booking forms: enable the submit button and fill the summary once a time and client are
 * chosen. Works on any form marked data-slot-picker. */

export function summarise(form: HTMLFormElement): { ready: boolean; text: string } {
  const slot = form.querySelector<HTMLInputElement>('input[name="slot"]:checked');
  const clientChoice = form.querySelector<HTMLInputElement>('input[name="client"]:checked');
  const newClient = form.querySelector<HTMLInputElement>('input[name="new_first_name"]');
  const needsClient = form.dataset.needsClient === "1";
  const hasClient = !needsClient || Boolean(clientChoice) || Boolean(newClient?.value.trim());
  if (!slot) return { ready: false, text: "Pick a time to continue." };
  const label = slot.dataset.label ?? slot.value;
  if (!hasClient) return { ready: false, text: `${label} — now choose the client.` };
  return { ready: true, text: label };
}

export function refresh(form: HTMLFormElement): void {
  const { ready, text } = summarise(form);
  const button = form.querySelector<HTMLButtonElement>("[data-submit]");
  if (button) button.disabled = !ready;
  const summary = form.querySelector<HTMLElement>("[data-summary]");
  if (summary) summary.textContent = text;
}

export function installSlotPickers(root: Document = document): void {
  const update = (event: Event) => {
    const form = (event.target as Element | null)?.closest<HTMLFormElement>(
      "form[data-slot-picker]",
    );
    if (form) refresh(form);
  };
  root.addEventListener("change", update);
  root.addEventListener("input", update);
  root.body.addEventListener("htmx:afterSettle", () => {
    root.querySelectorAll<HTMLFormElement>("form[data-slot-picker]").forEach(refresh);
  });
  root.querySelectorAll<HTMLFormElement>("form[data-slot-picker]").forEach(refresh);
}
