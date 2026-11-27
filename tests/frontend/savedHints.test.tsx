// Saved sessions: the hint conversation and the expected output are saved to
// the student's account as they happen, and come back when the session is
// continued (here: a page refresh, which reloads the session from the account).

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {
  logInAsStudent,
  mockEmptySessionHistory,
  renderStudentApp,
} from "./studentLogin";
import {
  appendChatMessages,
  checkOutput,
  executeCode,
  getFollowUpHint,
  getStage1Hint,
  getStudentSession,
  saveSessionState,
} from "../../src/frontend/src/api";
import { restoreSession } from "../../src/frontend/src/session/savedSession";
import type {
  ExecutionResponse,
  FollowUpHint,
  OutputCheck,
  Stage1Hint,
  StudentSessionDetail,
} from "../../src/frontend/src/types";

vi.mock("../../src/frontend/src/api", () => ({
  executeCode: vi.fn(),
  getStage1Hint: vi.fn(),
  getSocraticAnswer: vi.fn(),
  getFollowUpHint: vi.fn(),
  checkOutput: vi.fn(),
  getCohortAnalytics: vi.fn(),
  deleteStudentData: vi.fn(),
  listStudentSessions: vi.fn(),
  createStudentSession: vi.fn(),
  getStudentSession: vi.fn(),
  appendChatMessages: vi.fn(),
  saveSessionState: vi.fn(),
}));

vi.mock("@monaco-editor/react", () => ({
  default: ({
    value,
    onChange,
  }: {
    value: string;
    onChange: (value: string) => void;
  }) => (
    <textarea
      aria-label="Code editor"
      value={value}
      onChange={(e) => onChange(e.target.value)}
    />
  ),
}));

const CODE = "word = input()\nif word.isvowel():\n    print(1)\n";

const crash: ExecutionResponse = {
  stdout: "",
  stderr: "AttributeError: 'str' object has no attribute 'isvowel'",
  exit_code: 1,
  status: "RE",
  timed_out: false,
  error: {
    error_type: "AttributeError",
    message: "'str' object has no attribute 'isvowel'",
    line_number: 2,
    code_snippet: "if word.isvowel():",
    friendly_title: "This string has nothing called isvowel",
    friendly_message: "On line 2, you use .isvowel on a string.",
  },
  error_id: 41,
  submission_id: 7,
};

const hint: Stage1Hint = {
  question: "On line 2 you call isvowel() on a string. Is that a string method?",
  error_type: "AttributeError",
  error_line: 2,
  cause_line: 2,
  source: "model",
};

const followUp: FollowUpHint = {
  kind: "question",
  text: "Which methods do strings have that start with is?",
  assessment: "unsure",
  cause_line: 2,
  turn: 1,
  final: false,
  source: "model",
};

const SUM = "total = 0\nfor i in range(1, 5):\n    total += i\nprint(total)\n";
const finished: ExecutionResponse = {
  stdout: "10\n",
  stderr: "",
  exit_code: 0,
  status: null,
  timed_out: false,
  error: null,
  error_id: null,
  submission_id: 9,
};
const differs: OutputCheck = {
  matches: false,
  title: "Your output is different from what you expected",
  message: 'Line 1 of the output is "10", but you expected "15".',
  first_diff: 1,
  expected_line: "15",
  actual_line: "10",
  error_id: 55,
};

const session = (
  overrides: Partial<StudentSessionDetail>,
): StudentSessionDetail => ({
  id: "s",
  course: "CSSE1001",
  language: "Python",
  code: CODE,
  last_execution: { ...crash, stdin: "a" },
  messages: [],
  ...overrides,
});

