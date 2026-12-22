// Карта знань: граф тем курсу, колір вузла — рівень засвоєння, рамка — рекомендована тема.
const W = 150, H = 54, GX = 60, GY = 22;

export const masteryColor = (p) =>
  p === undefined || p === null ? { fill: "#f1f3f5", stroke: "#adb5bd" }
  : p >= 0.85 ? { fill: "#d3f9d8", stroke: "#2f9e44" }
  : p >= 0.5 ? { fill: "#fff3bf", stroke: "#f59f00" }
  : { fill: "#ffe3e3", stroke: "#e03131" };

function levels(topics) {
  const byId = Object.fromEntries(topics.map((t) => [t.id, t]));
  const memo = {};
  const depth = (id) => (memo[id] ??= byId[id].prerequisites.length
    ? 1 + Math.max(...byId[id].prerequisites.map(depth)) : 0);
  topics.forEach((t) => depth(t.id));
  return memo;
}

function wrap(title, max = 17) {
  const words = title.split(" ");
  const lines = [""];
  words.forEach((w) => {
    const last = lines[lines.length - 1];
    if ((last + " " + w).trim().length <= max || !last) lines[lines.length - 1] = (last + " " + w).trim();
    else lines.push(w);
  });
  return lines.slice(0, 2);
}

export default function KnowledgeMap({ topics, mastery, highlight }) {
  if (!topics.length) return null;
  const depth = levels(topics);
  const columns = {};
  topics.forEach((t) => (columns[depth[t.id]] ??= []).push(t));
  const nCols = Math.max(...Object.keys(columns).map(Number)) + 1;
  const nRows = Math.max(...Object.values(columns).map((c) => c.length));
  const pos = {};
  Object.entries(columns).forEach(([d, list]) => {
    const offset = ((nRows - list.length) * (H + GY)) / 2;
    list.forEach((t, i) => (pos[t.id] = { x: 10 + d * (W + GX), y: 10 + offset + i * (H + GY) }));
  });
  const longEdges = topics.some((t) => t.prerequisites.some((p) => depth[t.id] - depth[p] > 1));
  const width = 20 + nCols * W + (nCols - 1) * GX;
  const height = 20 + nRows * H + (nRows - 1) * GY + (longEdges ? 18 : 0);
  const lane = height - 8;

  return (
    <div>
      <svg viewBox={`0 0 ${width} ${height}`} width="100%" role="img" aria-label="Карта знань">
        <defs>
          <marker id="arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto">
            <path d="M0 0 L8 4 L0 8 z" fill="#868e96" />
          </marker>
        </defs>
        {topics.flatMap((t) => t.prerequisites.map((pre) => {
          const a = pos[pre], b = pos[t.id];
          const x1 = a.x + W, y1 = a.y + H / 2, x2 = b.x, y2 = b.y + H / 2, mx = (x1 + x2) / 2;
          const long = depth[t.id] - depth[pre] > 1;   // обхід знизу, щоб лінія не йшла крізь вузли
          const d = long
            ? `M${x1} ${y1} C${x1 + GX / 2} ${y1} ${x1 + GX / 2} ${lane} ${x1 + GX} ${lane} L${x2 - GX} ${lane} C${x2 - GX / 2} ${lane} ${x2 - GX / 2} ${y2} ${x2 - 2} ${y2}`
            : `M${x1} ${y1} C${mx} ${y1} ${mx} ${y2} ${x2 - 2} ${y2}`;
          return <path key={`${pre}-${t.id}`} d={d}
            fill="none" stroke="#868e96" strokeWidth="1.5" markerEnd="url(#arrow)" />;
        }))}
        {topics.map((t) => {
          const p = mastery[t.id];
          const c = masteryColor(p);
          const { x, y } = pos[t.id];
          const isNext = highlight === t.id;
          const lines = wrap(t.title);
          return (
            <g key={t.id}>
              <rect x={x} y={y} width={W} height={H} rx="10" fill={c.fill}
                stroke={isNext ? "#3b5bdb" : c.stroke} strokeWidth={isNext ? 3.5 : 1.5} />
              {lines.map((l, i) => (
                <text key={i} x={x + W / 2} y={y + (lines.length === 1 ? 24 : 18 + i * 14)}
                  textAnchor="middle" fontSize="12.5" fontWeight="600" fill="#212529">{l}</text>
              ))}
              <text x={x + W / 2} y={y + H - 8} textAnchor="middle" fontSize="11.5" fill="#495057">
                {p === undefined ? "не розпочато" : `${Math.round(p * 100)}%`}
              </text>
              {isNext && <text x={x + W - 6} y={y - 3} textAnchor="end" fontSize="11" fontWeight="700" fill="#3b5bdb">далі →</text>}
            </g>
          );
        })}
      </svg>
      <div className="legend">
        {[["засвоєно (≥ 85%)", 0.9], ["у процесі (50–85%)", 0.6], ["слабко (< 50%)", 0.2], ["не розпочато", undefined]].map(([label, p]) => (
          <span key={label}><i style={{ background: masteryColor(p).fill, borderColor: masteryColor(p).stroke }} />{label}</span>
        ))}
        <span><i style={{ background: "#fff", borderColor: "#3b5bdb", borderWidth: 3 }} />рекомендована тема</span>
      </div>
    </div>
  );
}
