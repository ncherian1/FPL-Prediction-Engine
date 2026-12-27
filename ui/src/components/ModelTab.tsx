import { useState } from "react";
import { DECISIONS, GLOSSARY, HEADLINES, PIPELINE } from "../content/model";
import { ComparisonChart } from "./ComparisonChart";

export function ModelTab() {
  const [open, setOpen] = useState<string | null>("10");
  return (
    <div className="model">
      <section className="tiles">
        {HEADLINES.map((h) => (
          <div key={h.label} className="card tile">
            <span className="tile-value">{h.value}</span>
            <span className="tile-label">{h.label}</span>
            <p>{h.detail}</p>
          </div>
        ))}
      </section>

      <section>
        <h2>How a prediction is made</h2>
        <ol className="pipeline">
          {PIPELINE.map((p, i) => (
            <li key={p.step} className="card">
              <span className="step-num">{i + 1}</span>
              <b>{p.step}</b>
              <p>{p.text}</p>
            </li>
          ))}
        </ol>
      </section>

      <section className="two-col">
        <div className="card">
          <ComparisonChart />
        </div>
        <div className="card">
          <h3>Definitions</h3>
          <dl className="glossary">
            {GLOSSARY.map((g) => (
              <div key={g.term}>
                <dt>{g.term}</dt>
                <dd>{g.def}</dd>
              </div>
            ))}
          </dl>
        </div>
      </section>

      <section>
        <h2>Decision log</h2>
        <p className="muted">Every design choice, the evidence behind it, and the notebook where it was made.</p>
        <div className="decisions">
          {DECISIONS.map((d) => (
            <article key={d.id} className={`card decision ${open === d.id ? "open" : ""}`}>
              <button className="decision-head" onClick={() => setOpen(open === d.id ? null : d.id)} aria-expanded={open === d.id}>
                <span className="nb">{d.id}</span>
                <span>
                  <b>{d.title}</b> <span className="muted">· {d.summary}</span>
                </span>
                <span className="chev">{open === d.id ? "−" : "+"}</span>
              </button>
              {open === d.id && (
                <div className="decision-body">
                  <ul>
                    {d.decisions.map((t) => (
                      <li key={t}>{t}</li>
                    ))}
                  </ul>
                  {d.figures.length > 0 && (
                    <div className="figures">
                      {d.figures.map((f) => (
                        <figure key={f.src}>
                          <img src={f.src} alt={f.caption} loading="lazy" />
                          <figcaption>{f.caption}</figcaption>
                        </figure>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </article>
          ))}
        </div>
      </section>
    </div>
  );
}
