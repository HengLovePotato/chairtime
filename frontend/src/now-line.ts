/** The orange "now" line on the day sheet. The grid carries its UTC start and length in
 * minutes as data attributes, so this works in any salon time zone. */

export function nowOffsetMinutes(
  gridStartIso: string,
  totalMinutes: number,
  now: Date,
): number | null {
  const start = Date.parse(gridStartIso);
  if (Number.isNaN(start) || totalMinutes <= 0) return null;
  const offset = (now.getTime() - start) / 60_000;
  if (offset < 0 || offset > totalMinutes) return null;
  return Math.round(offset * 10) / 10;
}

export function placeNowLines(root: ParentNode = document, now: Date = new Date()): number {
  let placed = 0;
  root.querySelectorAll<HTMLElement>("[data-day-grid]").forEach((grid) => {
    const offset = nowOffsetMinutes(
      grid.dataset.gridStart ?? "",
      Number(grid.dataset.gridMinutes ?? "0"),
      now,
    );
    grid.querySelectorAll<HTMLElement>(".now-line").forEach((line) => {
      if (offset === null) {
        line.hidden = true;
        return;
      }
      line.hidden = false;
      line.style.top = `calc(${offset} * var(--ppm))`;
      placed += 1;
    });
  });
  return placed;
}

export function installNowLines(): void {
  placeNowLines();
  document.body.addEventListener("htmx:afterSettle", () => placeNowLines());
  window.setInterval(() => placeNowLines(), 60_000);
}
