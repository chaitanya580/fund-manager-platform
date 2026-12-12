// Small stroke icons (24px grid, currentColor). Decorative: labels always accompany them.
const PATHS = {
  dashboard: "M3 3h7v9H3zM14 3h7v5h-7zM14 12h7v9h-7zM3 16h7v5H3z",
  portfolio: "M3 7h18v13H3zM8 7V4h8v3M3 12h18",
  chart: "M3 3v18h18M7 15l4-5 4 3 5-7",
  spark: "M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5 18 18M6 18l2.5-2.5M15.5 8.5 18 6",
  check: "M9 11l3 3 8-8M20 12v7a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h9",
  orders: "M4 6h16M4 12h16M4 18h10",
  shield: "M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z",
  sync: "M20 11a8 8 0 0 0-14.9-3M4 4v4h4M4 13a8 8 0 0 0 14.9 3M20 20v-4h-4",
  file: "M14 3H6v18h12V7zM14 3v4h4M9 13h6M9 17h6",
  users: "M16 19v-1a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v1M9 10a3 3 0 1 0 0-6 3 3 0 0 0 0 6M22 19v-1a4 4 0 0 0-3-3.9M16 4.1a3 3 0 0 1 0 5.8",
  menu: "M4 6h16M4 12h16M4 18h16",
  ok: "M5 12l5 5L20 7",
  x: "M6 6l12 12M18 6L6 18",
  clock: "M12 7v5l3 2M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18",
  alert: "M12 9v4M12 17h.01M10.3 3.9 2 18a2 2 0 0 0 1.7 3h16.6a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0",
  dot: "M12 14a2 2 0 1 0 0-4 2 2 0 0 0 0 4",
  edit: "M4 20h4L19 9l-4-4L4 16zM14 6l4 4",
  half: "M12 21a9 9 0 1 0 0-18v18M12 21a9 9 0 0 1 0-18",
  download: "M12 4v11M7 10l5 5 5-5M5 20h14",
  pulse: "M3 12h4l3-8 4 16 3-8h4",
  building: "M4 21V5l8-3v19M12 9h8v12M4 21h16M8 8h.01M8 12h.01M8 16h.01M16 13h.01M16 17h.01",
  columns: "M3 4h7v16H3zM14 4h7v16h-7z",
  flag: "M5 21V4M5 4h11l-2 4 2 4H5",
  info: "M12 16v-5M12 8h.01M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18",
  rocket: "M5 15c-1.5 1.5-2 4-2 6 2 0 4.5-.5 6-2M9 15l-3-3c1.5-4 5-9 13-9 0 8-5 11.5-9 13zM14.5 9.5h.01",
} as const;

export type IconName = keyof typeof PATHS;

export function Icon({ name, size = 16 }: { name: IconName; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2}
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={PATHS[name]} /></svg>
  );
}
