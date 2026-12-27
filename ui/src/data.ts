import { useEffect, useState } from "react";
import type { Snapshot } from "./types";

type State = { status: "loading" } | { status: "error"; message: string } | { status: "ready"; data: Snapshot };

export function useSnapshot(): State {
  const [state, setState] = useState<State>({ status: "loading" });
  useEffect(() => {
    fetch(`${import.meta.env.BASE_URL}data/predictions.json`)
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then((data: Snapshot) => setState({ status: "ready", data }))
      .catch((e) => setState({ status: "error", message: String(e) }));
  }, []);
  return state;
}
