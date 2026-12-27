import { useState } from "react";
import { useSnapshot } from "./data";
import { ModelTab } from "./components/ModelTab";
import { PicksTab } from "./components/PicksTab";

type Tab = "picks" | "model";

export default function App() {
  const [tab, setTabState] = useState<Tab>(() => (window.location.hash === "#model" ? "model" : "picks"));
  const setTab = (t: Tab) => {
    setTabState(t);
    window.history.replaceState(null, "", t === "model" ? "#model" : "#picks");
  };
  const snapshot = useSnapshot();
  return (
    <div className="app">
      <header className="top">
        <div className="brand">
          <span className="logo">⚽</span>
          <div>
            <b>FPL Prediction Engine</b>
            {snapshot.status === "ready" && <span className="muted"> · {snapshot.data.season}</span>}
          </div>
        </div>
        <nav className="tabs" role="tablist">
          <button role="tab" aria-selected={tab === "picks"} className={tab === "picks" ? "active" : ""} onClick={() => setTab("picks")}>
            Best picks
          </button>
          <button role="tab" aria-selected={tab === "model"} className={tab === "model" ? "active" : ""} onClick={() => setTab("model")}>
            How the model works
          </button>
        </nav>
      </header>
      <main>
        {tab === "model" ? (
          <ModelTab />
        ) : snapshot.status === "loading" ? (
          <p className="muted">Loading predictions…</p>
        ) : snapshot.status === "error" ? (
          <div className="card empty">
            <h2>No predictions loaded</h2>
            <p>
              Generate the data snapshot from the repo root, then reload: <code>python -m fpl_engine export-ui</code>
            </p>
            <p className="muted">{snapshot.message}</p>
          </div>
        ) : (
          <PicksTab data={snapshot.data} />
        )}
      </main>
      <footer className="muted">
        Predictions are probabilities, not guarantees. {snapshot.status === "ready" && <>Data snapshot {new Date(snapshot.data.generated_at).toLocaleString()}.</>}
      </footer>
    </div>
  );
}