describe("restoreSession", () => {
  it("restores the conversation after the last run", () => {
    const restored = restoreSession(
      session({
        messages: [
          { position: 0, role: "assistant", body: { kind: "hint", text: "old", hint: { ...hint, question: "old" } } },
          { position: 1, role: "event", body: { kind: "run", text: "New run" } },
          { position: 2, role: "assistant", body: { kind: "hint", text: hint.question, hint } },
          { position: 3, role: "student", body: { kind: "reply", text: "idk" } },
          { position: 4, role: "assistant", body: { kind: "followup", text: followUp.text, followup: followUp } },
        ],
      }),
    );
    expect(restored.hint?.question).toBe(hint.question);
    expect(restored.steps).toEqual([{ reply: "idk", response: followUp }]);
    expect(restored.stdin).toBe("a");
    expect(restored.result).not.toHaveProperty("stdin");
  });

  it("restores a Socratic answer, asked for straight away or after the hints", () => {
    const answer = {
      diagnosis: "Strings have no isvowel method.",
      fix: "Check the letter with: word in \"aeiou\"",
      error_type: "AttributeError",
      error_line: 2,
      source: "model" as const,
      explanation: null,
    };
    const straightAway = restoreSession(
      session({
        messages: [
          { position: 0, role: "assistant", body: { kind: "answer", text: "x", answer } },
        ],
      }),
    );
    expect(straightAway.answer).toEqual(answer);
    expect(straightAway.hint).toBeNull();

    const afterHints = restoreSession(
      session({
        messages: [
          { position: 0, role: "assistant", body: { kind: "hint", text: hint.question, hint } },
          { position: 1, role: "student", body: { kind: "reply", text: "idk" } },
          { position: 2, role: "assistant", body: { kind: "followup", text: followUp.text, followup: followUp } },
          { position: 3, role: "assistant", body: { kind: "answer", text: "x", answer } },
        ],
      }),
    );
    expect(afterHints.hint?.question).toBe(hint.question);
    expect(afterHints.steps).toHaveLength(1);
    expect(afterHints.answer).toEqual(answer);
  });

  it("restores nothing after a new run, and ignores the old chat format", () => {
    const restored = restoreSession(
      session({
        messages: [
          { position: 0, role: "assistant", body: { text: "an old chat message", stage: 1 } },
          { position: 1, role: "assistant", body: { kind: "hint", text: hint.question, hint } },
          { position: 2, role: "event", body: { kind: "run", text: "New run" } },
        ],
      }),
    );
    expect(restored.hint).toBeNull();
    expect(restored.steps).toEqual([]);
  });
});

