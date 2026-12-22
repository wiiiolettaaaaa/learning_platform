import { useEffect, useState } from "react";
import { api } from "./api.js";
import { masteryColor } from "./KnowledgeMap.jsx";

// Теплова карта «студент × тема» для кабінету викладача.
function CourseHeatmap({ course }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api.teacherHeatmap(course).then(setData).catch((e) => setError(e.message));
  }, [course]);

  if (error) return <p className="error">{error}</p>;
  if (!data) return <p className="muted">Завантаження…</p>;
  if (!data.students.length) return <p className="muted">Студентів ще немає.</p>;

  return (
    <div className="table-wrap">
      <h3>{data.course_title}</h3>
      <table className="heat">
        <thead>
          <tr>
            <th>Студент</th>
            {data.topics.map((t) => <th key={t.id}>{t.title}</th>)}
          </tr>
        </thead>
        <tbody>
          {data.students.map((s) => (
            <tr key={s.user_id}>
              <td>{s.user_id}</td>
              {data.topics.map((t) => {
                const p = s.cells[t.id];
                const c = masteryColor(p === null ? undefined : p);
                return (
                  <td key={t.id} className="cell" style={{ background: c.fill }}
                    title={p === null ? "не розпочато" : `${Math.round(p * 100)}%`}>
                    {p === null ? "—" : `${Math.round(p * 100)}%`}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function Heatmaps() {
  const [courses, setCourses] = useState([]);
  useEffect(() => { api.courses().then(setCourses).catch(() => {}); }, []);
  return (
    <div className="card">
      <h2>Карта засвоєння по групі</h2>
      <p className="muted">Рядки — студенти (від найризикованіших), стовпці — теми. Колір показує рівень засвоєння.</p>
      {courses.map((c) => <CourseHeatmap key={c.id} course={c.id} />)}
    </div>
  );
}
