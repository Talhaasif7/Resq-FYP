import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { LanguageProvider } from "@/contexts/LanguageContext";
import { useAuth } from "@/contexts/AuthContext";
import { readSession } from "@/lib/api";
import {
  getQuestions,
  postAnswer,
  upvoteAnswer,
  type CommunityEntry,
  type QuestionThread,
} from "@/lib/community";
import type { Crisis } from "@/lib/contracts";
import CommunityQuestions from "@/components/community/CommunityQuestions";
import CommunityChat from "@/components/community/CommunityChat";

vi.mock("@/contexts/AuthContext", () => ({ useAuth: vi.fn() }));
vi.mock("@/lib/api", async () => ({
  ...(await vi.importActual<typeof import("@/lib/api")>("@/lib/api")),
  readSession: vi.fn(),
}));
vi.mock("@/lib/community", async () => ({
  ...(await vi.importActual<typeof import("@/lib/community")>("@/lib/community")),
  getQuestions: vi.fn(),
  postAnswer: vi.fn(),
  upvoteAnswer: vi.fn(),
  postQuestion: vi.fn(),
  flagEntry: vi.fn(),
}));

const questionId = "40b6cf9a-3264-4eac-8f1f-5ddcf9588df4";
const incidentId = "db5346b5-c488-454b-a98d-6ba5f87bc614";
const answerId = "82d0f83f-c539-4478-afcf-f7a3c9435c55";
const created = "2026-11-22T08:00:00+00:00";
const question: QuestionThread = {
  id: questionId,
  kind: "question",
  crisis_id: null,
  parent_id: null,
  title: "Where is safe water?",
  body: "Please share verified drinking water points.",
  authority: "citizen",
  official_verified: false,
  upvotes: 0,
  created_at: created,
  answers: [
    {
      id: answerId,
      kind: "answer",
      crisis_id: null,
      parent_id: questionId,
      title: null,
      body: "Use the station water point.",
      authority: "volunteer",
      official_verified: true,
      upvotes: 0,
      created_at: created,
    },
  ],
};
const crisis: Crisis = {
  id: incidentId,
  title: "Bridge closed",
  titleUr: "پل بند ہے",
  description: "Bridge is blocked",
  descriptionUr: "",
  location: "Lahore",
  locationUr: "لاہور",
  category: "floods",
  severity: "high",
  trustScore: 80,
  verified: true,
  status: "verified",
  source: "community",
  createdAt: created,
  latitude: 31.55,
  longitude: 74.34,
};

function auth(role: "citizen" | "volunteer", approved = true) {
  vi.mocked(useAuth).mockReturnValue({
    user: {
      id: "member-1",
      role,
      verificationStatus: role === "volunteer" ? "verified" : "unsubmitted",
      isAdmin: false,
    },
    isApproved: approved,
  } as unknown as ReturnType<typeof useAuth>);
}

function mount(element: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <MemoryRouter>
      <QueryClientProvider client={client}>
        <LanguageProvider>{element}</LanguageProvider>
      </QueryClientProvider>
    </MemoryRouter>,
  );
}

class FakeSocket {
  static OPEN = 1;
  static instances: FakeSocket[] = [];
  readyState = 1;
  onopen: (() => void) | null = null;
  onmessage: ((event: MessageEvent<string>) => void) | null = null;
  onerror: (() => void) | null = null;
  onclose: ((event: CloseEvent) => void) | null = null;
  send = vi.fn();
  constructor(public url: string) {
    FakeSocket.instances.push(this);
  }
  close() {
    this.readyState = 3;
    this.onclose?.({ code: 1000 } as CloseEvent);
  }
  receive(value: unknown) {
    this.onmessage?.({ data: JSON.stringify(value) } as MessageEvent<string>);
  }
}

beforeEach(() => {
  FakeSocket.instances = [];
  vi.mocked(getQuestions).mockResolvedValue([question]);
  vi.mocked(postAnswer).mockResolvedValue(question.answers[0]!);
  vi.mocked(upvoteAnswer).mockResolvedValue({ upvotes: 1 });
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  localStorage.clear();
});

describe("community Q&A", () => {
  it("shows verified answer authority without granting citizens the official control", async () => {
    auth("citizen");
    mount(<CommunityQuestions />);
    expect(await screen.findByText("Use the station water point.")).toBeInTheDocument();
    expect(screen.getByText("Official Verified Answer")).toBeInTheDocument();
    expect(screen.queryByLabelText("Mark as Official Verified Answer")).not.toBeInTheDocument();
  });

  it("allows a verified volunteer to explicitly mark a new answer official", async () => {
    auth("volunteer");
    mount(<CommunityQuestions />);
    await screen.findByText("Where is safe water?");
    fireEvent.change(screen.getByLabelText("Your answer"), {
      target: { value: "City station is confirmed open." },
    });
    fireEvent.click(screen.getByLabelText("Mark as Official Verified Answer"));
    fireEvent.click(screen.getByRole("button", { name: "Post answer" }));
    await waitFor(() =>
      expect(postAnswer).toHaveBeenCalledWith(questionId, "City station is confirmed open.", true),
    );
  });

  it("marks a helpful answer once and updates the visible count", async () => {
    auth("citizen");
    mount(<CommunityQuestions />);
    await screen.findByText("Use the station water point.");
    fireEvent.click(screen.getByRole("button", { name: "Mark answer helpful" }));
    await waitFor(() => expect(upvoteAnswer).toHaveBeenCalledWith(answerId));
    expect(await screen.findByText("Helpful answer · 1")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Mark answer helpful" })).toBeDisabled();
  });
});

describe("incident chat", () => {
  it("authenticates in the first frame, receives messages, and removes flagged content", async () => {
    auth("citizen");
    const original = globalThis.WebSocket;
    globalThis.WebSocket = FakeSocket as unknown as typeof WebSocket;
    vi.mocked(readSession).mockReturnValue({ access_token: "test-access-token" } as ReturnType<
      typeof readSession
    >);
    try {
      mount(<CommunityChat crises={[crisis]} readOnly={false} />);
      await waitFor(() => expect(FakeSocket.instances).toHaveLength(1));
      const socket = FakeSocket.instances[0]!;
      socket.onopen?.();
      expect(socket.send).toHaveBeenCalledWith(
        JSON.stringify({ type: "auth", token: "test-access-token" }),
      );
      socket.receive({ type: "history", messages: [] });
      const message: CommunityEntry = {
        id: answerId,
        kind: "chat",
        crisis_id: incidentId,
        parent_id: null,
        title: null,
        body: "Is the bridge passable?",
        authority: "citizen",
        official_verified: false,
        upvotes: 0,
        created_at: created,
      };
      socket.receive({ type: "message", message });
      expect(await screen.findByText("Is the bridge passable?")).toBeInTheDocument();
      fireEvent.change(screen.getByLabelText("Write a message"), {
        target: { value: "Please share a road update" },
      });
      fireEvent.click(screen.getByRole("button", { name: "Send" }));
      expect(socket.send).toHaveBeenCalledWith(
        JSON.stringify({ type: "send", body: "Please share a road update" }),
      );
      socket.receive({ type: "hidden", id: answerId });
      await waitFor(() =>
        expect(screen.queryByText("Is the bridge passable?")).not.toBeInTheDocument(),
      );
    } finally {
      globalThis.WebSocket = original;
    }
  });
});
