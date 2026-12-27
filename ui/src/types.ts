// Shape of ui/public/data/predictions.json, written by `python -m fpl_engine export-ui`.
export type Position = "GKP" | "DEF" | "MID" | "FWD";

export interface Fixture {
  opponent: string;
  home: boolean;
  kickoff: string | null;
  xpts: number;
}

export interface Player {
  id: number;
  name: string;
  full_name: string;
  position: Position;
  team: string;
  price: number | null;
  ownership: number | null;
  xpts: number;
  xmins: number;
  p_plays: number;
  p_60: number;
  p_return: number;
  p_haul: number;
  p10: number;
  p50: number;
  p90: number;
  breakdown: Record<string, number>;
  status: string | null; // FPL status: a = available, d = doubtful, i = injured, s = suspended, u = unavailable
  chance_next: number | null;
  fixtures: Fixture[];
}

export interface Gameweek {
  gameweek: number;
  run_id: number;
  model_version: string;
  created_at: string;
  deadline?: string | null;
  finished?: boolean;
  is_next?: boolean;
  players: Player[];
}

export interface Snapshot {
  generated_at: string;
  season: string;
  default_gameweek: number;
  gameweeks: Gameweek[];
}
