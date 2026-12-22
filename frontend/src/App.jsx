import { useEffect, useState } from "react";
import Courses from "./Courses.jsx";
import Dashboard from "./Dashboard.jsx";
import Icon from "./Icon.jsx";
import Learn from "./Learn.jsx";
import Profile from "./Profile.jsx";
import Teacher from "./Teacher.jsx";
import { api, clearSession, getSession, setSession } from "./api.js";

const STUDENT_NAV = [
  ["home", "Головна", "home"],
  ["courses", "Курси", "courses"],
  ["learn", "Навчання", "learn"],
  ["progress", "Мій прогрес", "progress"],
];
const TEACHER_NAV = [
  ["students", "Студенти", "students"],
  ["heatmap", "Теплова карта", "heatmap"],
  ["topics", "Теми", "topics"],
  ["editor", "Редактор курсу", "editor"],
];

function Brand() {
  return (
    <div className="brand">
      <div className="brand-mark"><Icon name="learn" size={22} /></div>
      <div><strong>EduPath</strong><span>персоналізоване навчання</span></div>
    </div>
  );
}

function AuthForm({ onDone }) {
  const [mode, setMode] = useState("login");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const call = mode === "login" ? api.login : api.register;
      const res = await call(username, password);
      setSession({ token: res.access_token, username: res.username, role: res.role });
      onDone();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="auth">
      <aside className="auth-side">
        <Brand />
        <div>
          <h1>Навчайтесь у своєму темпі</h1>
          <p>Система відстежує, що ви вже засвоїли, підбирає наступну тему й вчасно нагадує повторити пройдене.</p>
          <ul>
            <li><Icon name="target" size={18} /> Адаптивні питання за рівнем знань</li>
            <li><Icon name="clock" size={18} /> Нагадування про повторення</li>
            <li><Icon name="progress" size={18} /> Карта знань і прогрес по темах</li>
          </ul>
        </div>
        <small>Бакалаврська робота · КПІ ім. Ігоря Сікорського</small>
      </aside>
      <main className="auth-main">
        <form onSubmit={submit} className="auth-card">
          <h2>{mode === "login" ? "Вхід" : "Реєстрація"}</h2>
          <p className="muted">{mode === "login" ? "Раді бачити вас знову." : "Створіть обліковий запис студента."}</p>
          <label>Ім’я користувача
            <input value={username} onChange={(e) => setUsername(e.target.value)} placeholder="наприклад, anna" autoFocus />
          </label>
          <label>Пароль
            <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="від 6 символів" />
          </label>
          {error && <p className="error">{error}</p>}
          <button className="btn wide" type="submit" disabled={busy || !username || !password}>
            {mode === "login" ? "Увійти" : "Зареєструватися"}
          </button>
          <p className="muted center">
            {mode === "login" ? "Немає облікового запису? " : "Уже зареєстровані? "}
            <a href="#" onClick={(e) => { e.preventDefault(); setError(""); setMode(mode === "login" ? "register" : "login"); }}>
              {mode === "login" ? "Зареєструватися" : "Увійти"}
            </a>
          </p>
        </form>
      </main>
    </div>
  );
}

export default function App() {
  const [session, setSessionState] = useState(getSession());
  const isTeacher = session?.role === "teacher";
  const [page, setPage] = useState(() => localStorage.getItem("page") || "");
  const [courses, setCourses] = useState([]);
  const [course, setCourse] = useState(() => localStorage.getItem("course") || "");

  const nav = isTeacher ? TEACHER_NAV : STUDENT_NAV;
  const current = nav.some(([id]) => id === page) ? page : nav[0][0];

  useEffect(() => {
    if (!session) return;
    api.courses().then((list) => {
      setCourses(list);
      if (!list.some((c) => c.id === course)) setCourse(list[0]?.id || "");
    }).catch(() => {});
  }, [session]);

  const go = (id, courseId) => {
    if (courseId) { localStorage.setItem("course", courseId); setCourse(courseId); }
    localStorage.setItem("page", id);
    setPage(id);
  };

  const logout = () => {
    clearSession();
    localStorage.removeItem("page");
    setSessionState(null);
  };

  if (!session) return <AuthForm onDone={() => setSessionState(getSession())} />;

  const title = nav.find(([id]) => id === current)[1];
  const showCourseSwitch = !isTeacher && (current === "learn" || current === "progress") && courses.length > 1;

  return (
    <div className="shell">
      <aside className="sidebar">
        <Brand />
        <nav className="side-nav">
          <span className="side-label">{isTeacher ? "Кабінет викладача" : "Навчання"}</span>
          {nav.map(([id, label, icon]) => (
            <button key={id} className={id === current ? "side-link active" : "side-link"} onClick={() => go(id)}>
              <Icon name={icon} /> {label}
            </button>
          ))}
        </nav>
        <div className="side-user">
          <div className="avatar">{session.username.slice(0, 1).toUpperCase()}</div>
          <div><strong>{session.username}</strong><span>{isTeacher ? "викладач" : "студент"}</span></div>
          <button className="icon-btn" onClick={logout} title="Вийти" aria-label="Вийти"><Icon name="logout" size={18} /></button>
        </div>
      </aside>

      <div className="content">
        <header className="topbar">
          <h1>{title}</h1>
          {showCourseSwitch && (
            <div className="seg">
              {courses.map((c) => (
                <button key={c.id} className={c.id === course ? "seg-btn active" : "seg-btn"} onClick={() => go(current, c.id)}>{c.title}</button>
              ))}
            </div>
          )}
        </header>
        <main>
          {isTeacher ? <Teacher view={current} />
            : current === "home" ? <Dashboard userId={session.username} onOpen={go} />
            : current === "courses" ? <Courses userId={session.username} course={course} onOpen={go} />
            : !course ? <p className="muted">Завантаження…</p>
            : current === "learn" ? <Learn userId={session.username} course={course} />
            : <Profile userId={session.username} course={course} />}
        </main>
      </div>
    </div>
  );
}
