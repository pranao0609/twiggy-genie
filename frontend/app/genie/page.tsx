"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type KeyboardEvent, useCallback, useEffect, useRef, useState } from "react";
import { agentApi, cartApi, catalogueApi, getStoredToken, ordersApi } from "@/lib/api";
import { formatInr } from "@/lib/formatters";
import type {
  AgentStreamEvent,
  CartSnapshot,
  ConversationSummary,
  LiveTimelineEntry,
  OrderDetail,
  OrderPreviewResponse,
} from "@/lib/types";

interface ChatMsg {
  id: string;
  role: "user" | "assistant";
  content: string;
  timeline?: LiveTimelineEntry[];
  preview?: OrderPreviewResponse | null;
  requiresHv?: boolean;
  placedOrder?: OrderDetail | null;
  streaming?: boolean;
  timestamp: string;
}

const DEFAULT_PROMPTS = [
  "What should I eat for dinner?",
  "Find open restaurants",
  "View cart",
  "Preview my order",
];

function parseNumberedOptions(content: string): Array<{ index: number; label: string }> {
  const results: Array<{ index: number; label: string }> = [];
  for (const line of content.split("\n")) {
    const m = line.match(/^\s*(\d+)\.\s+(.+)$/);
    if (m) {
      results.push({ index: Number(m[1]), label: m[2].trim() });
    }
  }
  return results;
}

function nowClock(): string {
  return new Date().toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" });
}

function makeWelcomeMessage(): ChatMsg {
  return {
    id: "welcome",
    role: "assistant",
    content:
      "Hello! What would you like to eat today?\n\nI can help you discover restaurants, compare dishes, manage your cart, and place your order safely.",
    timestamp: "",
  };
}

function statusGlyph(status: LiveTimelineEntry["status"]): string {
  if (status === "completed") return "✓";
  if (status === "failed") return "✕";
  if (status === "retrying") return "↻";
  return "…";
}

function applyStreamEventToTimeline(
  prev: LiveTimelineEntry[],
  evt: AgentStreamEvent,
): LiveTimelineEntry[] {
  const d = evt.data;
  if (evt.type === "agent.status") {
    const stage = String(d.stage || "status");
    const label = String(d.label || stage);
    const status = d.status === "completed" ? "completed" : "running";
    const existingIdx = prev.findIndex((x) => x.kind === "status" && x.id === `status:${stage}`);
    if (existingIdx >= 0) {
      const next = [...prev];
      next[existingIdx] = { ...next[existingIdx], label, status };
      return next;
    }
    return [...prev, { id: `status:${stage}`, kind: "status", label, status }];
  }
  if (evt.type === "tool.started") {
    const tool = String(d.tool || "tool");
    const inputSummary = typeof d.input_summary === "string" ? d.input_summary : undefined;
    return [
      ...prev,
      {
        id: `tool:${tool}:${evt.sequence}`,
        kind: "tool",
        label: tool,
        status: "running",
        summary: inputSummary,
      },
    ];
  }
  if (evt.type === "tool.retry") {
    const tool = String(d.tool || "tool");
    const reason = typeof d.reason === "string" ? d.reason : "Retrying";
    const attempt = d.attempt ? `attempt ${String(d.attempt)}` : "retrying";
    const next = [...prev];
    for (let i = next.length - 1; i >= 0; i -= 1) {
      if (next[i].kind === "tool" && next[i].label === tool && next[i].status === "running") {
        next[i] = { ...next[i], status: "retrying", summary: `${attempt}: ${reason}` };
        return next;
      }
    }
    return [...next, { id: `retry:${tool}:${evt.sequence}`, kind: "tool", label: tool, status: "retrying", summary: reason }];
  }
  if (evt.type === "tool.completed") {
    const tool = String(d.tool || "tool");
    const latencyMs = typeof d.latency_ms === "number" ? d.latency_ms : undefined;
    const summary = typeof d.summary === "string" ? d.summary : undefined;
    const next = [...prev];
    for (let i = next.length - 1; i >= 0; i -= 1) {
      if (next[i].kind === "tool" && next[i].label === tool && (next[i].status === "running" || next[i].status === "retrying")) {
        next[i] = { ...next[i], status: "completed", latencyMs, summary };
        return next;
      }
    }
    return [...next, { id: `tool:${tool}:${evt.sequence}`, kind: "tool", label: tool, status: "completed", latencyMs, summary }];
  }
  if (evt.type === "tool.failed") {
    const tool = String(d.tool || "tool");
    const latencyMs = typeof d.latency_ms === "number" ? d.latency_ms : undefined;
    const summary = typeof d.summary === "string" ? d.summary : undefined;
    const errorCode = typeof d.error_code === "string" ? d.error_code : undefined;
    const next = [...prev];
    for (let i = next.length - 1; i >= 0; i -= 1) {
      if (next[i].kind === "tool" && next[i].label === tool && (next[i].status === "running" || next[i].status === "retrying")) {
        next[i] = { ...next[i], status: "failed", latencyMs, summary, errorCode };
        return next;
      }
    }
    return [...next, { id: `tool:${tool}:${evt.sequence}`, kind: "tool", label: tool, status: "failed", latencyMs, summary, errorCode }];
  }
  if (evt.type === "approval.required") {
    const summary = typeof d.summary === "string" ? d.summary : "Waiting for your approval";
    return [
      ...prev,
      {
        id: `approval:${evt.sequence}`,
        kind: "approval",
        label: d.requires_high_value_approval ? "High-value approval required" : "Waiting for your confirmation",
        status: "running",
        summary,
      },
    ];
  }
  return prev;
}

