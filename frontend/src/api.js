const BASE = import.meta.env.VITE_API_URL || "http://localhost:8000";
const KEY = "session";

export const getSession = () => {
  try {
    return JSON.parse(localStorage.getItem(KEY));
  } catch {
    return null;
  }
};
export const setSession = (s) => localStorage.setItem(KEY, JSON.stringify(s));
export const clearSession = () => localStorage.removeItem(KEY);

async function request(path, options = {}, auth = true) {
  const headers = { "Content-Type": "application/json" };
  const session = getSession();
  if (auth && session?.token) headers.Authorization = `Bearer ${session.token}`;

  let res;
  try {
    res = await fetch(BASE + path, { ...options, headers });
  } catch {
    throw new Error("Не вдалося з’єднатися з сервером");
  }

  if (res.status === 401 && auth) {
    clearSession();
    window.location.reload();
    throw new Error("Сесія завершилась, увійдіть знову");
  }
  if (!res.ok) {
    let message = `Помилка сервера (${res.status})`;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") message = body.detail;
    } catch {
      /* залишаємо стандартне повідомлення */
    }
    throw new Error(message);
  }
  return res.json();
}

const credentials = (username, password) => ({ method: "POST", body: JSON.stringify({ username, password }) });

export const api = {
  login: (username, password) => request("/auth/login", credentials(username, password), false),
  register: (username, password) => request("/auth/register", credentials(username, password), false),
  courses: () => request("/courses"),
  topics: (course) => request(`/topics?course=${encodeURIComponent(course)}`),
  recommendation: (uid, course) =>
    request(`/recommendation/${encodeURIComponent(uid)}?course=${encodeURIComponent(course)}`),
  question: (topicId, exclude) =>
    request(`/topics/${topicId}/question${exclude ? `?exclude=${exclude}` : ""}`),
  check: (body) => request("/answers/check", { method: "POST", body: JSON.stringify(body) }),
  history: (uid, course) =>
    request(`/profile/${encodeURIComponent(uid)}/history?course=${encodeURIComponent(course)}`),
  teacherStudents: () => request("/teacher/students"),
  teacherTopics: () => request("/teacher/topics"),
  teacherHeatmap: (course) => request(`/teacher/heatmap?course=${encodeURIComponent(course)}`),
  review: (uid, course) => request(`/review/${encodeURIComponent(uid)}?course=${encodeURIComponent(course)}`),
  teacherQuestions: (course) => request(`/teacher/questions?course=${encodeURIComponent(course)}`),
  teacherCourse: (course) => request(`/teacher/course/${encodeURIComponent(course)}`),
  addQuestion: (topic, body) =>
    request(`/teacher/topics/${encodeURIComponent(topic)}/questions`, { method: "POST", body: JSON.stringify(body) }),
  deleteQuestion: (topic, id) =>
    request(`/teacher/topics/${encodeURIComponent(topic)}/questions/${encodeURIComponent(id)}`, { method: "DELETE" }),
  addTopic: (course, body) =>
    request(`/teacher/courses/${encodeURIComponent(course)}/topics`, { method: "POST", body: JSON.stringify(body) }),
  teacherStudent: (username) => request(`/teacher/students/${encodeURIComponent(username)}`),
  profile: (uid, course) => request(`/profile/${encodeURIComponent(uid)}?course=${encodeURIComponent(course)}`),
};
