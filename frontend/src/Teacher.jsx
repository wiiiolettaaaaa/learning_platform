import { useCallback, useEffect, useState } from "react";
import { api } from "./api.js";
import ProgressChart from "./ProgressChart.jsx";
import Heatmap from "./Heatmap.jsx";
import Editor from "./Editor.jsx";

const riskInfo = (r) =>
  r < 0.3 ? { label: "низький", cls: "low" } : r < 0.6 ? { label: "середній", cls: "mid" } : { label: "високий", cls: "high" };

const pct = (v) => (v === null || v === undefined ? "—" : `${Math.round(v * 100)}%`);
const points = (v) => `−${Math.round(v * 100)} п.п.`;

function Factors({ factors }) {
  if (!factors || factors.length === 0) return <span className="muted">—</span>;
  return (
    <div className="chips">
      {factors.map((f) => (
        <span key={f.feature} className="chip" title="На скільки пунктів знизився б ризик, якби показник був як в активного студента">
          {f.text} ({points(f.effect)})
        </span>
      ))}
    </div>
  );
}

function StudentCard({ username, onClose }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    setData(null);
    setError("");
    api.teacherStudent(username).then(setData).catch((e) => setError(e.message));
  }, [username]);

  return (
    <div className="card">
      <div className="row between">
        <h2>Студент: {username}</h2>
        <button className="tab" onClick={onClose}>Закрити</button>
      </div>
      {error && <p className="error">{error}</p>}
      {!data && !error && <p className="muted">Завантаження…</p>}
      {data && (
        <>
          <p>
            Ризик відсіву: <span className={`pill ${riskInfo(data.summary.dropout_risk).cls}`}>
              {riskInfo(data.summary.dropout_risk).label} ({data.summary.dropout_risk})
            </span>
          </p>
          <p className="muted">Причини ризику:</p>
          <Factors factors={data.summary.factors} />
          {data.summary.factors.length === 0 && <p className="muted">Ризик низький: студент займається регулярно.</p>}

          {data.courses.map((c) => (
            <div key={c.id} className="course-block">
              <h3>{c.title}</h3>
              <p className="muted">
                Рекомендація системи: {c.recommendation.explanation || c.recommendation.message}
              </p>
              <ProgressChart userId={username} course={c.id} />
              {c.topics.map((t) => (
                <div key={t.id} className="topic">
                  <div className="row between">
                    <span>{t.title}</span>
                    <span className="muted">
                      засвоєння {pct(t.mastery)} · спроб {t.attempts} · правильних {pct(t.accuracy)}
                    </span>
                  </div>
                  <div className="bar"><div className="fill" style={{ width: `${(t.mastery || 0) * 100}%` }} /></div>
                </div>
              ))}
            </div>
          ))}
        </>
      )}
    </div>
  );
}

export default function Teacher() {
  const [students, setStudents] = useState([]);
  const [topics, setTopics] = useState([]);
  const [selected, setSelected] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [view, setView] = useState("students");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [s, t] = await Promise.all([api.teacherStudents(), api.teacherTopics()]);
      setStudents(s);
      setTopics(t);
    } catch (e) {
      setError(e.message + ". Перевірте, чи запущено бекенд на порту 8000.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  if (error) return <p className="error">{error}</p>;

  const answered = topics.filter((t) => t.accuracy !== null);
  const weakest = answered.length ? answered.reduce((a, b) => (b.accuracy < a.accuracy ? b : a)) : null;

  return (
    <div className="stack">
      <nav className="subnav">
        {[["students", "Студенти"], ["heatmap", "Теплова карта"], ["topics", "Теми"], ["editor", "Редактор курсу"]].map(([id, label]) => (
          <button key={id} className={view === id ? "tab active" : "tab"} onClick={() => setView(id)}>{label}</button>
        ))}
      </nav>

      {view === "students" && (<>
      <div className="card">
        <div className="row between">
          <h2>Студенти</h2>
          <button onClick={load} disabled={loading}>{loading ? "Оновлення…" : "Оновити"}</button>
        </div>
        {students.length === 0 ? (
          <p className="muted">Поки немає студентів. Зайдіть під іншим іменем і дайте кілька відповідей.</p>
        ) : (
          <>
            <p className="muted">Натисніть на студента, щоб побачити його прогрес по темах.</p>
            <table>
              <thead>
                <tr><th>Студент</th><th>Засвоєння</th><th>Спроб / тиждень</th><th>Днів без практики</th><th>Ризик відсіву</th><th>Причини</th></tr>
              </thead>
              <tbody>
                {students.map((s) => {
                  const r = riskInfo(s.dropout_risk);
                  return (
                    <tr key={s.user_id} className={`clickable ${selected === s.user_id ? "selected" : ""}`}
                        onClick={() => setSelected(s.user_id)}>
                      <td>{s.user_id}</td>
                      <td>{pct(s.avg_mastery)}</td>
                      <td>{s.attempts_last_week}</td>
                      <td>{s.days_inactive}</td>
                      <td><span className={`pill ${r.cls}`}>{r.label} ({s.dropout_risk})</span></td>
                      <td><Factors factors={s.factors} /></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </>
        )}
      </div>

      {selected && <StudentCard username={selected} onClose={() => setSelected(null)} />}
      </>)}

      {view === "heatmap" && <Heatmap />}

      {view === "editor" && <Editor />}

      {view === "topics" && <div className="card">
        <h2>Теми</h2>
        {weakest && (
          <p className="muted">Найскладніша тема за часткою правильних відповідей: <strong>{weakest.title}</strong> ({pct(weakest.accuracy)}).</p>
        )}
        <table>
          <thead>
            <tr><th>Курс</th><th>Тема</th><th>Спроб</th><th>Правильних</th><th>Середнє засвоєння</th></tr>
          </thead>
          <tbody>
            {topics.map((t) => (
              <tr key={t.topic_id} className={weakest && t.topic_id === weakest.topic_id ? "weak" : ""}>
                <td>{t.course_title}</td>
                <td>{t.title}</td>
                <td>{t.attempts}</td>
                <td>{pct(t.accuracy)}</td>
                <td>{pct(t.avg_mastery)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>}
    </div>
  );
}
