// Socratic mode: next to "Give me a hint", "Show me the answer" gives the
// diagnosis and the fix in one go, with how it was worked out.

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axios from "axios";
import {
  logInAsStudent,
  mockEmptySessionHistory,
  renderStudentApp,
} from "./studentLogin";
import {
  executeCode,
  getFollowUpHint,
  getSocraticAnswer,
  getStage1Hint,
} from "../../src/frontend/src/api";
import type {
  ExecutionResponse,
  SocraticAnswer,
  Stage1Hint,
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

// Monaco does not run in jsdom; a textarea is enough to drive onChange.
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

const mockExecuteCode = vi.mocked(executeCode);
const mockGetStage1Hint = vi.mocked(getStage1Hint);
const mockGetFollowUpHint = vi.mocked(getFollowUpHint);
const mockGetSocraticAnswer = vi.mocked(getSocraticAnswer);

const CODE = "word = input()\nif word.isvowel():\n    print(1)\n";

const crash: ExecutionResponse = {
  stdout: "",
  stderr:
    "Traceback (most recent call last):\n  File \"main.py\", line 2, in <module>\nAttributeError: 'str' object has no attribute 'isvowel'. Did you mean: 'islower'?",
  exit_code: 1,
  status: "RE",
  timed_out: false,
  error: {
    error_type: "AttributeError",
    message: "'str' object has no attribute 'isvowel'",
    line_number: 2,
    code_snippet: "if word.isvowel():",
    friendly_title: "This string has nothing called isvowel",
    friendly_message:
      "On line 2, you use .isvowel on a string (text). Python looked for something called isvowel on it and couldn't find one.",
  },
  error_id: null,
};

const hint: Stage1Hint = {
  question:
    "On line 2 you call isvowel() on a string. Is isvowel actually one of the methods Python strings have?",
  error_type: "AttributeError",
  error_line: 2,
  cause_line: 2,
  source: "model",
};

// The session and saved error each hint is recorded under (no database here).
const SAVED = { session_id: expect.any(String), error_id: null };

const runCode = async (user: ReturnType<typeof userEvent.setup>) => {
  await user.type(screen.getByLabelText("Code editor"), CODE.replaceAll("[", "[["));
  await user.type(screen.getByLabelText("Program input"), "a");
  await user.click(screen.getByRole("button", { name: "Run" }));
};

const answer: SocraticAnswer = {
  diagnosis:
    "Your program calls isvowel() on the text in word, but strings have no method with that name, so Python stops on line 2.",
  fix: 'Check whether the letter is a vowel yourself, for example: if word in "aeiou":',
  error_type: "AttributeError",
  error_line: 2,
  source: "model",
  explanation: {
    reasoning: "isvowel is not one of the str methods.",
    misconception: "missing-member",
    confidence: 0.7,
    attributions: [
      { feature: "num_conditionals", label: "how many if statements your program has", weight: 0.4 },
    ],
    counterfactual_question: null,
  },
};

describe("Socratic answer", () => {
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
    vi.clearAllMocks();
    sessionStorage.clear();
  });

  it("sits next to the hint button and shows the diagnosis and the fix", async () => {
    mockExecuteCode.mockResolvedValue(crash);
    mockGetSocraticAnswer.mockResolvedValue(answer);
    const user = userEvent.setup();
    renderStudentApp();
    await logInAsStudent(user);
    await runCode(user);

    expect(await screen.findByRole("button", { name: /Give me a hint/ })).toBeTruthy();
    await user.click(screen.getByRole("button", { name: /Show me the answer/ }));

    expect(await screen.findByText(answer.diagnosis!)).toBeTruthy();
    expect(screen.getByText(answer.fix!)).toBeTruthy();
    expect(mockGetSocraticAnswer).toHaveBeenCalledWith(CODE, "a", crash, undefined, SAVED);
    expect(mockGetStage1Hint).not.toHaveBeenCalled();
    expect(screen.queryByRole("button", { name: /Give me a hint/ })).toBeNull();
    expect(screen.getByRole("button", { name: "Look at line 2" })).toBeTruthy();

    // How it was worked out stays folded away until asked for.
    expect(screen.queryByText("missing member")).toBeNull();
    await user.click(screen.getByRole("button", { name: /How did it work this out/ }));
    expect(screen.getByText("missing member")).toBeTruthy();
    expect(screen.getByText("how many if statements your program has")).toBeTruthy();
    expect(screen.getByText(answer.explanation!.reasoning!)).toBeTruthy();
  });

  it("is still available after a hint", async () => {
    mockExecuteCode.mockResolvedValue(crash);
    mockGetStage1Hint.mockResolvedValue(hint);
    mockGetSocraticAnswer.mockResolvedValue(answer);
    const user = userEvent.setup();
    renderStudentApp();
    await logInAsStudent(user);
    await runCode(user);
    await user.click(await screen.findByRole("button", { name: /Give me a hint/ }));
    await screen.findByText(hint.question);

    await user.click(screen.getByRole("button", { name: /Still stuck\? Show me the answer/ }));
    expect(await screen.findByText(answer.diagnosis!)).toBeTruthy();
    // The hint stays on screen above it.
    expect(screen.getByText(hint.question)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Show me the answer/ })).toBeNull();
    expect(mockGetFollowUpHint).not.toHaveBeenCalled();
  });

  it("says so when the answer can't be fetched", async () => {
    mockExecuteCode.mockResolvedValue(crash);
    mockGetSocraticAnswer.mockRejectedValue(new Error("Network Error"));
    const user = userEvent.setup();
    renderStudentApp();
    await logInAsStudent(user);
    await runCode(user);
    await user.click(await screen.findByRole("button", { name: /Show me the answer/ }));
    expect(await screen.findByText("Network Error")).toBeTruthy();
    // The student can still ask for a hint instead.
    expect(screen.getByRole("button", { name: /Give me a hint/ })).toBeTruthy();
  });
});
