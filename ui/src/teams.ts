// Simplified home-kit colours per club (keyed by FPL short name). Generic shirt shapes, not club artwork.
export type Pattern = "solid" | "stripes" | "hoops" | "sleeves";

export interface Kit {
  name: string;
  primary: string;
  secondary: string; // stripe / sleeve / trim colour
  pattern: Pattern;
  gk: string; // goalkeeper shirt
}

export const KITS: Record<string, Kit> = {
  ARS: { name: "Arsenal", primary: "#EF0107", secondary: "#FFFFFF", pattern: "sleeves", gk: "#F2C500" },
  AVL: { name: "Aston Villa", primary: "#670E36", secondary: "#95BFE5", pattern: "sleeves", gk: "#1FA05A" },
  BHA: { name: "Brighton", primary: "#0057B8", secondary: "#FFFFFF", pattern: "stripes", gk: "#F2C500" },
  BOU: { name: "Bournemouth", primary: "#DA291C", secondary: "#111111", pattern: "stripes", gk: "#7AC143" },
  BRE: { name: "Brentford", primary: "#E30613", secondary: "#FFFFFF", pattern: "stripes", gk: "#1E8FD5" },
  CHE: { name: "Chelsea", primary: "#034694", secondary: "#FFFFFF", pattern: "solid", gk: "#7AC143" },
  COV: { name: "Coventry City", primary: "#59CBE8", secondary: "#FFFFFF", pattern: "solid", gk: "#E2007A" },
  CRY: { name: "Crystal Palace", primary: "#1B458F", secondary: "#C4122E", pattern: "stripes", gk: "#F2C500" },
  EVE: { name: "Everton", primary: "#003399", secondary: "#FFFFFF", pattern: "solid", gk: "#3BB54A" },
  FUL: { name: "Fulham", primary: "#F5F5F5", secondary: "#111111", pattern: "solid", gk: "#2AA3D8" },
  HUL: { name: "Hull City", primary: "#F5A12D", secondary: "#111111", pattern: "stripes", gk: "#2E6FD8" },
  IPS: { name: "Ipswich Town", primary: "#3A64A3", secondary: "#FFFFFF", pattern: "solid", gk: "#E85D1A" },
  LEE: { name: "Leeds", primary: "#F5F5F5", secondary: "#1D428A", pattern: "solid", gk: "#E2007A" },
  LIV: { name: "Liverpool", primary: "#C8102E", secondary: "#F6EB61", pattern: "solid", gk: "#16A085" },
  MCI: { name: "Man City", primary: "#6CABDD", secondary: "#FFFFFF", pattern: "solid", gk: "#7AC143" },
  MUN: { name: "Man Utd", primary: "#DA291C", secondary: "#111111", pattern: "solid", gk: "#2AA3D8" },
  NEW: { name: "Newcastle", primary: "#111111", secondary: "#FFFFFF", pattern: "stripes", gk: "#F2C500" },
  NFO: { name: "Nott'm Forest", primary: "#DD0000", secondary: "#FFFFFF", pattern: "solid", gk: "#1E8FD5" },
  SUN: { name: "Sunderland", primary: "#EB172B", secondary: "#FFFFFF", pattern: "stripes", gk: "#7AC143" },
  TOT: { name: "Spurs", primary: "#F5F5F5", secondary: "#132257", pattern: "solid", gk: "#F2C500" },
};

export const FALLBACK_KIT: Kit = { name: "Unknown", primary: "#555555", secondary: "#999999", pattern: "solid", gk: "#777777" };

export const kitFor = (team: string | null | undefined): Kit => (team && KITS[team]) || FALLBACK_KIT;
