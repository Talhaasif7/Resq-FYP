import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { MessageCircle, Send, ShieldCheck } from "lucide-react";
import { useAuth } from "@/contexts/AuthContext";
import { useTranslation } from "@/contexts/LanguageContext";
import { readSession } from "@/lib/api";
import { chatEventSchema, chatUrl, type CommunityEntry } from "@/lib/community";
import type { Crisis } from "@/lib/contracts";
import CommunityFlag from "./CommunityFlag";

export default function CommunityChat({
  crises,
  selected,
  readOnly,
}: {
  crises: Crisis[];
  selected?: Crisis;
  readOnly: boolean;
}) {
  const { t, isUrdu, language } = useTranslation();
  const { user, isApproved } = useAuth();
  const available = useMemo(
    () =>
      crises.filter(
        (crisis) => crisis.verified && crisis.status === "verified" && crisis.source !== "demo",
      ),
    [crises],
  );
  const [crisisId, setCrisisId] = useState("");
  const [messages, setMessages] = useState<CommunityEntry[]>([]);
  const [draft, setDraft] = useState("");
  const [state, setState] = useState<"connecting" | "live" | "offline" | "restricted">("offline");
  const [error, setError] = useState("");
  const [present, setPresent] = useState<number>();
  // Messages typed while reconnecting; sent once the room is live again (FR-17).
  const [outbox, setOutbox] = useState<string[]>([]);
  const pendingOut = useRef<string[]>([]);
  const socket = useRef<WebSocket>();
  const moderator =
    !!user &&
    isApproved &&
    (user.isAdmin || (user.role === "volunteer" && user.verificationStatus === "verified"));
  const activeId = available.some((crisis) => crisis.id === crisisId) ? crisisId : available[0]?.id;
  const selectedId = selected?.id;

  useEffect(() => {
    if (selectedId && available.some((crisis) => crisis.id === selectedId)) setCrisisId(selectedId);
  }, [selectedId, available]);

  useEffect(() => {
    setMessages([]);
    setError("");
    setPresent(undefined);
    pendingOut.current = [];
    setOutbox([]);
    if (!activeId || !isApproved || readOnly) {
      setState("restricted");
      return;
    }
    let disposed = false;
    let attempts = 0;
    let retry: ReturnType<typeof setTimeout> | undefined;
    let current: WebSocket | undefined;
    const connect = () => {
      const token = readSession()?.access_token;
      if (disposed || !token || !navigator.onLine) {
        setState("offline");
        return;
      }
      setState("connecting");
      current = new WebSocket(chatUrl(activeId));
      socket.current = current;
      const connection = current;
      connection.onopen = () => {
        if (disposed || current !== connection) return;
        connection.send(JSON.stringify({ type: "auth", token }));
      };
      connection.onmessage = (event: MessageEvent<string>) => {
        if (disposed || current !== connection) return;
        let raw: unknown;
        try {
          raw = JSON.parse(event.data);
        } catch {
          return;
        }
        const result = chatEventSchema.safeParse(raw);
        if (!result.success) return;
        const frame = result.data;
        if (frame.type === "history") {
          setMessages(frame.messages);
          attempts = 0;
          setState("live");
          for (const body of pendingOut.current.splice(0))
            connection.send(JSON.stringify({ type: "send", body }));
          setOutbox([]);
        } else if (frame.type === "presence") {
          setPresent(frame.count);
        } else if (frame.type === "message") {
          setMessages((list) =>
            [...list.filter((item) => item.id !== frame.message.id), frame.message].slice(-100),
          );
        } else if (frame.type === "hidden") {
          setMessages((list) => list.filter((item) => item.id !== frame.id));
        } else if (frame.type === "ping") {
          connection.send("pong");
        } else if (frame.type === "resync_required") {
          connection.close();
        } else if (frame.type === "error") {
          setError(
            t(
              frame.code === "RATE_LIMITED"
                ? "communityRateLimited"
                : frame.code === "FILTERED"
                  ? "communityFiltered"
                  : "communityActionFailed",
            ),
          );
        }
      };
      connection.onerror = () => connection.close();
      connection.onclose = (event) => {
        if (disposed || current !== connection) return;
        socket.current = undefined;
        setState(event.code === 1008 ? "restricted" : "offline");
        if (event.code !== 1008)
          retry = setTimeout(connect, Math.min(15000, 1000 * 2 ** attempts++));
      };
    };
    connect();
    const online = () => {
      clearTimeout(retry);
      current?.close();
      connect();
    };
    const offline = () => {
      clearTimeout(retry);
      current?.close();
      setState("offline");
    };
    window.addEventListener("online", online);
    window.addEventListener("offline", offline);
    return () => {
      disposed = true;
      clearTimeout(retry);
      if (current) {
        current.onclose = null;
        current.close();
      }
      socket.current = undefined;
      window.removeEventListener("online", online);
      window.removeEventListener("offline", offline);
    };
  }, [activeId, isApproved, readOnly, user?.id, language, t]);

  return (
    <section className="panel community-chat" aria-labelledby="chat-heading">
      <div className="panel-heading">
        <span className="section-icon">
          <MessageCircle size={19} />
        </span>
        <h2 id="chat-heading">{t("liveCommunityChat")}</h2>
        <span className="subtle-badge">
          {t(state === "live" ? "live" : state === "connecting" ? "connecting" : "offline")}
        </span>
      </div>
      <p className="field-note">{t("chatSafetyNote")}</p>
      {readOnly || !available.length ? (
        <div className="empty-state">
          <p>{t("chatNoIncident")}</p>
          <Link className="text-action" to="/qa">
            {t("communityQuestions")}
          </Link>
        </div>
      ) : (
        <>
          <label className="community-room-picker">
            {t("chatChooseIncident")}
            <select value={activeId} onChange={(event) => setCrisisId(event.target.value)}>
              {available.map((crisis) => (
                <option key={crisis.id} value={crisis.id}>
                  {isUrdu ? crisis.titleUr : crisis.title}
                </option>
              ))}
            </select>
          </label>
          {!isApproved ? (
            <p className="notice warning">{t("chatApprovalRequired")}</p>
          ) : (
            <>
              <div
                className="community-message-list"
                role="log"
                aria-live="polite"
                aria-relevant="additions text"
              >
                {messages.length ? (
                  messages.map((message) => (
                    <article className="community-message" key={message.id}>
                      <div className="community-entry-meta">
                        <span className={`community-author ${message.authority}`}>
                          {message.authority !== "citizen" && <ShieldCheck size={14} />}
                          {t(
                            message.authority === "admin"
                              ? "communityAdmin"
                              : message.authority === "volunteer"
                                ? "communityVolunteer"
                                : "communityMember",
                          )}
                        </span>
                        <time dateTime={message.created_at}>
                          {new Intl.DateTimeFormat(language === "ur" ? "ur-PK" : "en-PK", {
                            timeStyle: "short",
                          }).format(new Date(message.created_at))}
                        </time>
                      </div>
                      <p dir="auto">{message.body}</p>
                      {moderator && (
                        <CommunityFlag
                          id={message.id}
                          onHidden={() =>
                            setMessages((list) => list.filter((item) => item.id !== message.id))
                          }
                        />
                      )}
                    </article>
                  ))
                ) : (
                  <p className="field-note">
                    {state === "connecting" ? t("connecting") : t("chatNoMessages")}
                  </p>
                )}
              </div>
              <form
                className="community-compose"
                onSubmit={(event) => {
                  event.preventDefault();
                  const body = draft.trim();
                  if (!body || state === "restricted") return;
                  if (state === "live" && socket.current?.readyState === WebSocket.OPEN) {
                    socket.current.send(JSON.stringify({ type: "send", body }));
                  } else {
                    if (pendingOut.current.length >= 5) return;
                    pendingOut.current.push(body);
                    setOutbox([...pendingOut.current]);
                  }
                  setDraft("");
                }}
              >
                <label className="sr-only" htmlFor="community-chat-message">
                  {t("chatMessage")}
                </label>
                <input
                  id="community-chat-message"
                  maxLength={500}
                  minLength={2}
                  required
                  value={draft}
                  onChange={(event) => setDraft(event.target.value)}
                  placeholder={t("chatMessage")}
                />
                <button className="action primary" type="submit" disabled={state === "restricted"}>
                  <Send size={17} />
                  {t("sendMessage")}
                </button>
              </form>
              {outbox.length > 0 && (
                <p className="notice warning" role="status">
                  {t("chatQueued").replace("{n}", String(outbox.length))}
                </p>
              )}
              {state === "live" && present === 1 && (
                <p className="field-note" role="status">
                  {t("chatAlone")}
                </p>
              )}
              {state === "live" && present !== undefined && present > 1 && (
                <p className="field-note">{t("chatPresent").replace("{n}", String(present))}</p>
              )}
              {error && (
                <p className="notice warning" role="alert">
                  {error}
                </p>
              )}
            </>
          )}
        </>
      )}
    </section>
  );
}
