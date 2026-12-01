import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { MessageSquarePlus, Send, ShieldCheck, ThumbsUp } from "lucide-react";
import { useAuth } from "@/contexts/AuthContext";
import { useTranslation } from "@/contexts/LanguageContext";
import {
  getQuestions,
  postAnswer,
  postQuestion,
  upvoteAnswer,
  type QuestionThread,
} from "@/lib/community";
import { ApiError } from "@/lib/api";
import CommunityFlag from "./CommunityFlag";

/** Maps the server's moderation reason to a bilingual explanation. */
function moderationKey(detail: string) {
  const reasons = [
    ["Abusive", "moderationAbuse"],
    ["Threats", "moderationThreat"],
    ["CNIC", "moderationIdentity"],
    ["relief fraud", "moderationFraud"],
    ["Links", "moderationLink"],
    ["content policy", "moderationOffTopic"],
  ] as const;
  return reasons.find(([text]) => detail.includes(text))?.[1] ?? "communityFiltered";
}

export default function CommunityQuestions() {
  const { t, language } = useTranslation();
  const { user, isApproved } = useAuth();
  const client = useQueryClient();
  const questions = useQuery({
    queryKey: ["community-questions"],
    queryFn: ({ signal }) => getQuestions(signal),
    staleTime: 10000,
    refetchInterval: 15000,
    retry: 1,
  });
  const moderator =
    !!user &&
    isApproved &&
    (user.isAdmin || (user.role === "volunteer" && user.verificationStatus === "verified"));
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [official, setOfficial] = useState<Record<string, boolean>>({});
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [success, setSuccess] = useState(false);
  const [voted, setVoted] = useState<Set<string>>(() => new Set());
  const refresh = () => void client.invalidateQueries({ queryKey: ["community-questions"] });
  const actionError = (reason: unknown) =>
    t(
      reason instanceof ApiError && reason.status === 429
        ? "communityRateLimited"
        : reason instanceof ApiError && reason.status === 422
          ? moderationKey(reason.message)
          : "communityActionFailed",
    );
  const roleName = (authority: string) =>
    t(
      authority === "admin"
        ? "communityAdmin"
        : authority === "volunteer"
          ? "communityVolunteer"
          : "communityMember",
    );

  return (
    <div className="community-qa-layout">
      {error && (
        <p className="notice warning community-global-error" role="alert">
          {error}
        </p>
      )}
      <section className="panel community-ask" aria-labelledby="ask-heading">
        <div className="panel-heading">
          <span className="section-icon">
            <MessageSquarePlus size={19} />
          </span>
          <h2 id="ask-heading">{t("askCommunityQuestion")}</h2>
        </div>
        <p className="field-note">{t("qaSafetyNote")}</p>
        {!isApproved ? (
          <p className="notice warning">
            {t("qaApprovalRequired")}{" "}
            <Link className="text-action" to={user ? "/account-approval" : "/signin"}>
              {t(user ? "accountApproval" : "signIn")}
            </Link>
          </p>
        ) : (
          <form
            className="community-question-form"
            onSubmit={async (event) => {
              event.preventDefault();
              setBusy("question");
              setError("");
              setSuccess(false);
              try {
                await postQuestion(title.trim(), body.trim());
                setTitle("");
                setBody("");
                setSuccess(true);
                refresh();
              } catch (reason) {
                setError(actionError(reason));
              } finally {
                setBusy("");
              }
            }}
          >
            <label>
              {t("questionTitle")}
              <input
                required
                minLength={8}
                maxLength={140}
                value={title}
                onChange={(event) => setTitle(event.target.value)}
              />
            </label>
            <label>
              {t("questionDetails")}
              <textarea
                required
                minLength={12}
                maxLength={2000}
                rows={4}
                value={body}
                onChange={(event) => setBody(event.target.value)}
              />
            </label>
            <button className="action primary" type="submit" disabled={busy === "question"}>
              <Send size={16} />
              {t("postQuestion")}
            </button>
            {success && (
              <p className="notice success" role="status">
                {t("questionPosted")}
              </p>
            )}
          </form>
        )}
      </section>
      <section className="community-thread-list" aria-label={t("communityQuestions")}>
        {questions.isPending ? (
          <div className="panel community-skeleton shimmer" role="status">
            {t("loading")}
          </div>
        ) : questions.isError ? (
          <div className="panel empty-state" role="alert">
            <p>{t("communityLoadFailed")}</p>
            <button className="action secondary" onClick={() => void questions.refetch()}>
              {t("retry")}
            </button>
          </div>
        ) : !questions.data?.length ? (
          <div className="panel empty-state">
            <p>{t("noCommunityQuestions")}</p>
          </div>
        ) : (
          questions.data.map((question) => (
            <article className="panel community-thread" key={question.id}>
              <div className="community-entry-meta">
                <span className={`community-author ${question.authority}`}>
                  {roleName(question.authority)}
                </span>
                <time dateTime={question.created_at}>
                  {new Intl.DateTimeFormat(language === "ur" ? "ur-PK" : "en-PK", {
                    dateStyle: "medium",
                  }).format(new Date(question.created_at))}
                </time>
              </div>
              <h2 dir="auto">{question.title}</h2>
              <p dir="auto">{question.body}</p>
              {moderator && <CommunityFlag id={question.id} onHidden={refresh} />}
              <div className="community-answers">
                <h3>
                  {t("communityAnswers")}{" "}
                  <span className="count-badge">{question.answers.length}</span>
                </h3>
                {question.answers.map((answer) => (
                  <div
                    className={`community-answer ${answer.official_verified ? "official" : ""}`}
                    key={answer.id}
                  >
                    <div className="community-entry-meta">
                      <span className={`community-author ${answer.authority}`}>
                        {answer.authority !== "citizen" && <ShieldCheck size={14} />}
                        {roleName(answer.authority)}
                      </span>
                      {answer.official_verified && (
                        <span className="community-official">
                          <ShieldCheck size={14} />
                          {t("officialVerifiedAnswer")}
                        </span>
                      )}
                    </div>
                    <p dir="auto">{answer.body}</p>
                    <div className="community-answer-feedback">
                      {isApproved ? (
                        <button
                          type="button"
                          className="text-action"
                          aria-label={t("markHelpful")}
                          aria-pressed={voted.has(answer.id)}
                          disabled={busy === `vote-${answer.id}` || voted.has(answer.id)}
                          onClick={async () => {
                            setBusy(`vote-${answer.id}`);
                            setError("");
                            try {
                              const result = await upvoteAnswer(answer.id);
                              setVoted((current) => new Set(current).add(answer.id));
                              client.setQueryData<QuestionThread[]>(
                                ["community-questions"],
                                (current) =>
                                  current?.map((thread) => ({
                                    ...thread,
                                    answers: thread.answers.map((entry) =>
                                      entry.id === answer.id
                                        ? { ...entry, upvotes: result.upvotes }
                                        : entry,
                                    ),
                                  })),
                              );
                            } catch (reason) {
                              setError(actionError(reason));
                            } finally {
                              setBusy("");
                            }
                          }}
                        >
                          <ThumbsUp size={15} />
                          {t("helpfulAnswer")} · {answer.upvotes}
                        </button>
                      ) : (
                        <span className="field-note">
                          {t("helpfulAnswer")} · {answer.upvotes}
                        </span>
                      )}
                    </div>
                    {moderator && <CommunityFlag id={answer.id} onHidden={refresh} />}
                  </div>
                ))}
              </div>
              {isApproved && (
                <form
                  className="community-answer-form"
                  onSubmit={async (event) => {
                    event.preventDefault();
                    const draft = answers[question.id]?.trim() || "";
                    if (draft.length < 3) return;
                    setBusy(question.id);
                    setError("");
                    try {
                      await postAnswer(question.id, draft, moderator && !!official[question.id]);
                      setAnswers((current) => ({ ...current, [question.id]: "" }));
                      setOfficial((current) => ({ ...current, [question.id]: false }));
                      refresh();
                    } catch (reason) {
                      setError(actionError(reason));
                    } finally {
                      setBusy("");
                    }
                  }}
                >
                  <label>
                    {t("yourAnswer")}
                    <textarea
                      required
                      minLength={3}
                      maxLength={2000}
                      rows={2}
                      value={answers[question.id] || ""}
                      onChange={(event) =>
                        setAnswers((current) => ({ ...current, [question.id]: event.target.value }))
                      }
                    />
                  </label>
                  {moderator && (
                    <label className="community-verify-check">
                      <input
                        type="checkbox"
                        checked={!!official[question.id]}
                        onChange={(event) =>
                          setOfficial((current) => ({
                            ...current,
                            [question.id]: event.target.checked,
                          }))
                        }
                      />
                      {t("markOfficialAnswer")}
                    </label>
                  )}
                  <button
                    className="action secondary"
                    type="submit"
                    disabled={busy === question.id}
                  >
                    {t("postAnswer")}
                  </button>
                </form>
              )}
            </article>
          ))
        )}
      </section>
    </div>
  );
}
