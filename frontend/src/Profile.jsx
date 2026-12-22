import { useEffect, useState } from "react";
import { api } from "./api.js";
import ProgressChart from "./ProgressChart.jsx";
import KnowledgeMap from "./KnowledgeMap.jsx";

export default function Profile({ userId, course }) {
  const [topics, setTopics] = useState([]);
  const [profile, setProfile] = useState(null);
  const [next, setNext] = useState(null);
  const [review, setReview] = useState([]);
  const [view, setView] = useState("knowledge");
  const [error, setError] = useState("");

  useEffect(() => {
    Promise.all([api.topics(course), api.profile(userId, course), api.recommendation(userId, course), api.review(userId, course)])
      .then(([t, p, r, rv]) => { setTopics(t); setProfile(p); setNext(r.topic_id || null); setReview(rv); })
      .catch((e) => setError(e.message + ". Перевірте, чи запущено бекенд на порту 8000."));
  }, [userId, course]);

  if (error) return <p className="error">{error}</p>;
  if (!profile) return <p className="muted">Завантаження…</p>;

  const risk = profile.dropout_risk;
  const riskLabel = risk < 0.3 ? "низький" : risk < 0.6 ? "середній" : "високий";

  return (
    <div className="card">
      <h2>Профіль знань</h2>
      <nav className="subnav">
        {[["knowledge", "Засвоєння"], ["map", "Карта знань"], ["review", "Повторення"], ["progress", "Динаміка й ризик"]].map(([id, label]) => (
          <button key={id} className={view === id ? "tab active" : "tab"} onClick={() => setView(id)}>{label}</button>
        ))}
      </nav>
      {view === "knowledge" && topics.map((t) => {
        const p = profile.mastery[t.id] ?? 0;
        return (
          <div key={t.id} className="topic">
            <div className="row between">
              <span>{t.title}</span>
              <span className="muted">{Math.round(p * 100)}%</span>
            </div>
            <div className="bar"><div className="fill" style={{ width: `${p * 100}%` }} /></div>
          </div>
        );
      })}
      {view === "map" && <>
      <h3>Карта знань</h3>
      <KnowledgeMap topics={topics} mastery={profile.mastery} highlight={next} />
      </>}
      {view === "review" && <>
      <h3>Що варто повторити</h3>
      {review.length === 0 ? (
        <p className="muted">Поки немає засвоєних тем, які варто планувати до повторення.</p>
      ) : (
        <ul className="review">
          {review.map((r) => (
            <li key={r.topic_id} className={r.status}>
              <span>{r.title}</span>
              <span className="muted">
                {r.status === "overdue" ? "повторити зараз" : `через ${r.due_in_days} дн.`} · остання практика {r.days_since} дн. тому
              </span>
            </li>
          ))}
        </ul>
      )}
      </>}
      {view === "progress" && <>
      <h3>Динаміка засвоєння</h3>
      <ProgressChart userId={userId} course={course} />
      <h3>Ризик відсіву</h3>
      <p>
        <strong>{riskLabel}</strong> <span className="muted">({risk})</span>
      </p>
      </>}
    </div>
  );
}
