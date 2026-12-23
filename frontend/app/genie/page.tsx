"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type KeyboardEvent, useCallback, useEffect, useRef, useState } from "react";
import { agentApi, cartApi, getStoredToken, ordersApi } from "@/lib/api";
import { formatInr } from "@/lib/formatters";
import type {
  CartSnapshot,
  ConversationSummary,
  OrderDetail,
  OrderPreviewResponse,
  ToolTraceEntry,
} from "@/lib/types";

interface ChatMsg {
  role: "user" | "assistant";
  content: string;
  toolTrace?: ToolTraceEntry[];
  preview?: OrderPreviewResponse | null;
  requiresHv?: boolean;
  placedOrder?: OrderDetail | null;
  timestamp: string;
}

const SUGGESTED_PROMPTS = [
  "Order biryani from Tiffin Express",
  "Find vegetarian restaurants in Hyderabad",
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

function makeWelcomeMessage(): ChatMsg {
  return {
    role: "assistant",
    content:
      "Hello! What would you like to eat today?\n\nI can help you discover restaurants, compare dishes, manage your cart, and place your order safely.",
    timestamp: new Date().toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" }),
  };
}

export default function GenieChatPage() {
  const router = useRouter();
  const [threadId, setThreadId] = useState<string | null>(null);
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [cart, setCart] = useState<CartSnapshot | null>(null);
  const [messages, setMessages] = useState<ChatMsg[]>([makeWelcomeMessage()]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [approving, setApproving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // High-value approval token kept strictly in React memory (NEVER localStorage/sessionStorage).
  const [hvToken, setHvToken] = useState<string | null>(null);
  const endRef = useRef<HTMLDivElement | null>(null);

  const syncCartAndHistory = useCallback(async () => {
    const [cartRes, convRes] = await Promise.all([cartApi.get(), agentApi.listConversations()]);
    if (cartRes.ok) {
      setCart(cartRes.data);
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
  }, [router, syncCartAndHistory]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, sending]);

  async function restoreConversation(targetThreadId: string) {
    if (!targetThreadId) {
      setThreadId(null);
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
    setThreadId(res.data.thread_id);
    setHvToken(null);
    setMessages(
      res.data.messages.map((m) => ({
        role: m.role === "user" ? "user" : "assistant",
        content: m.content,
        timestamp: new Date(m.created_at).toLocaleTimeString("en-IN", {
          hour: "2-digit",
          minute: "2-digit",
        }),
      })),
    );
  }

  async function sendMessage(text: string, approvalTokenOverride?: string | null) {
    const trimmed = text.trim();
    if (!trimmed || sending) return;
    setError(null);
    setInput("");
    setMessages((prev) => [
      ...prev,
      {
        role: "user",
        content: trimmed,
        timestamp: new Date().toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" }),
      },
    ]);
    setSending(true);
    const res = await agentApi.chat({
      thread_id: threadId,
      message: trimmed,
      high_value_approval_token: approvalTokenOverride ?? hvToken,
    });
    setSending(false);
    if (!res.ok) {
      if (res.statusCode === 401) {
        router.replace("/login");
        return;
      }
      setError(res.message);
      return;
    }
    setThreadId(res.data.thread_id);
    if (res.data.workflow_status === "order_placed" || res.data.workflow_status === "idle") {
      setHvToken(null);
    }
    setMessages((prev) => [
      ...prev,
      {
        role: "assistant",
        content: res.data.assistant_reply,
        toolTrace: res.data.tool_trace,
        preview: res.data.pending_preview,
        requiresHv: res.data.requires_high_value_approval,
        placedOrder:
          res.data.workflow_status === "order_placed" ? res.data.current_order : null,
        timestamp: new Date().toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" }),
      },
    ]);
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

  const cartItemCount = cart ? cart.items.reduce((sum, it) => sum + it.quantity, 0) : 0;

  return (
    <div className="form-stack">
      <div className="row-between">
        <div>
          <h1>Genie Assistant</h1>
          <p className="muted text-sm">Connected to your LangGraph agent and 8-tool MCP server.</p>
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
            Cart{cartItemCount > 0 && cart ? ` (${cartItemCount} · ${formatInr(cart.grand_total_inr)})` : ""}
          </Link>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => {
              setThreadId(null);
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
              m.role === "assistant" && isLatest && !m.preview && !m.placedOrder
                ? parseNumberedOptions(m.content)
                : [];
            return (
              <div
                key={idx}
                style={{
                  display: "flex",
                  flexDirection: "column",
                  alignItems: m.role === "user" ? "flex-end" : "flex-start",
                  gap: "0.35rem",
                }}
              >
                <div className={`bubble ${m.role === "user" ? "bubble-user" : "bubble-assistant"}`}>
                  {m.content}
                </div>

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

                {m.toolTrace && m.toolTrace.length > 0 && (
                  <details className="text-xs muted" style={{ maxWidth: 420 }}>
                    <summary style={{ cursor: "pointer" }}>Activity ({m.toolTrace.length} steps)</summary>
                    <ul style={{ marginLeft: "1rem", marginTop: "0.25rem" }}>
                      {m.toolTrace.map((t, i) => (
                        <li key={i}>
                          {t.node}
                          {t.tool_name ? ` → ${t.tool_name}` : ""} ({t.outcome}
                          {t.latency_ms ? `, ${t.latency_ms}ms` : ""})
                        </li>
                      ))}
                    </ul>
                  </details>
                )}

                <span className="text-xs muted">{m.timestamp}</span>
              </div>
            );
          })}
          {sending && <div className="bubble bubble-assistant muted">Genie is thinking...</div>}
          <div ref={endRef} />
        </div>

        <div className="row" style={{ padding: "0.5rem 0.85rem", borderTop: "1px solid var(--border)" }}>
          {SUGGESTED_PROMPTS.map((p) => (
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
          <button
            type="button"
            disabled={sending || !input.trim()}
            onClick={() => void sendMessage(input)}
            className="btn btn-primary"
          >
            Send
          </button>
        </div>
      </div>
    </div>
  );
}
