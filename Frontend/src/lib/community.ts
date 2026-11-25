import { z } from "zod";
import { api, API_URL } from "./api";

export const communityEntrySchema = z.object({
  id: z.string().uuid(),
  kind: z.enum(["chat", "question", "answer"]),
  crisis_id: z.string().uuid().nullable(),
  parent_id: z.string().uuid().nullable(),
  title: z.string().nullable(),
  body: z.string(),
  authority: z.enum(["citizen", "volunteer", "admin"]),
  official_verified: z.boolean(),
  upvotes: z.number().int().nonnegative().default(0),
  created_at: z.iso.datetime({ offset: true }),
});
export const questionThreadSchema = communityEntrySchema.extend({
  answers: z.array(communityEntrySchema),
});
export type CommunityEntry = z.infer<typeof communityEntrySchema>;
export type QuestionThread = z.infer<typeof questionThreadSchema>;

export const chatEventSchema = z.discriminatedUnion("type", [
  z.object({ type: z.literal("history"), messages: z.array(communityEntrySchema) }),
  z.object({ type: z.literal("message"), message: communityEntrySchema }),
  z.object({ type: z.literal("hidden"), id: z.string().uuid() }),
  z.object({ type: z.literal("ping") }),
  z.object({ type: z.literal("presence"), count: z.number().int().nonnegative() }),
  z.object({ type: z.literal("resync_required") }),
  z.object({ type: z.literal("error"), code: z.string() }),
]);

export function chatUrl(crisisId: string) {
  const url = new URL(`${API_URL}/ws/chat/${encodeURIComponent(crisisId)}`, location.href);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  return url.href;
}

export const getQuestions = (signal?: AbortSignal) =>
  api("/api/v1/qa/questions", z.array(questionThreadSchema), {
    signal,
    authenticate: false,
  });

export const postQuestion = (title: string, body: string) =>
  api("/api/v1/qa/questions", communityEntrySchema, {
    method: "POST",
    body: JSON.stringify({ title, body }),
  });

export const postAnswer = (id: string, body: string, official_verified: boolean) =>
  api(`/api/v1/qa/questions/${encodeURIComponent(id)}/answers`, communityEntrySchema, {
    method: "POST",
    body: JSON.stringify({ body, official_verified }),
  });

export const upvoteAnswer = (id: string) =>
  api(
    `/api/v1/qa/answers/${encodeURIComponent(id)}/upvote`,
    z.object({ upvotes: z.number().int().nonnegative() }),
    { method: "POST" },
  );

export const flagEntry = (id: string, reason: string) =>
  api(
    `/api/v1/community/entries/${encodeURIComponent(id)}/flag`,
    z.object({ status: z.literal("hidden") }),
    {
      method: "POST",
      body: JSON.stringify({ reason }),
    },
  );