describe("saved hints", () => {
  beforeEach(() => {
    mockEmptySessionHistory();
    localStorage.setItem("debugging-assistant.tour-status", "skipped");
    window.matchMedia = vi.fn().mockReturnValue({ matches: false });
    Element.prototype.scrollTo = vi.fn();
    // jsdom has no scrollIntoView; the follow-up hints scroll to their latest reply.
    Element.prototype.scrollIntoView = vi.fn();
  });
  afterEach(() => {
    cleanup();
    vi.resetAllMocks();
    sessionStorage.clear();
  });

  it("saves the hint and each reply, and tells the backend which error they are for", async () => {
    vi.mocked(executeCode).mockResolvedValue(crash);
    vi.mocked(getStage1Hint).mockResolvedValue(hint);
    vi.mocked(getFollowUpHint).mockResolvedValue(followUp);
    const user = userEvent.setup();
    renderStudentApp();
    await logInAsStudent(user);
    await user.type(screen.getByLabelText("Code editor"), CODE);
    await user.type(screen.getByLabelText("Program input"), "a");
    await user.click(screen.getByRole("button", { name: "Run" }));
    await user.click(await screen.findByRole("button", { name: /Give me a hint/ }));
    await screen.findByText(hint.question);

    const saved = { session_id: expect.any(String), error_id: 41 };
    expect(getStage1Hint).toHaveBeenCalledWith(CODE, "a", crash, undefined, saved);
    expect(saveSessionState).toHaveBeenCalledWith(expect.any(String), CODE, { ...crash, stdin: "a" }, "");
    expect(appendChatMessages).toHaveBeenLastCalledWith(expect.any(String), [
      { position: 0, role: "assistant", body: { kind: "hint", text: hint.question, hint, check: null, expected: null } },
    ]);

    await user.type(screen.getByPlaceholderText(/Answer the question in your own words/), "idk{Enter}");
    await screen.findByText(followUp.text);
    expect(getFollowUpHint).toHaveBeenCalledWith(
      CODE, "a", crash, [{ question: hint.question, reply: "idk" }], undefined, saved,
    );
    expect(appendChatMessages).toHaveBeenLastCalledWith(expect.any(String), [
      { position: 1, role: "student", body: { kind: "reply", text: "idk" } },
      { position: 2, role: "assistant", body: { kind: "followup", text: followUp.text, followup: followUp } },
    ]);

    // A new run marks the start of a new conversation.
    await user.click(screen.getByRole("button", { name: "Run" }));
    await screen.findByRole("button", { name: /Give me a hint/ });
    expect(appendChatMessages).toHaveBeenLastCalledWith(expect.any(String), [
      { position: 3, role: "event", body: { kind: "run", text: "New run" } },
    ]);
  });

  it("brings back the code, input, hint and follow-ups when a session is continued", async () => {
    vi.mocked(getStudentSession).mockResolvedValue(
      session({
        messages: [
          { position: 0, role: "assistant", body: { kind: "hint", text: hint.question, hint } },
          { position: 1, role: "student", body: { kind: "reply", text: "idk" } },
          { position: 2, role: "assistant", body: { kind: "followup", text: followUp.text, followup: followUp } },
        ],
      }),
    );
    vi.mocked(getFollowUpHint).mockResolvedValue({ ...followUp, text: "Next one" });
    const user = userEvent.setup();
    renderStudentApp();
    await logInAsStudent(user);

    expect(await screen.findByText(hint.question)).toBeTruthy();
    expect(screen.getByText("idk")).toBeTruthy();
    expect(screen.getByText(followUp.text)).toBeTruthy();
    expect((screen.getByLabelText("Code editor") as HTMLTextAreaElement).value).toBe(CODE);

    // Carrying on: the new reply goes after the saved ones, with the run's input.
    await user.type(screen.getByPlaceholderText(/Answer the question in your own words/), "isupper?{Enter}");
    await screen.findByText("Next one");
    expect(getFollowUpHint).toHaveBeenCalledWith(
      CODE,
      "a",
      crash,
      [
        { question: hint.question, reply: "idk" },
        { question: followUp.text, reply: "isupper?" },
      ],
      undefined,
      { session_id: expect.any(String), error_id: 41 },
    );
    expect(appendChatMessages).toHaveBeenLastCalledWith(expect.any(String), [
      expect.objectContaining({ position: 3, role: "student" }),
      expect.objectContaining({ position: 4, role: "assistant" }),
    ]);
  });

  it("brings back the expected output and the hint about wrong output", async () => {
    const logicHint: Stage1Hint = {
      ...hint,
      question: "Which values of i go through the loop on line 2?",
      error_type: "LogicError",
      category: "off_by_one",
      category_label: "an off-by-one mistake",
    };
    vi.mocked(getStudentSession).mockResolvedValue(
      session({
        code: SUM,
        last_execution: { ...finished, stdin: "" },
        expected_output: "15",
        messages: [
          {
            position: 0,
            role: "assistant",
            body: { kind: "hint", text: logicHint.question, hint: logicHint, check: differs, expected: "15" },
          },
        ],
      }),
    );
    const user = userEvent.setup();
    renderStudentApp();
    await logInAsStudent(user);

    expect(await screen.findByText(logicHint.question)).toBeTruthy();
    expect(screen.getByText("Looks like an off-by-one mistake")).toBeTruthy();
    expect(screen.getByText(differs.message)).toBeTruthy();
    expect((screen.getByLabelText("Expected output") as HTMLTextAreaElement).value).toBe("15");
    // Restored from the saved check, not checked again.
    expect(checkOutput).not.toHaveBeenCalled();
  });

  it("checks a restored run against the expected output when there was no hint yet", async () => {
    vi.mocked(getStudentSession).mockResolvedValue(
      session({ code: SUM, last_execution: { ...finished, stdin: "" }, expected_output: "15" }),
    );
    vi.mocked(checkOutput).mockResolvedValue(differs);
    const user = userEvent.setup();
    renderStudentApp();
    await logInAsStudent(user);

    expect(await screen.findByText(differs.message)).toBeTruthy();
    expect(checkOutput).toHaveBeenCalledWith(SUM, "10\n", "15", expect.any(String), 9);
    expect(screen.getByRole("button", { name: /Give me a hint/ })).toBeTruthy();
  });
});
