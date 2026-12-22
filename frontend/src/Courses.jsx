import { useEffect, useState } from "react";
import Icon from "./Icon.jsx";
import { Ring, loadOverview } from "./Dashboard.jsx";

const ACCENTS = ["#4f46e5", "#0891b2", "#c026d3", "#ea580c"];

export default function Courses({ userId, course, onOpen }) {
  const [rows, setRows] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    loadOverview(userId).then(setRows).catch((e) => setError(e.message));
  }, [userId]);

  if (error) return <p className="error">{error}</p>;
  if (!rows) return <p className="muted">Завантаження…</p>;

  return (
    <div className="stack">
      <div className="page-head">
        <h1>Курси</h1>
        <p className="muted">Оберіть курс, щоб продовжити навчання. Прогрес зберігається окремо для кожного.</p>
      </div>
      <div className="course-grid">
        {rows.map((r, i) => {
          const status = r.started === 0 ? "Не розпочато" : r.mastered === r.total ? "Завершено" : "У процесі";
          return (
            <article key={r.id} className={`course-card ${r.id === course ? "current" : ""}`} style={{ "--accent": ACCENTS[i % ACCENTS.length] }}>
              <div className="course-top">
                <div className="course-icon"><Icon name="courses" size={26} /></div>
                <Ring value={r.avg} size={58} />
              </div>
              <h2>{r.title}</h2>
              <p className="muted">{r.total} тем · засвоєно {r.mastered}</p>
              <div className="bar"><div className="fill" style={{ width: `${(r.mastered / r.total) * 100}%`, background: "var(--accent)" }} /></div>
              <div className="row between course-foot">
                <span className="tag">{status}</span>
                <button className="btn" onClick={() => onOpen("learn", r.id)}>
                  {r.started ? "Продовжити" : "Почати"} <Icon name="arrow" size={16} />
                </button>
              </div>
            </article>
          );
        })}
      </div>
    </div>
  );
}
