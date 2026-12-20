import { useEffect, useState } from "react";
import { api } from "./api.js";

const COLORS = ["#3b5bdb", "#1f7a42", "#d9480f", "#9c36b5", "#0b7285"];
const W = 640, H = 240, L = 44, R = 12, T = 12, B = 30;

const fmt = (iso) => {
  const [, m, d] = iso.split("-");
  return `${d}.${m}`;
};

// Динаміка засвоєння тем курсу по днях (SVG без сторонніх бібліотек)
export default function ProgressChart({ userId, course }) {
  const [history, setHistory] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    setHistory(null);
    setError("");
    api.history(userId, course).then(setHistory).catch((e) => setError(e.message));
  }, [userId, course]);

  if (error) return <p className="error">{error}</p>;
  if (!history) return <p className="muted">Завантаження графіка…</p>;
  if (history.days.length === 0) return <p className="muted">Графік з’явиться після перших відповідей.</p>;

  const n = history.days.length;
  const x = (i) => (n === 1 ? (L + W - R) / 2 : L + (i / (n - 1)) * (W - L - R));
  const y = (v) => T + (1 - v) * (H - T - B);

  return (
    <div>
      <svg viewBox={`0 0 ${W} ${H}`} className="chart" role="img" aria-label="Динаміка засвоєння тем">
        {[0, 0.5, 1].map((v) => (
          <g key={v}>
            <line x1={L} x2={W - R} y1={y(v)} y2={y(v)} className="grid" />
            <text x={L - 8} y={y(v) + 4} textAnchor="end" className="axis">{Math.round(v * 100)}%</text>
          </g>
        ))}
        <line x1={L} x2={W - R} y1={y(0.85)} y2={y(0.85)} className="threshold" />
        <text x={W - R} y={y(0.85) - 4} textAnchor="end" className="axis">поріг засвоєння 85%</text>

        {history.topics.map((t, ti) => {
          const color = COLORS[ti % COLORS.length];
          const values = history.series[t.id];
          // лінії будуємо окремими відрізками там, де значення відоме
          const runs = [];
          values.forEach((v, i) => {
            if (v === null) { runs.push([]); return; }
            if (runs.length === 0) runs.push([]);
            runs[runs.length - 1].push(`${x(i)},${y(v)}`);
          });
          return (
            <g key={t.id}>
              {runs.filter((r) => r.length > 1).map((r, i) => (
                <polyline key={i} points={r.join(" ")} fill="none" stroke={color} strokeWidth="2" />
              ))}
              {n <= 20 && values.map((v, i) => v !== null && <circle key={i} cx={x(i)} cy={y(v)} r="3" fill={color} />)}
            </g>
          );
        })}
        <text x={L} y={H - 8} className="axis">{fmt(history.days[0])}</text>
        <text x={W - R} y={H - 8} textAnchor="end" className="axis">{fmt(history.days[n - 1])}</text>
      </svg>
      <div className="legend">
        {history.topics.map((t, ti) => (
          <span key={t.id}><i style={{ background: COLORS[ti % COLORS.length] }} />{t.title}</span>
        ))}
      </div>
    </div>
  );
}
