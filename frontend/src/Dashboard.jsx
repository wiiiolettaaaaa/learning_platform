import { useEffect, useState } from "react";
import { api } from "./api.js";
import Icon from "./Icon.jsx";

const MASTERED = 0.85;
const riskInfo = (r) => (r < 0.3 ? ["низький", "low"] : r < 0.6 ? ["середній", "mid"] : ["високий", "high"]);

// Зведення по всіх курсах студента: використовується на «Головній» і в «Курсах».
export async function loadOverview(userId) {
  const courses = await api.courses();
  const rows = await Promise.all(courses.map(async (c) => {
    const [topics, profile, rec, review] = await Promise.all([
      api.topics(c.id), api.profile(userId, c.id), api.recommendation(userId, c.id), api.review(userId, c.id),
    ]);
    const values = topics.map((t) => profile.mastery[t.id] ?? 0);
    return {
      id: c.id, title: c.title, total: topics.length,
      mastered: values.filter((v) => v >= MASTERED).length,
      started: values.filter((v) => v > 0).length,
      avg: values.length ? values.reduce((a, b) => a + b, 0) / values.length : 0,
      risk: profile.dropout_risk, rec, review, topicTitles: Object.fromEntries(topics.map((t) => [t.id, t.title])),
    };
  }));
  return rows;
}

export function Ring({ value, size = 64, label }) {
  const r = (size - 8) / 2, c = 2 * Math.PI * r;
  return (
    <div className="ring" style={{ width: size, height: size }}>
      <svg width={size} height={size}>
        <circle cx={size / 2} cy={size / 2} r={r} className="ring-bg" />
        <circle cx={size / 2} cy={size / 2} r={r} className="ring-fg" strokeDasharray={c}
                strokeDashoffset={c * (1 - Math.min(1, value))} transform={`rotate(-90 ${size / 2} ${size / 2})`} />
      </svg>
      <span>{label ?? `${Math.round(value * 100)}%`}</span>
    </div>
  );
}

function Stat({ icon, tone, value, label }) {
  return (
    <div className="stat">
      <div className={`stat-icon ${tone}`}><Icon name={icon} /></div>
      <div><div className="stat-value">{value}</div><div className="stat-label">{label}</div></div>
    </div>
  );
}

export default function Dashboard({ userId, onOpen }) {
  const [rows, setRows] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    loadOverview(userId).then(setRows).catch((e) => setError(e.message + ". Перевірте, чи запущено бекенд на порту 8000."));
  }, [userId]);

  if (error) return <p className="error">{error}</p>;
  if (!rows) return <p className="muted">Завантаження…</p>;

  const mastered = rows.reduce((s, r) => s + r.mastered, 0);
  const total = rows.reduce((s, r) => s + r.total, 0);
  const avg = rows.length ? rows.reduce((s, r) => s + r.avg, 0) / rows.length : 0;
  const risk = rows.length ? Math.max(...rows.map((r) => r.risk)) : 0;
  const [riskLabel, riskCls] = riskInfo(risk);
  const next = rows.find((r) => r.rec.topic_id);
  const due = rows.flatMap((r) => r.review.filter((x) => x.status !== "ok").map((x) => ({ ...x, course: r.title })))
    .sort((a, b) => a.due_in_days - b.due_in_days).slice(0, 5);

  return (
    <div className="stack">
      <section className="hero">
        <div>
          <p className="eyebrow">{next ? (next.rec.kind === "review" ? "Час повторити" : "Наступний крок") : "Все пройдено"}</p>
          <h1>{next ? next.topicTitles[next.rec.topic_id] : "Вітаємо, курси завершено!"}</h1>
          <p className="hero-text">
            {next ? `${next.title}. ${next.rec.explanation}` : "Ви засвоїли всі теми. Повертайтеся до повторення, коли система нагадає."}
          </p>
          {next && (
            <button className="btn light" onClick={() => onOpen("learn", next.id)}>
              Продовжити навчання <Icon name="arrow" size={18} />
            </button>
          )}
        </div>
        <Ring value={avg} size={120} label={`${Math.round(avg * 100)}%`} />
      </section>

      <div className="stats">
        <Stat icon="check" tone="green" value={`${mastered} / ${total}`} label="тем засвоєно" />
        <Stat icon="target" tone="blue" value={`${Math.round(avg * 100)}%`} label="середнє засвоєння" />
        <Stat icon="courses" tone="violet" value={rows.length} label="курси" />
        <Stat icon={risk >= 0.6 ? "alert" : "flame"} tone={riskCls} value={riskLabel} label="ризик відсіву" />
      </div>

      <div className="grid-2">
        <div className="card">
          <div className="card-head"><h2>Мої курси</h2><button className="link" onClick={() => onOpen("courses")}>Усі курси</button></div>
          {rows.map((r) => (
            <div key={r.id} className="mini-course" onClick={() => onOpen("learn", r.id)}>
              <div className="row between"><strong>{r.title}</strong><span className="muted">{r.mastered}/{r.total} тем</span></div>
              <div className="bar"><div className="fill" style={{ width: `${r.avg * 100}%` }} /></div>
            </div>
          ))}
        </div>
        <div className="card">
          <div className="card-head"><h2>Найближче повторення</h2></div>
          {due.length === 0 ? (
            <p className="muted">Поки нічого терміново повторювати. Засвоєні теми з’являться тут, коли настане час.</p>
          ) : (
            <ul className="review">
              {due.map((x) => (
                <li key={x.topic_id} className={x.status}>
                  <span><Icon name="clock" size={16} /> {x.title} <span className="muted">· {x.course}</span></span>
                  <span className="muted">{x.status === "overdue" ? "зараз" : `через ${x.due_in_days} дн.`}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}
