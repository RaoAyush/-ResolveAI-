import { Human, Meta } from "./Workspace";
import type { components } from "./types";
import { useState } from "react";
import { useQuery, useMutation } from "@tanstack/react-query";
import { Link, useNavigate, useParams } from "react-router-dom";
import { request, client } from "./api";
type Thread = components["schemas"]["Thread"];
type Message = components["schemas"]["Message"];
const path = "/conversations";
export function Chat() {
  const { id } = useParams();
  const go = useNavigate();
  const q = useQuery({
    queryKey: ["threads"],
    queryFn: () => request<Thread[]>(path),
  });
  const start = useMutation({
    mutationFn: () => request<Thread>(path, {}),
    onSuccess: (t) => {
      client.invalidateQueries({ queryKey: ["threads"] });
      go("/customer/chat/" + t.id);
    },
  });
  return (
    <>
      <small>NOVACART</small>
      <h1>Support chat</h1>
      <p className="mb-5">
        AI may process your message. Use fictional data only. Never enter
        passwords, OTPs or payment details.
      </p>
      <div className="grid md:grid-cols-[200px_1fr] gap-5">
        <aside>
          <button disabled={start.isPending} onClick={() => start.mutate()}>
            New chat
          </button>
          {start.error && <p role="alert">{start.error.message}</p>}
          {q.isPending ? (
            " Loading…"
          ) : q.error ? (
            <button onClick={() => q.refetch()}>Retry history</button>
          ) : (
            q.data.map((t) => (
              <Link
                className="block my-3"
                key={t.id}
                to={"/customer/chat/" + t.id}
              >
                {t.title} · {t.id.slice(0, 5)}
              </Link>
            ))
          )}
        </aside>
        {id ? (
          <Timeline key={id} id={id} />
        ) : (
          <p>Start a new chat or open an earlier one.</p>
        )}
      </div>
    </>
  );
}
function Timeline({ id }: { id: string }) {
  const url = path + "/" + encodeURIComponent(id) + "/messages";
  const [draft, edit] = useState("");
  const q = useQuery({
    queryKey: [url],
    refetchInterval: 3500,
    queryFn: () => request<Message[]>(url),
  });
  const send = useMutation({
    mutationFn: (data: { client_message_id: string; text: string }) =>
      request(url, data),
    onSuccess: () => {
      edit("");
      q.refetch();
    },
  });
  if (q.isPending) return <p>Loading messages…</p>;
  if (q.error)
    return (
      <p role="alert">
        {q.error.message} <button onClick={() => q.refetch()}>Retry</button>
      </p>
    );
  return (
    <section className="card min-w-0">
      <Human id={id} />
      <details>
        <summary>Example requests</summary>
        {[
          "What is your return policy?",
          "Where is NC-1001?",
          "Delivery note NC-1001: Leave at reception",
          "Contact preference: email",
          "Refund NC-1003",
          "Change address NC-1001: Demo Avenue",
        ].map((x) => (
          <button className="secondary my-1" key={x} onClick={() => edit(x)}>
            {x}
          </button>
        ))}
      </details>
      <div role="log" className="grid gap-4">
        {!q.data.length && <p>Try “Where is NC-1001?”</p>}
        {q.data.map((m) => (
          <div
            key={m.id}
            className={m.sender_type === "customer" ? "text-right" : ""}
          >
            <small>
              {m.sender_type === "customer"
                ? "YOU"
                : m.sender_type === "agent"
                  ? "HUMAN AGENT"
                  : "AI ASSISTANT"}
            </small>
            <p>{m.text}</p>
            <Meta m={m.metadata} />
          </div>
        ))}
        {send.isPending && <p>Checking your request…</p>}
      </div>
      <form
        className="mt-5"
        onSubmit={(e) => {
          e.preventDefault();
          if (draft.trim() && !send.isPending)
            send.mutate(
              send.isError && send.variables.text === draft
                ? send.variables
                : { text: draft, client_message_id: crypto.randomUUID() },
            );
        }}
      >
        <label>
          Message
          <textarea
            required
            disabled={send.isPending}
            maxLength={2000}
            value={draft}
            onChange={(e) => edit(e.target.value)}
          />
        </label>
        {send.error && <p role="alert">{send.error.message}</p>}
        <button disabled={!draft.trim() || send.isPending} className="mt-3">
          {send.error ? "Retry" : "Send"}
        </button>
      </form>
    </section>
  );
}
