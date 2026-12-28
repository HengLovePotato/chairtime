import { describe, expect, it } from "vitest";
import { nowOffsetMinutes, placeNowLines } from "./now-line";

describe("now line", () => {
  const start = "2027-01-11T09:00:00+00:00";

  it("measures minutes from the grid start", () => {
    expect(nowOffsetMinutes(start, 540, new Date("2027-01-11T10:30:00Z"))).toBe(90);
    expect(nowOffsetMinutes(start, 540, new Date("2027-01-11T10:30:30Z"))).toBe(90.5);
  });

  it("hides outside the grid or with bad data", () => {
    expect(nowOffsetMinutes(start, 540, new Date("2027-01-11T08:59:00Z"))).toBeNull();
    expect(nowOffsetMinutes(start, 540, new Date("2027-01-11T18:01:00Z"))).toBeNull();
    expect(nowOffsetMinutes("garbage", 540, new Date())).toBeNull();
    expect(nowOffsetMinutes(start, 0, new Date("2027-01-11T10:00:00Z"))).toBeNull();
  });

  it("positions every line in each grid", () => {
    document.body.innerHTML = `
      <div data-day-grid data-grid-start="${start}" data-grid-minutes="540"><div class="now-line" hidden></div></div>
      <div data-day-grid data-grid-start="2027-01-12T09:00:00Z" data-grid-minutes="540"><div class="now-line"></div></div>`;
    const placed = placeNowLines(document, new Date("2027-01-11T09:15:00Z"));
    const [today, tomorrow] = Array.from(document.querySelectorAll<HTMLElement>(".now-line"));
    expect(placed).toBe(1);
    expect(today?.hidden).toBe(false);
    expect(today?.style.top).toBe("calc(15 * var(--ppm))");
    expect(tomorrow?.hidden).toBe(true);
  });
});
