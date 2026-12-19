import { useState, ReactNode } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useQuery, useMutation } from "@tanstack/react-query";
import { request, client, money } from "./api";
type Row = Record<string, any>;
const stamp = (s: string) =>
  new Date(s).toLocaleString("en-IN", {
    dateStyle: "medium",
    timeStyle: "short",
  });
function useData<T>(path: string, interval = 0) {
  return useQuery({
    queryKey: [path],
    queryFn: () => request<T>(path),
    refetchInterval: interval || false,
  });
}
function useSave() {
  return useMutation({
    mutationFn: ({
      path,
      data = {},
      method = "POST",
    }: {
      path: string;
      data?: unknown;
      method?: string;
    }) => request<Row>(path, data, true, method),
    onSuccess: () => client.invalidateQueries(),
  });
}
function Notice({ op }: { op: ReturnType<typeof useSave> }) {
  return op.error ? (
    <p role="alert">{op.error.message}</p>
  ) : op.isPending ? (
    <p role="status">Saving…</p>
  ) : op.isSuccess ? (
    <small role="status">Saved</small>
  ) : null;
}
function Read<T>({
  path,
  children,
  interval,
}: {
  path: string;
  children: (x: T) => ReactNode;
  interval?: number;
}) {
  const q = useData<T>(path, interval);
  if (q.isPending) return <p role="status">Loading…</p>;
  if (q.error)
    return (
      <p role="alert">
        {q.error.message} <button onClick={() => q.refetch()}>Retry</button>
      </p>
    );
  return <>{children(q.data)}</>;
}
function Decision({ a, agent = false }: { a: Row; agent?: boolean }) {
  const op = useSave();
  const [reason, set] = useState("");
  const verbs = agent
    ? a.status === "AWAITING_HUMAN_APPROVAL"
      ? ["approve", "reject"]
      : a.status === "APPROVED"
        ? ["execute", "reject"]
        : []
    : a.status === "AWAITING_CUSTOMER_CONFIRMATION"
      ? ["confirm", "reject"]
      : [];
  return (
    <div className="inset">
      <strong>
        {a.operation.replaceAll("_", " ")} · {a.args.reference}
      </strong>
      <p>{a.args.value}</p>
      {a.args.amount_minor != null && (
        <p>Simulated only · {money(a.args.amount_minor, a.args.currency)}</p>
      )}
      <small>{a.status.replaceAll("_", " ")}</small>
      {verbs.length > 0 && (
        <>
          <p>
            Expires {stamp(a.expires_at)} · Rule v{a.rule_version}
          </p>
          {agent && (
            <label>
              Decision reason
              <input
                maxLength={300}
                value={reason}
                onChange={(e) => set(e.target.value)}
              />
            </label>
          )}
          <div className="actions">
            {verbs.map((v) => (
              <button
                key={v}
                disabled={op.isPending || (agent && !reason.trim())}
                onClick={() =>
                  op.mutate({
                    path:
                      (agent ? "/agent" : "") + "/actions/" + a.id + "/" + v,
                    data: { reason, payload_hash: a.payload_hash },
                  })
                }
              >
                {v === "execute"
                  ? "Execute simulation"
                  : v[0].toUpperCase() + v.slice(1)}
              </button>
            ))}
          </div>
        </>
      )}
      {a.receipt && <p>Simulation receipt · {a.receipt.id}</p>}
      {a.reason && <p>{a.reason}</p>}
      <Notice op={op} />
    </div>
  );
}
export function Meta({ m, agent = false }: { m?: Row; agent?: boolean }) {
  return (
    <>
      {m?.citations?.map((c: Row) => (
        <details key={c.chunk_id}>
          <summary>
            {c.title} · v{c.version} · p. {c.page}
          </summary>
          <blockquote>{c.quote}</blockquote>
        </details>
      ))}
      {!agent && m?.action_id && (
        <Read<Row> path={"/actions/" + m.action_id} interval={6000}>
          {(a) => <Decision a={a} />}
        </Read>
      )}
      {!agent && m?.ticket_id && (
        <Link to={"/customer/tickets/" + m.ticket_id}>Open ticket →</Link>
      )}
    </>
  );
}
export function Human({ id }: { id: string }) {
  const op = useSave();
  const go = useNavigate();
  return (
    <>
      <button
        className="secondary"
        disabled={op.isPending}
        onClick={() =>
          op.mutate(
            { path: "/conversations/" + id + "/human-request" },
            { onSuccess: (x) => go("/customer/tickets/" + x.id) },
          )
        }
      >
        Request a human
      </button>
      <Notice op={op} />
    </>
  );
}
export function Queue({
  agent = false,
  user,
}: {
  agent?: boolean;
  user: string;
}) {
  const [f, set] = useState<Record<string, string>>({});
  const op = useSave();
  const go = useNavigate();
  const choices = {
    status: [
      "OPEN",
      "ASSIGNED",
      "IN_PROGRESS",
      "WAITING_APPROVAL",
      "WAITING_CUSTOMER",
      "RESOLVED",
      "CLOSED",
    ],
    priority: ["URGENT", "HIGH", "NORMAL", "LOW"],
    assignment: ["unassigned", "mine"],
    sort: ["oldest", "priority", "sla"],
  };
  const base = agent ? "/agent/tickets/" : "/customer/tickets/";
  return (
    <>
      <small>NOVACART / SUPPORT</small>
      <h1>{agent ? "Agent queue" : "My tickets"}</h1>
      {agent && (
        <div className="filters">
          {Object.entries(choices).map(([k, v]) => (
            <label key={k}>
              {k}
              <select onChange={(e) => set({ ...f, [k]: e.target.value })}>
                {k !== "sort" && <option value="">All</option>}
                {v.map((x) => (
                  <option key={x}>{x}</option>
                ))}
              </select>
            </label>
          ))}
          <label>
            Category
            <input onChange={(e) => set({ ...f, category: e.target.value })} />
          </label>
          <label>
            Created since
            <input
              type="date"
              onChange={(e) =>
                set({
                  ...f,
                  since: e.target.value
                    ? new Date(e.target.value).toISOString()
                    : "",
                })
              }
            />
          </label>
        </div>
      )}
      <Notice op={op} />
      <Read<Row[]>
        path={
          "/tickets?" +
          new URLSearchParams(Object.entries(f).filter(([, v]) => v))
        }
        interval={5000}
      >
        {(list) =>
          list.length ? (
            list.map((t) => (
              <article className="card ticket" key={t.id}>
                <div>
                  <strong>{t.reference}</strong>
                  <p>{t.category.replaceAll("_", " ")}</p>
                </div>
                <small>
                  {t.priority} · {t.status}
                </small>
                <div>
                  Due {stamp(t.due_at)}
                  <p>Opened {stamp(t.created_at)}</p>
                </div>
                {!agent || t.assigned_agent_id === user ? (
                  <Link to={base + t.id}>View case →</Link>
                ) : t.assigned_agent_id ? (
                  "Assigned"
                ) : (
                  <button
                    disabled={op.isPending}
                    onClick={() =>
                      op.mutate(
                        { path: "/agent/tickets/" + t.id + "/claim" },
                        { onSuccess: () => go(base + t.id) },
                      )
                    }
                  >
                    Claim
                  </button>
                )}
              </article>
            ))
          ) : (
            <p>No matching tickets.</p>
          )
        }
      </Read>
    </>
  );
}
const transitions: Record<string, string[]> = {
  ASSIGNED: ["IN_PROGRESS"],
  IN_PROGRESS: ["WAITING_CUSTOMER", "WAITING_APPROVAL", "RESOLVED"],
  WAITING_APPROVAL: ["IN_PROGRESS"],
  WAITING_CUSTOMER: ["IN_PROGRESS"],
  RESOLVED: ["CLOSED", "OPEN"],
  CLOSED: ["OPEN"],
};
export function CasePage({ agent = false }: { agent?: boolean }) {
  const { id } = useParams();
  const op = useSave();
  const go = useNavigate();
  const [text, set] = useState("");
  const path = "/tickets/" + id;
  return (
    <Read<Row> path={path} interval={3500}>
      {(t) => (
        <>
          <small>
            {t.priority} · {t.status} · {t.mode}
          </small>
          <h1>{t.reference}</h1>
          <p>{t.summary}</p>
          <div className="grid md:grid-cols-[3fr_2fr] gap-4 mt-5">
            <section className="card min-w-0">
              <h2>Conversation</h2>
              {t.messages.map((m: Row) => (
                <div className="bubble" key={m.seq}>
                  <small>{m.sender_type.toUpperCase()}</small>
                  <p>{m.text}</p>
                  <Meta m={{ citations: m.metadata?.citations }} agent />
                </div>
              ))}
              {!["CLOSED", "RESOLVED"].includes(t.status) && (
                <>
                  <label>
                    Reply
                    <textarea
                      value={text}
                      maxLength={2000}
                      onChange={(e) => set(e.target.value)}
                    />
                  </label>
                  <div className="actions">
                    {agent && (
                      <button
                        className="secondary"
                        onClick={() =>
                          set(
                            "I’m reviewing your " +
                              t.category.replaceAll("_", " ") +
                              " request under " +
                              t.reference +
                              ". I’ll share the decision here.",
                          )
                        }
                      >
                        Draft reply
                      </button>
                    )}
                    <button
                      disabled={op.isPending || !text.trim()}
                      onClick={() =>
                        op.mutate(
                          {
                            path: path + "/messages",
                            data: {
                              text,
                              client_message_id: crypto.randomUUID(),
                            },
                          },
                          { onSuccess: () => set("") },
                        )
                      }
                    >
                      Send reply
                    </button>
                  </div>
                </>
              )}
              <Notice op={op} />
            </section>
            <aside className="card min-w-0">
              <h2>Case details</h2>
              <p>Target · {stamp(t.due_at)}</p>
              {agent && (
                <div className="actions">
                  {!["CLOSED", "RESOLVED"].includes(t.status) && (
                    <button
                      disabled={op.isPending}
                      onClick={() =>
                        op.mutate({
                          path: "/agent" + path + "/human-mode",
                          data: { enabled: t.mode !== "HUMAN_LOCKED" },
                        })
                      }
                    >
                      {t.mode === "AI" ? "Take over" : "Release chat"}
                    </button>
                  )}
                  {transitions[t.status]?.map((status) => (
                    <button
                      className="secondary"
                      key={status}
                      disabled={op.isPending}
                      onClick={() =>
                        op.mutate(
                          {
                            path: "/agent" + path + "/transition",
                            data: { status },
                          },
                          {
                            onSuccess: () => {
                              if (status === "OPEN") go("/agent/queue");
                            },
                          },
                        )
                      }
                    >
                      {status === "OPEN"
                        ? "Reopen"
                        : status.replaceAll("_", " ")}
                    </button>
                  ))}
                </div>
              )}
              {t.actions.map((a: Row) => (
                <Decision a={a} agent={agent} key={a.id} />
              ))}
              {!agent &&
                ["CLOSED", "RESOLVED"].includes(t.status) &&
                (t.feedback ? (
                  <p>Thank you for rating your experience.</p>
                ) : (
                  <div className="actions">
                    Rate 1–5{" "}
                    {[1, 2, 3, 4, 5].map((rating) => (
                      <button
                        key={rating}
                        onClick={() =>
                          op.mutate({
                            path: path + "/feedback",
                            data: { rating },
                          })
                        }
                      >
                        {rating}
                      </button>
                    ))}
                  </div>
                ))}
            </aside>
          </div>
        </>
      )}
    </Read>
  );
}
function Policies() {
  const { id } = useParams();
  const op = useSave();
  return (
    <>
      <form
        className="card grid gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          const form = e.currentTarget;
          op.mutate(
            {
              path: "/admin/documents" + (id ? "/" + id + "/versions" : ""),
              data: new FormData(form),
            },
            { onSuccess: () => form.reset() },
          );
        }}
      >
        <h2>{id ? "Add a version" : "New policy"}</h2>
        <label>
          Policy title
          <input name="title" required maxLength={120} />
        </label>
        <label>
          Policy file
          <input
            name="file"
            required
            type="file"
            accept=".pdf,.txt,.md,.docx"
          />
        </label>
        <button disabled={op.isPending}>Upload draft</button>
      </form>
      <Notice op={op} />
      <Read<Row[]> path="/admin/documents">
        {(list) =>
          list
            .filter((x) => !id || x.document_id === id)
            .map((x) => (
              <article key={x.id} className="card my-3">
                <Link to={"/admin/policies/" + x.document_id}>
                  {x.title} · v{x.version_no}
                </Link>
                <p>
                  {x.state} · {x.status} {x.error_code} · {x.embedding_config}
                </p>
                <div className="actions">
                  {(x.state === "DRAFT"
                    ? ["publish", "reindex"]
                    : x.state === "ACTIVE"
                      ? ["retire", "reindex"]
                      : []
                  ).map((v) => (
                    <button
                      key={v}
                      disabled={op.isPending || x.status === "FAILED"}
                      onClick={() => {
                        if (
                          v === "reindex" ||
                          confirm(v + " " + x.title + " v" + x.version_no + "?")
                        )
                          op.mutate({
                            path: "/admin/versions/" + x.id + "/" + v,
                          });
                      }}
                    >
                      {v}
                    </button>
                  ))}
                </div>
              </article>
            ))
        }
      </Read>
      {id && (
        <Read<Row[]> path={"/admin/documents/" + id}>
          {(chunks) =>
            chunks.map((c, i) => (
              <details key={i}>
                <summary>
                  v{c.version_no} · page {c.page} · {c.section}
                </summary>
                {c.content}
              </details>
            ))
          }
        </Read>
      )}
    </>
  );
}
function Cards({ data }: { data: Row }) {
  return (
    <div className="filters">
      {Object.entries(data).map(([k, v]) => (
        <div className="card" key={k}>
          <small>{k.replaceAll("_", " ").toUpperCase()}</small>
          <h2>{v ?? "—"}</h2>
        </div>
      ))}
    </div>
  );
}
export function Admin({ page }: { page: string }) {
  const op = useSave();
  const rules = page === "rules";
  const users = page === "users";
  return (
    <>
      <small>ADMIN / NOVACART</small>
      <h1>
        {page === "overview"
          ? "Admin overview"
          : page[0].toUpperCase() + page.slice(1)}
      </h1>
      <Notice op={op} />
      {page === "overview" ? (
        <>
          <p>Local demo · includes synthetic activity</p>
          <Read<Row> path="/admin/metrics" interval={5000}>
            {(x) => <Cards data={x} />}
          </Read>
        </>
      ) : page === "policies" ? (
        <Policies />
      ) : page === "evaluation" ? (
        <>
          <p>
            Mock routing and retrieval checks on the fixed synthetic dataset. No
            business actions execute.
          </p>
          <button
            disabled={op.isPending}
            onClick={() => op.mutate({ path: "/admin/evaluation/runs" })}
          >
            Run evaluation
          </button>
          <Read<Row[]> path="/admin/evaluation/runs" interval={4000}>
            {(list) =>
              list.map((x) => (
                <article data-run={x.id} className="card my-4" key={x.id}>
                  <strong>
                    {stamp(x.created_at)} · {x.status}
                  </strong>
                  {x.metrics_json && (
                    <>
                      <Cards
                        data={Object.fromEntries(
                          Object.entries(x.metrics_json).filter(
                            ([, v]) => typeof v === "number",
                          ),
                        )}
                      />
                      <details>
                        <summary>Failed cases and confusion matrix</summary>
                        <pre>{JSON.stringify(x.metrics_json, null, 2)}</pre>
                      </details>
                    </>
                  )}
                </article>
              ))
            }
          </Read>
        </>
      ) : (
        <>
          {rules && (
            <form
              className="card"
              onSubmit={(e) => {
                e.preventDefault();
                const data = new FormData(e.currentTarget);
                op.mutate({
                  path: "/admin/rulesets",
                  data: {
                    return_days: Number(data.get("days")),
                    allow_notes: data.has("notes"),
                    allow_cancellation: data.has("cancel"),
                  },
                });
              }}
            >
              <label>
                Return window in days
                <input
                  required
                  type="number"
                  name="days"
                  min="1"
                  max="60"
                  defaultValue={14}
                />
              </label>
              <label>
                <input type="checkbox" name="notes" defaultChecked /> Delivery
                notes
              </label>
              <label>
                <input type="checkbox" name="cancel" defaultChecked />{" "}
                Cancellation requests
              </label>
              <button>Create rule draft</button>
            </form>
          )}
          <Read<Row[]> path={"/admin/" + (rules ? "rulesets" : page)}>
            {(list) =>
              list.map((x, i) => (
                <article className="card my-3" key={x.id || i}>
                  {users ? (
                    <>
                      <strong>{x.email}</strong> · {x.status}
                      <select
                        aria-label={"Role for " + x.email}
                        value={x.role}
                        onChange={(e) => {
                          const role = e.target.value;
                          if (confirm("Change role and revoke sessions?"))
                            op.mutate({
                              path: "/admin/users/" + x.id + "/role",
                              data: { role },
                              method: "PATCH",
                            });
                        }}
                      >
                        {["customer", "agent", "admin"].map((z) => (
                          <option key={z}>{z}</option>
                        ))}
                      </select>
                    </>
                  ) : rules ? (
                    <>
                      <strong>
                        v{x.version_no} · {x.state}
                      </strong>
                      <p>
                        {x.typed_rules_json.return_days} days · Notes{" "}
                        {x.typed_rules_json.allow_notes ? "on" : "off"} ·
                        Cancellations{" "}
                        {x.typed_rules_json.allow_cancellation ? "on" : "off"}
                      </p>
                      {x.state === "DRAFT" && (
                        <button
                          onClick={() => {
                            if (
                              confirm(
                                "Publish rules and invalidate outstanding proposals?",
                              )
                            )
                              op.mutate({
                                path: "/admin/rulesets/" + x.id + "/publish",
                              });
                          }}
                        >
                          Publish rules
                        </button>
                      )}
                    </>
                  ) : (
                    <>
                      <small>
                        {stamp(x.occurred_at)} · {x.actor_type}
                      </small>
                      <p>
                        {x.event} · {x.entity_type}
                      </p>
                      <details>
                        <summary>Trace</summary>
                        <pre>{JSON.stringify(x, null, 2)}</pre>
                      </details>
                    </>
                  )}
                </article>
              ))
            }
          </Read>
        </>
      )}
    </>
  );
}
