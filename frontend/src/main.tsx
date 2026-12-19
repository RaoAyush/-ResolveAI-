import { Admin, Queue, CasePage } from "./Workspace";
import { Chat } from "./Chat";
import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  BrowserRouter,
  Link,
  Routes,
  Route,
  Navigate,
  useParams,
  useLocation,
} from "react-router-dom";
import {
  QueryClientProvider,
  useQuery,
  useMutation,
} from "@tanstack/react-query";
import { client, request, renew, setToken, Session, money } from "./api";
import "./style.css";
function SignIn({ done }: { done: (s: Session) => void }) {
  const signup = useLocation().pathname === "/register";
  const send = useMutation({
    mutationFn: (form: FormData) =>
      request<Session>(
        signup ? "/auth/register" : "/auth/login",
        Object.fromEntries(form),
      ),
    onSuccess: done,
  });
  return (
    <main className="max-w-md mx-auto pt-16">
      <form
        className="card grid gap-5"
        onSubmit={(e) => {
          e.preventDefault();
          send.mutate(new FormData(e.currentTarget));
        }}
      >
        <small>NOVACART / SUPPORT</small>
        <h1>{signup ? "Create account" : "Welcome back"}</h1>
        <label>
          Store
          <select name="tenant_slug">
            <option value="novacart">NovaCart</option>
            <option value="sandbox">Sandbox</option>
          </select>
        </label>
        <label>
          Email
          <input type="email" name="email" required autoComplete="username" />
        </label>
        <label>
          Password
          <input
            name="password"
            type="password"
            minLength={12}
            maxLength={128}
            required
            autoComplete={signup ? "new-password" : "current-password"}
          />
        </label>
        <span>Use synthetic demo data only. Minimum 12 characters.</span>
        {send.error && <p role="alert">{send.error.message}</p>}
        <button disabled={send.isPending}>
          {signup ? "Register" : "Sign in"}
        </button>
        <Link to={signup ? "/login" : "/register"}>
          {signup ? "Sign in" : "Create account"}
        </Link>
      </form>
    </main>
  );
}
type Order = {
  reference: string;
  status: string;
  total_minor: number;
  currency: string;
  placed_at: string;
  delivery_note: string | null;
  items: { name: string; quantity: number; unit_price_minor: number }[];
};
function Orders() {
  const { orderId } = useParams();
  const q = useQuery({
    queryKey: ["orders", orderId],
    queryFn: () =>
      orderId
        ? request<Order>("/orders/" + encodeURIComponent(orderId)).then((o) => [
            o,
          ])
        : request<{ items: Order[] }>("/orders").then((p) => p.items),
  });
  return (
    <>
      <small>CUSTOMER WORKSPACE</small>
      <h1>{orderId || "Your orders"}</h1>
      {orderId && <Link to="/customer/orders">← All orders</Link>}
      {q.isPending ? (
        <p role="status">Loading orders…</p>
      ) : q.error ? (
        <p role="alert">
          {q.error.message} <button onClick={() => q.refetch()}>Retry</button>
        </p>
      ) : !q.data.length ? (
        <p>No orders yet.</p>
      ) : (
        q.data.map((o) => (
          <article key={o.reference} className="card my-4">
            <div className="flex flex-wrap justify-between gap-3 items-center">
              <div>
                <Link to={"/customer/orders/" + o.reference}>
                  {o.reference}
                </Link>
                <p>
                  {new Date(o.placed_at).toLocaleDateString("en-IN", {
                    dateStyle: "medium",
                  })}
                </p>
              </div>
              <small>{o.status}</small>
              <strong>{money(o.total_minor, o.currency)}</strong>
            </div>
            {orderId &&
              o.items.map((i) => (
                <p className="mt-5" key={i.name}>
                  {i.quantity} × {i.name} ·{" "}
                  {money(i.unit_price_minor, o.currency)} each
                </p>
              ))}
            {o.delivery_note && <p>Delivery note · {o.delivery_note}</p>}
          </article>
        ))
      )}
    </>
  );
}
function App() {
  const [s, change] = useState<Session | null | undefined>();
  const [dark, toggle] = useState(false);
  function update(v: Session | null) {
    client.clear();
    setToken(v?.access_token || "");
    change(v);
  }
  useEffect(() => {
    renew()
      .then(update)
      .catch(() => update(null));
    window.addEventListener("expired", () => update(null));
  }, []);
  const logout = useMutation({
    mutationFn: () => request("/auth/logout", {}),
    onSuccess: () => update(null),
  });
  const pages = [
    "overview",
    "policies",
    "rules",
    "users",
    "audit",
    "evaluation",
  ];
  const customer = s?.user.role === "customer";
  const home = customer
    ? "/customer/orders"
    : s?.user.role === "admin"
      ? "/admin/overview"
      : "/agent/queue";
  return (
    <div className={"min-h-screen " + (dark ? "night" : "")}>
      <header>
        <nav className="flex flex-wrap gap-4 items-center max-w-5xl mx-auto">
          <b className="mr-auto text-xl">◈ ResolveAI</b>
          {s && <small>{s.ai_mode.toUpperCase()} AI</small>}
          <button onClick={() => toggle(!dark)}>
            {dark ? "Light" : "Dark"}
          </button>
          {s && <button onClick={() => logout.mutate()}>Sign out</button>}
        </nav>
      </header>
      {logout.error && <p role="alert">Sign out failed. Retry.</p>}
      {s === undefined ? (
        <p>Connecting…</p>
      ) : !s ? (
        <Routes>
          <Route path="/register" element={<SignIn done={update} />} />
          <Route path="/login" element={<SignIn done={update} />} />
          <Route path="*" element={<Navigate to="/login" replace />} />
        </Routes>
      ) : (
        <main className="max-w-4xl mx-auto">
          <nav className="flex flex-wrap gap-5 mb-10">
            <span className="mr-auto">{s.user.email}</span>
            {customer && (
              <>
                <Link to={home}>Orders</Link>
                <Link to="/customer/chat">Support chat</Link>
                <Link to="/customer/tickets">My tickets</Link>
              </>
            )}
            {s.user.role === "admin" &&
              pages.map((p) => (
                <Link key={p} to={"/admin/" + p}>
                  {p}
                </Link>
              ))}
            {s.user.role === "agent" && <Link to="/agent/queue">Queue</Link>}
          </nav>
          <Routes>
            {customer && (
              <>
                <Route path={home} element={<Orders />} />
                <Route
                  path="/customer/tickets"
                  element={<Queue user={s.user.id} />}
                />
                <Route path="/customer/tickets/:id" element={<CasePage />} />
              </>
            )}
            {s.user.role === "agent" && (
              <>
                <Route
                  path="/agent/queue"
                  element={<Queue agent user={s.user.id} />}
                />
                <Route path="/agent/tickets/:id" element={<CasePage agent />} />
              </>
            )}
            {s.user.role === "admin" &&
              pages.map((page) => (
                <Route
                  key={page}
                  path={"/admin/" + page + (page === "policies" ? "/:id?" : "")}
                  element={<Admin page={page} />}
                />
              ))}
            {customer && (
              <Route path="/customer/chat/:id?" element={<Chat />} />
            )}
            {customer && (
              <Route path="/customer/orders/:orderId" element={<Orders />} />
            )}
            <Route path="*" element={<Navigate to={home} replace />} />
          </Routes>
        </main>
      )}
    </div>
  );
}
createRoot(document.getElementById("root")!).render(
  <QueryClientProvider client={client}>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </QueryClientProvider>,
);
