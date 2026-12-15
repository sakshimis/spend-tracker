import { colorFor } from "../ui";

// A chart under an answer. The data comes from the tool results on the server, never from the model's text.
// kind "columns": one bar per day. "rows": one bar per category, shop or payment. "compare": two periods side by side.
export default function AnswerChart({ chart }) {
  if (!chart?.items?.length) return null;
  const summary = `${chart.title}${chart.subtitle ? `, ${chart.subtitle}` : ""}`;
  return (
    <figure className="answer-chart" aria-label={summary}>
      <figcaption>
        <strong>{chart.title}</strong>
        {chart.subtitle && <span>{chart.subtitle}</span>}
      </figcaption>
      {chart.kind === "columns" && <Columns items={chart.items} />}
      {chart.kind === "rows" && <Rows items={chart.items} />}
      {chart.kind === "compare" && <Compare items={chart.items} legend={chart.legend || []} />}
    </figure>
  );
}

function Columns({ items }) {
  const max = Math.max(...items.map((i) => i.value), 1);
  const every = Math.ceil(items.length / 10);          // at most about 10 date labels, so they never overlap
  const showValues = items.length <= 10;
  return (
    <div className="cols" role="list">
      {items.map((it, i) => (
        <div key={i} className="col" role="listitem" title={`${it.label}: ${it.display}${it.detail ? ` (${it.detail})` : ""}`}>
          <span className="col-value">{showValues && it.value > 0 ? it.display : ""}</span>
          <span className="col-track">
            <span className="col-bar" style={{ height: `${(100 * it.value) / max}%` }} />
          </span>
          <span className="col-label">{i % every === 0 || i === items.length - 1 ? it.label : ""}</span>
        </div>
      ))}
    </div>
  );
}

function Rows({ items }) {
  const max = Math.max(...items.map((i) => i.value), 1);
  return (
    <div className="rows" role="list">
      {items.map((it, i) => (
        <div key={i} className="row" role="listitem">
          <span className="row-label">{it.label}{it.detail && <small>{it.detail}</small>}</span>
          <span className="row-track">
            <span className="row-bar" style={{ width: `${Math.max((100 * it.value) / max, 1)}%`,
              background: it.category ? colorFor(it.category) : undefined }} />
          </span>
          <span className="row-value">{it.display}</span>
        </div>
      ))}
    </div>
  );
}

function Compare({ items, legend }) {
  const max = Math.max(...items.flatMap((i) => [i.first, i.second]), 1);
  return (
    <>
      <div className="legend">
        <span><i className="swatch first" />{legend[0]}</span>
        <span><i className="swatch second" />{legend[1]}</span>
      </div>
      <div className="rows" role="list">
        {items.map((it, i) => (
          <div key={i} className="row pair" role="listitem">
            <span className="row-label">{it.label}</span>
            <span className="row-tracks">
              <span className="row-track"><span className="row-bar first" style={{ width: `${Math.max((100 * it.first) / max, 1)}%` }} /></span>
              <span className="row-track"><span className="row-bar second" style={{ width: `${Math.max((100 * it.second) / max, 1)}%` }} /></span>
            </span>
            <span className="row-value">{it.first_display}<br />{it.second_display}</span>
          </div>
        ))}
      </div>
    </>
  );
}
