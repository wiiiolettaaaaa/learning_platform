import { useEffect, useState } from "react";
import Learn from "./Learn.jsx";
import Profile from "./Profile.jsx";
import Teacher from "./Teacher.jsx";
import { api, clearSession, getSession, setSession } from "./api.js";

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
    <main className="card narrow">
      <h1>Персоналізоване навчання</h1>
      <p className="muted">{mode === "login" ? "Увійдіть, щоб продовжити." : "Створіть обліковий запис студента."}</p>
      <form onSubmit={submit} className="stack">
        <input value={username} onChange={(e) => setUsername(e.target.value)} placeholder="Ім’я користувача" autoFocus />
        <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Пароль (від 6 символів)" />
        {error && <p className="error">{error}</p>}
        <button type="submit" disabled={busy || !username || !password}>
          {mode === "login" ? "Увійти" : "Зареєструватися"}
        </button>
      </form>
      <p className="muted">
        {mode === "login" ? "Немає облікового запису? " : "Уже зареєстровані? "}
        <a href="#" onClick={(e) => { e.preventDefault(); setError(""); setMode(mode === "login" ? "register" : "login"); }}>
          {mode === "login" ? "Зареєструватися" : "Увійти"}
        </a>
      </p>
    </main>
  );
}

export default function App() {
  const [session, setSessionState] = useState(getSession());
  const [tab, setTab] = useState("learn");
  const [courses, setCourses] = useState([]);
  const [course, setCourse] = useState(() => localStorage.getItem("course") || "");

  useEffect(() => {
    if (!session || session.role === "teacher") return;
    api.courses().then((list) => {
      setCourses(list);
      if (!list.some((c) => c.id === course)) setCourse(list[0]?.id || "");
    }).catch(() => {});
  }, [session]);

  const pickCourse = (id) => {
    localStorage.setItem("course", id);
    setCourse(id);
  };

  const logout = () => {
    clearSession();
    setSessionState(null);
  };

  if (!session) return <AuthForm onDone={() => setSessionState(getSession())} />;

  const isTeacher = session.role === "teacher";

  return (
    <div className="layout">
      <header>
        <strong>Персоналізоване навчання</strong>
        {isTeacher ? (
          <span className="muted">Кабінет викладача</span>
        ) : (
          <nav>
            <button className={tab === "learn" ? "tab active" : "tab"} onClick={() => setTab("learn")}>Навчання</button>
            <button className={tab === "profile" ? "tab active" : "tab"} onClick={() => setTab("profile")}>Профіль</button>
          </nav>
        )}
        {!isTeacher && courses.length > 1 && (
          <select value={course} onChange={(e) => pickCourse(e.target.value)} aria-label="Курс">
            {courses.map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}
          </select>
        )}
        <span className="muted">
          {session.username} · <a href="#" onClick={(e) => { e.preventDefault(); logout(); }}>вийти</a>
        </span>
      </header>
      <main>
        {isTeacher ? <Teacher /> : !course ? <p className="muted">Завантаження…</p> : tab === "learn" ? <Learn userId={session.username} course={course} /> : <Profile userId={session.username} course={course} />}
      </main>
    </div>
  );
}