function TimelinePanel({ entries, live }: { entries: LiveTimelineEntry[]; live?: boolean }) {
  if (!entries.length) return null;
  const content = (
    <div className="timeline-live" aria-label="Agent execution timeline">
      {entries.map((entry, idx) => (
        <div key={entry.id}>
          <div className="timeline-live-row">
            <span className="timeline-live-label">
              <span aria-hidden="true">[{idx + 1}]</span>
              <span>{entry.label}</span>
            </span>
            <span className="timeline-live-meta">
              {statusGlyph(entry.status)}
              {entry.latencyMs !== undefined ? ` ${entry.latencyMs} ms` : ""}
            </span>
          </div>
          {entry.summary && <div className="timeline-live-summary">{entry.summary}</div>}
        </div>
      ))}
    </div>
  );
  if (live) return content;
  return (
    <details className="text-xs muted" style={{ maxWidth: 460 }}>
      <summary style={{ cursor: "pointer" }}>Execution trace ({entries.length} steps)</summary>
      <div className="mt-1">{content}</div>
    </details>
  );
}

export default function GenieChatPage() {
  const router = useRouter();
  const [prompts, setPrompts] = useState(DEFAULT_PROMPTS);
  const [threadId, setThreadId] = useState<string | null>(null);
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [cart, setCart] = useState<CartSnapshot | null>(null);
  const [liveCartBadge, setLiveCartBadge] = useState<{ itemCount: number; totalInr: number } | null>(null);
  const [messages, setMessages] = useState<ChatMsg[]>([makeWelcomeMessage()]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [approving, setApproving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // High-value approval token kept strictly in React memory (NEVER localStorage/sessionStorage).
  const [hvToken, setHvToken] = useState<string | null>(null);
  const endRef = useRef<HTMLDivElement | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const threadIdRef = useRef<string | null>(null);
  const updateThreadId = useCallback((next: string | null) => {
    threadIdRef.current = next;
    setThreadId(next);
  }, []);

  const syncCartAndHistory = useCallback(async () => {
    const [cartRes, convRes] = await Promise.all([cartApi.get(), agentApi.listConversations()]);
    if (cartRes.ok) {
      setCart(cartRes.data);
      const itemCount = cartRes.data.items.reduce((sum, it) => sum + it.quantity, 0);
      setLiveCartBadge({ itemCount, totalInr: cartRes.data.grand_total_inr });
    }
    if (convRes.ok) {
      setConversations(convRes.data);
    }
  }, []);

  useEffect(() => {
    if (!getStoredToken()) {
      router.replace("/login");
      return;
    }
    void syncCartAndHistory();
    // The authenticated catalogue defaults to the profile city and applies dietary filters.
    let active = true;
    void catalogueApi.listRestaurants({ only_open: true, page_size: 5 }).then((result) => {
      if (!active || !result.ok) return;
      for (const restaurant of result.data.items) {
        const dish = restaurant.matching_dishes?.find((item) => item.safety_status === "safe");
        if (!restaurant.availability.is_orderable || !dish) continue;
        const name = dish.name.split(" (")[0];
        setPrompts([
          `Order ${name} from ${restaurant.name}`,
          `Find restaurants in ${restaurant.city}`,
          ...DEFAULT_PROMPTS.slice(2),
        ]);
        break;
      }
    });
    return () => {
      active = false;
      abortRef.current?.abort();
    };
  }, [router, syncCartAndHistory]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, sending]);

  async function restoreConversation(targetThreadId: string) {
    abortRef.current?.abort();
    if (!targetThreadId) {
      updateThreadId(null);
      setHvToken(null);
      setMessages([makeWelcomeMessage()]);
      return;
    }
    setError(null);
    const res = await agentApi.getConversation(targetThreadId);
    if (!res.ok) {
      if (res.statusCode === 401) {
        router.replace("/login");
        return;
      }
      setError(res.message);
      return;
    }
    updateThreadId(res.data.thread_id);
    setHvToken(null);
    setMessages(
      res.data.messages.map((m) => ({
        id: m.id,
        role: m.role === "user" ? "user" : "assistant",
        content: m.content,
        timestamp: new Date(m.created_at).toLocaleTimeString("en-IN", {
          hour: "2-digit",
          minute: "2-digit",
        }),
      })),
    );
  }

  function handleStopStream() {
    abortRef.current?.abort();
  }

  async function sendMessage(text: string, approvalTokenOverride?: string | null) {
    const trimmed = text.trim();
    if (!trimmed || sending) return;
    setError(null);
    setInput("");

    const userMsgId = `u_${Date.now()}`;
    const assistantMsgId = `a_${Date.now()}`;
    setMessages((prev) => [
      ...prev,
      { id: userMsgId, role: "user", content: trimmed, timestamp: nowClock() },
      {
        id: assistantMsgId,
        role: "assistant",
        content: "",
        timeline: [],
        streaming: true,
        timestamp: nowClock(),
      },
    ]);

    const controller = new AbortController();
    abortRef.current = controller;
    setSending(true);

    const res = await agentApi.streamChat(
      {
        thread_id: threadIdRef.current,
        message: trimmed,
        high_value_approval_token: approvalTokenOverride ?? hvToken,
      },
      {
        signal: controller.signal,
        onEvent: (evt) => {
          if (evt.conversation_id) {
            if (!threadIdRef.current) {
              updateThreadId(evt.conversation_id);
            }
          }

          if (evt.type === "cart.updated") {
            const count = Number(evt.data.item_count || 0);
            const total = Number(evt.data.grand_total_inr || 0);
            setLiveCartBadge({ itemCount: count, totalInr: total });
          }

          if (evt.type === "response.delta") {
            const delta = typeof evt.data.delta === "string" ? evt.data.delta : "";
            if (!delta) return;
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantMsgId ? { ...m, content: `${m.content}${delta}` } : m,
              ),
            );
            return;
          }

          if (evt.type === "stream.completed") {
            const wfStatus = String(evt.data.workflow_status || "idle");
            const reply = typeof evt.data.assistant_reply === "string" ? evt.data.assistant_reply : "";
            const preview = (evt.data.pending_preview as OrderPreviewResponse | null) || null;
            const requiresHv = Boolean(evt.data.requires_high_value_approval);
            const placedOrder =
              wfStatus === "order_placed" ? ((evt.data.current_order as OrderDetail | null) || null) : null;
            if (typeof evt.data.thread_id === "string") {
              updateThreadId(evt.data.thread_id);
            }
            if (wfStatus === "order_placed" || wfStatus === "idle") {
              setHvToken(null);
            }
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantMsgId
                  ? {
                      ...m,
                      content: reply || m.content,
                      preview,
                      requiresHv,
                      placedOrder,
                      streaming: false,
                      timeline: (m.timeline || []).map((entry) =>
                        entry.kind === "status" && entry.status === "running"
                          ? { ...entry, status: "completed" }
                          : entry,
                      ),
                    }
                  : m,
              ),
            );
            return;
          }

          if (evt.type === "stream.error") {
            const errMsg =
              typeof evt.data.message === "string"
                ? evt.data.message
                : "Unable to complete Genie request.";
            setError(errMsg);
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantMsgId
                  ? {
                      ...m,
                      content: m.content || errMsg,
                      streaming: false,
                      timeline: (m.timeline || []).map((entry) =>
                        entry.kind === "status" && entry.status === "running"
                          ? { ...entry, status: "failed" }
                          : entry,
                      ),
                    }
                  : m,
              ),
            );
            return;
          }

          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantMsgId
                ? { ...m, timeline: applyStreamEventToTimeline(m.timeline || [], evt) }
                : m,
            ),
          );
        },
      },
    );

    abortRef.current = null;
    setSending(false);

    if (!res.ok) {
      if (res.statusCode === 401) {
        router.replace("/login");
        return;
      }
      if (res.code !== "ABORTED") {
        setError(res.message);
      }
      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantMsgId
            ? {
                ...m,
                content: m.content || (res.code === "ABORTED" ? "Streaming stopped." : res.message),
                streaming: false,
              }
            : m,
        ),
      );
    }

    void syncCartAndHistory();
  }

  async function handleApproveHighValue(preview: OrderPreviewResponse) {
    if (approving || sending) return;
    setError(null);
    setApproving(true);
    const res = await ordersApi.approveHighValue(preview.confirmation_id, preview.grand_total_inr);
    setApproving(false);
    if (!res.ok) {
      setError(res.message);
      return;
    }
    setHvToken(res.data.high_value_approval_token);
    await sendMessage("Yes, place it", res.data.high_value_approval_token);
  }

  function handleKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      void sendMessage(input);
    }
  }

  const cartItemCount =
    liveCartBadge !== null
      ? liveCartBadge.itemCount
      : cart
        ? cart.items.reduce((sum, it) => sum + it.quantity, 0)
        : 0;
  const cartTotalInr = liveCartBadge !== null ? liveCartBadge.totalInr : (cart?.grand_total_inr ?? 0);

  return (
    <div className="form-stack">
      <div className="row-between">
        <div>
          <h1>Genie Assistant</h1>
          <p className="muted text-sm">Ask naturally in English, Hinglish, or Hindi — every dish is checked against your profile.</p>
        </div>
        <div className="row">
          {conversations.length > 0 && (
            <select
              id="genie-conversations"
              name="conversation_id"
              aria-label="Recent conversations"
              className="select"
              style={{ maxWidth: 220 }}
              value={threadId || ""}
              onChange={(e) => void restoreConversation(e.target.value)}
            >
              <option value="">Recent chats...</option>
              {conversations.slice(0, 10).map((c) => (
                <option key={c.thread_id} value={c.thread_id}>
                  {c.title.slice(0, 36)}
                </option>
              ))}
            </select>
          )}
          <Link href="/cart" className="btn btn-secondary btn-sm">
            Cart{cartItemCount > 0 ? ` (${cartItemCount} · ${formatInr(cartTotalInr)})` : ""}
          </Link>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => {
              abortRef.current?.abort();
              updateThreadId(null);
              setHvToken(null);
              setError(null);
              setMessages([makeWelcomeMessage()]);
            }}
          >
            New chat
          </button>
        </div>
      </div>

      {error && <div className="alert alert-err" role="alert">{error}</div>}

      <div className="chat-shell">
        <div className="chat-messages" aria-live="polite">
          {messages.map((m, idx) => {
            const isLatest = idx === messages.length - 1;
            const options =
              m.role === "assistant" && isLatest && !m.streaming && !m.preview && !m.placedOrder
                ? parseNumberedOptions(m.content)
                : [];
            return (
              <div
                key={m.id}
                style={{
                  display: "flex",
                  flexDirection: "column",
                  alignItems: m.role === "user" ? "flex-end" : "flex-start",
                  gap: "0.35rem",
                }}
              >
                {m.role === "assistant" && m.timeline && m.timeline.length > 0 && (
                  <TimelinePanel entries={m.timeline} live={Boolean(m.streaming)} />
                )}

                {(m.content || m.streaming) && (
                  <div className={`bubble ${m.role === "user" ? "bubble-user" : "bubble-assistant"}`}>
                    {m.content || (m.streaming ? "Working on your request..." : "")}
                  </div>
                )}

                {options.length > 0 && (
                  <div className="form-stack" style={{ maxWidth: 460, gap: "0.35rem" }}>
                    {options.map((opt) => (
                      <button
                        key={opt.index}
                        type="button"
                        disabled={sending}
                        className="btn btn-secondary btn-sm"
                        style={{ justifyContent: "flex-start", textAlign: "left" }}
                        onClick={() => void sendMessage(`select ${opt.index}`)}
                      >
                        Select {opt.index}: {opt.label}
                      </button>
                    ))}
                  </div>
                )}

                {m.preview && (
                  <div className="card" style={{ maxWidth: 420, padding: "0.9rem" }}>
                    <div className="row-between mb-1">
                      <strong>{m.preview.restaurant_name}</strong>
                      <strong>{formatInr(m.preview.grand_total_inr)}</strong>
                    </div>
                    <p className="text-xs muted mb-1">
                      Cart v{m.preview.cart_version} · ETA {m.preview.eta_minutes} min
                    </p>
                    <div className="row">
                      {m.requiresHv ? (
                        <button
                          type="button"
                          disabled={sending || approving}
                          className="btn btn-primary btn-sm"
                          onClick={() => void handleApproveHighValue(m.preview!)}
                        >
                          {approving
                            ? "Approving..."
                            : `Approve & place (${formatInr(m.preview.grand_total_inr)})`}
                        </button>
                      ) : (
                        <button
                          type="button"
                          disabled={sending || approving}
                          className="btn btn-primary btn-sm"
                          onClick={() => void sendMessage("Yes, place it")}
                        >
                          Confirm & place order
                        </button>
                      )}
                      <button
                        type="button"
                        disabled={sending || approving}
                        className="btn btn-secondary btn-sm"
                        onClick={() => void sendMessage("No")}
                      >
                        Decline
                      </button>
                    </div>
                  </div>
                )}

                {m.placedOrder && (
                  <div className="card" style={{ maxWidth: 420, padding: "0.85rem" }}>
                    <div className="row-between mb-1">
                      <strong>Order Placed</strong>
                      <span className="badge badge-green">{m.placedOrder.status}</span>
                    </div>
                    <p className="text-xs muted mb-1">
                      {m.placedOrder.restaurant_name} · {formatInr(m.placedOrder.grand_total_inr)}
                    </p>
                    <Link href={`/orders/${m.placedOrder.order_id}`} className="btn btn-primary btn-sm">
                      Track order
                    </Link>
                  </div>
                )}

                <span className="text-xs muted">{m.timestamp}</span>
              </div>
            );
          })}
          <div ref={endRef} />
        </div>

        <div className="chat-prompts-bar">
          {prompts.map((p) => (
            <button key={p} type="button" disabled={sending} onClick={() => void sendMessage(p)} className="btn btn-secondary btn-sm">
              {p}
            </button>
          ))}
        </div>

        <div className="chat-input-bar">
          <textarea
            id="genie-message-input"
            name="message"
            aria-label="Message Genie"
            className="textarea"
            rows={2}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Ask Genie for dishes, cart, or orders..."
          />
          {sending ? (
            <button type="button" onClick={handleStopStream} className="btn btn-danger">
              Stop
            </button>
          ) : (
            <button
              type="button"
              disabled={!input.trim()}
              onClick={() => void sendMessage(input)}
              className="btn btn-primary"
            >
              Send
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
