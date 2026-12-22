import { useCallback, useEffect, useState } from "react";
import { api } from "./api.js";

const pct = (v) => (v === null || v === undefined ? "—" : `${Math.round(v * 100)}%`);
const EMPTY_Q = { text: "", options: ["", ""], answer: 0, difficulty: 2, explanation: "" };

function QuestionForm({ value, onChange }) {
  const set = (patch) => onChange({ ...value, ...patch });
  const setOption = (i, v) => set({ options: value.options.map((o, k) => (k === i ? v : o)) });
  return (
    <div className="stack">
      <input value={value.text} onChange={(e) => set({ text: e.target.value })} placeholder="Текст питання" />
      {value.options.map((o, i) => (
        <div key={i} className="row">
          <input type="radio" name="answer" checked={value.answer === i} onChange={() => set({ answer: i })}
                 title="Правильна відповідь" />
          <input value={o} onChange={(e) => setOption(i, e.target.value)} placeholder={`Варіант ${i + 1}`} />
        </div>
      ))}
      <div className="row">
        {value.options.length < 6 && (
          <button type="button" className="tab" onClick={() => set({ options: [...value.options, ""] })}>+ варіант</button>
        )}
        <label className="muted">Складність:{" "}
          <select value={value.difficulty} onChange={(e) => set({ difficulty: Number(e.target.value) })}>
            <option value={1}>1 (легке)</option>
            <option value={2}>2 (середнє)</option>
            <option value={3}>3 (складне)</option>
          </select>
        </label>
      </div>
      <input value={value.explanation} onChange={(e) => set({ explanation: e.target.value })}
             placeholder="Пояснення правильної відповіді (необов’язково)" />
    </div>
  );
}

export default function Editor() {
  const [courses, setCourses] = useState([]);
  const [course, setCourse] = useState("");
  const [data, setData] = useState(null);
  const [stats, setStats] = useState([]);
  const [topic, setTopic] = useState("");
  const [q, setQ] = useState(EMPTY_Q);
  const [newTopic, setNewTopic] = useState({ id: "", title: "", prerequisites: [] });
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    api.courses().then((list) => { setCourses(list); if (list[0]) setCourse(list[0].id); }).catch((e) => setError(e.message));
  }, []);

  const load = useCallback(() => {
    if (!course) return;
    Promise.all([api.teacherCourse(course), api.teacherQuestions(course)])
      .then(([d, s]) => { setData(d); setStats(s); setTopic((cur) => (d.topics.some((t) => t.id === cur) ? cur : d.topics[0]?.id || "")); })
      .catch((e) => setError(e.message));
  }, [course]);
  useEffect(() => { load(); }, [load]);

  const run = async (fn, ok) => {
    setError(""); setMessage("");
    try { await fn(); setMessage(ok); load(); return true; } catch (e) { setError(e.message); return false; }
  };

  const current = data?.topics.find((t) => t.id === topic);
  const flagged = stats.filter((s) => s.note && s.note !== "мало даних");

  return (
    <div className="card">
      <h2>Редактор курсу</h2>
      <div className="row">
        {courses.map((c) => (
          <button key={c.id} className={`tab ${c.id === course ? "active" : ""}`} onClick={() => setCourse(c.id)}>{c.title}</button>
        ))}
      </div>
      {error && <p className="error">{error}</p>}
      {message && <p className="muted">{message}</p>}

      <h3>Питання, що потребують перегляду</h3>
      {flagged.length === 0 ? (
        <p className="muted">Поки таких немає (для висновку потрібно щонайменше 5 відповідей на питання).</p>
      ) : (
        <div className="table-wrap"><table>
          <thead><tr><th>Тема</th><th>Питання</th><th>Спроб</th><th>Правильних</th><th>Складність</th><th>Зауваження</th></tr></thead>
          <tbody>{flagged.map((s) => (
            <tr key={s.question_id}>
              <td>{s.topic_title}</td><td>{s.text}</td><td>{s.attempts}</td><td>{pct(s.accuracy)}</td>
              <td>{s.difficulty} → {s.suggested_difficulty}</td><td>{s.note}</td>
            </tr>
          ))}</tbody>
        </table></div>
      )}

      {data && (
        <>
          <h3>Питання теми</h3>
          <select value={topic} onChange={(e) => setTopic(e.target.value)}>
            {data.topics.map((t) => <option key={t.id} value={t.id}>{t.title}</option>)}
          </select>
          {current && (
            <ul className="review">
              {current.questions.map((x) => {
                const st = stats.find((s) => s.question_id === x.id);
                return (
                  <li key={x.id}>
                    <span>{x.text} <span className="muted">(склад. {x.difficulty}{st && st.attempts ? `, правильних ${pct(st.accuracy)} з ${st.attempts}` : ""})</span></span>
                    <button className="tab" onClick={() => window.confirm("Видалити питання?") && run(() => api.deleteQuestion(topic, x.id), "Питання видалено")}>Видалити</button>
                  </li>
                );
              })}
            </ul>
          )}
          <h3>Нове питання</h3>
          <QuestionForm value={q} onChange={setQ} />
          <button onClick={async () => { if (await run(() => api.addQuestion(topic, q), "Питання додано")) setQ(EMPTY_Q); }}>
            Додати питання
          </button>

          <h3>Нова тема</h3>
          <p className="muted">Тема додається з першим питанням (форма вище). Граф перевіряється на помилки перед збереженням.</p>
          <div className="stack">
            <input value={newTopic.id} onChange={(e) => setNewTopic({ ...newTopic, id: e.target.value })} placeholder="Ідентифікатор (латиницею, напр. classes)" />
            <input value={newTopic.title} onChange={(e) => setNewTopic({ ...newTopic, title: e.target.value })} placeholder="Назва теми" />
            <label className="muted">Передумови (Ctrl/Cmd — кілька):
              <select multiple value={newTopic.prerequisites}
                      onChange={(e) => setNewTopic({ ...newTopic, prerequisites: [...e.target.selectedOptions].map((o) => o.value) })}>
                {data.topics.map((t) => <option key={t.id} value={t.id}>{t.title}</option>)}
              </select>
            </label>
            <button onClick={async () => {
              if (await run(() => api.addTopic(course, { ...newTopic, question: q }), "Тему додано")) {
                setNewTopic({ id: "", title: "", prerequisites: [] }); setQ(EMPTY_Q);
              }
            }}>Додати тему з питанням</button>
          </div>
        </>
      )}
    </div>
  );
}
