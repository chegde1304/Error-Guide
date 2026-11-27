// Logic errors in the Student View: after a run that finishes without an
// error, the Expected behaviour tab lets the student type the output they
// expected, check it, and get hints about where the output goes wrong.

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {
  logInAsStudent,
  mockEmptySessionHistory,
  renderStudentApp,
} from "./studentLogin";
import {
  checkOutput,
  executeCode,
  getFollowUpHint,
  getStage1Hint,
} from "../../src/frontend/src/api";
import type {
  ExecutionResponse,
  FollowUpHint,
  OutputCheck,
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
const mockCheckOutput = vi.mocked(checkOutput);
const mockGetStage1Hint = vi.mocked(getStage1Hint);
const mockGetFollowUpHint = vi.mocked(getFollowUpHint);

const CODE = "total = 0\nfor i in range(1, 5):\n    total = total + i\nprint(total)\n";

const finished: ExecutionResponse = {
  stdout: "10\n",
  stderr: "",
  exit_code: 0,
  status: null,
  timed_out: false,
  error: null,
  error_id: null,
};

const crash: ExecutionResponse = {
  stdout: "",
  stderr: "Traceback...\nNameError: name 'totl' is not defined",
  exit_code: 1,
  status: "RE",
  timed_out: false,
  error: {
    error_type: "NameError",
    message: "name 'totl' is not defined",
    line_number: 4,
    code_snippet: "print(totl)",
    friendly_title: "Python doesn't know the name totl",
    friendly_message: "On line 4, you use totl, but nothing called totl exists yet.",
  },
  error_id: null,
};

const differs: OutputCheck = {
  matches: false,
  title: "Your output is different from what you expected",
  message: 'Line 1 of the output is "10", but you expected "15".',
  first_diff: 1,
  expected_line: "15",
  actual_line: "10",
};

const same: OutputCheck = {
  matches: true,
  title: "Your output matches what you expected",
  message: "Every line your program printed is the same as the output you expected.",
  first_diff: null,
  expected_line: null,
  actual_line: null,
};

const hint: Stage1Hint = {
  question:
    'Your output shows 10 where you expected 15. On line 2 you wrote "for i in range(1, 5)". What are the first and last values that actually go through it?',
  error_type: "LogicError",
  error_line: null,
  cause_line: 2,
  source: "fallback",
  category: "off_by_one",
  category_label: "an off-by-one mistake",
};

const runCode = async (user: ReturnType<typeof userEvent.setup>) => {
  await user.type(screen.getByLabelText("Code editor"), CODE.replaceAll("[", "[["));
  await user.click(screen.getByRole("button", { name: "Run" }));
};

const expectedTab = () => screen.queryByRole("tab", { name: /Expected behaviour/ });

// The session and saved error a logic hint is recorded under (no database here).
const SAVED = { session_id: expect.any(String), error_id: undefined };

describe("expected behaviour", () => {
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

  it("shows the tab only after a run that finished without an error", async () => {
    mockExecuteCode.mockResolvedValue(crash);
    const user = userEvent.setup();
    renderStudentApp();
    await logInAsStudent(user);
    expect(expectedTab()).toBeNull();
    await runCode(user);
    await screen.findByRole("button", { name: /Give me a hint/ });
    expect(expectedTab()).toBeNull();

    mockExecuteCode.mockResolvedValue(finished);
    await user.click(screen.getByRole("button", { name: "Run" }));
    expect(await screen.findByRole("tab", { name: /Expected behaviour/ })).toBeTruthy();
    // The Hints panel asks whether the output is right, and the button opens the tab.
    await user.click(screen.getByRole("button", { name: /Check against what I expected/ }));
    expect(screen.getByLabelText("Expected output")).toBeTruthy();
    expect(screen.getByRole("tab", { name: /Expected behaviour/ }).getAttribute("aria-selected")).toBe("true");
  });

  it("finds a difference, then gives a hint and follow-ups about it", async () => {
    const followUp: FollowUpHint = {
      kind: "question",
      text: "That's okay. Put a print of i inside the loop on line 2. Which values get printed?",
      assessment: "unknown",
      cause_line: 2,
      turn: 1,
      final: false,
      source: "fallback",
    };
    mockExecuteCode.mockResolvedValue(finished);
    mockCheckOutput.mockResolvedValue(differs);
    mockGetStage1Hint.mockResolvedValue(hint);
    mockGetFollowUpHint.mockResolvedValue(followUp);
    const user = userEvent.setup();
    renderStudentApp();
    await logInAsStudent(user);
    await runCode(user);
    await user.click(await screen.findByRole("tab", { name: /Expected behaviour/ }));

    const check = screen.getByRole("button", { name: /Check my output/ });
    expect((check as HTMLButtonElement).disabled).toBe(true);
    await user.type(screen.getByLabelText("Expected output"), "15");
    await user.click(check);
    expect(mockCheckOutput).toHaveBeenCalledWith(CODE, "10\n", "15", expect.any(String), undefined);

    const box = await screen.findByRole("alert");
    expect(within(box).getByText(differs.title)).toBeTruthy();
    expect(within(box).getByText(differs.message)).toBeTruthy();

    await user.click(screen.getByRole("button", { name: /Give me a hint/ }));
    expect(await screen.findByText(hint.question)).toBeTruthy();
    expect(mockGetStage1Hint).toHaveBeenCalledWith(CODE, "", finished, "15", SAVED);
    expect(screen.getByText("Looks like an off-by-one mistake")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Look at line 2" })).toBeTruthy();

    await user.type(screen.getByPlaceholderText(/Answer the question in your own words/), "idk{Enter}");
    expect(await screen.findByText(followUp.text)).toBeTruthy();
    expect(mockGetFollowUpHint).toHaveBeenCalledWith(
      CODE,
      "",
      finished,
      [{ question: hint.question, reply: "idk" }],
      "15",
      SAVED,
    );
  });

  it("says so when the output matches", async () => {
    mockExecuteCode.mockResolvedValue(finished);
    mockCheckOutput.mockResolvedValue(same);
    const user = userEvent.setup();
    renderStudentApp();
    await logInAsStudent(user);
    await runCode(user);
    await user.click(await screen.findByRole("tab", { name: /Expected behaviour/ }));
    await user.type(screen.getByLabelText("Expected output"), "10");
    await user.click(screen.getByRole("button", { name: /Check my output/ }));
    expect(await screen.findByText("Your output matches what you expected")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Give me a hint/ })).toBeNull();
  });

  it("checks every new run against the expected output, and keeps it", async () => {
    mockExecuteCode.mockResolvedValue(finished);
    mockCheckOutput.mockResolvedValueOnce(differs).mockResolvedValueOnce(same);
    mockGetStage1Hint.mockResolvedValue(hint);
    const user = userEvent.setup();
    renderStudentApp();
    await logInAsStudent(user);
    await runCode(user);
    await user.click(await screen.findByRole("tab", { name: /Expected behaviour/ }));
    await user.type(screen.getByLabelText("Expected output"), "15");
    await user.click(screen.getByRole("button", { name: /Check my output/ }));
    await user.click(await screen.findByRole("button", { name: /Give me a hint/ }));
    await screen.findByText(hint.question);

    // The student changes the code and runs it again: it is checked straight
    // away, and the old hint is gone.
    mockExecuteCode.mockResolvedValue({ ...finished, stdout: "15\n" });
    await user.click(screen.getByRole("button", { name: "Run" }));
    expect(await screen.findByText("Your output matches what you expected")).toBeTruthy();
    expect(mockCheckOutput).toHaveBeenLastCalledWith(expect.any(String), "15\n", "15", expect.any(String), undefined);
    expect(screen.queryByText(hint.question)).toBeNull();
    await user.click(screen.getByRole("tab", { name: /Expected behaviour/ }));
    expect((screen.getByLabelText("Expected output") as HTMLTextAreaElement).value).toBe("15");
  });

  it("goes back to the crash hints when a later run crashes", async () => {
    mockExecuteCode.mockResolvedValue(finished);
    mockCheckOutput.mockResolvedValue(differs);
    mockGetStage1Hint.mockResolvedValue(hint);
    const user = userEvent.setup();
    renderStudentApp();
    await logInAsStudent(user);
    await runCode(user);
    await user.click(await screen.findByRole("tab", { name: /Expected behaviour/ }));
    await user.type(screen.getByLabelText("Expected output"), "15");
    await user.click(screen.getByRole("button", { name: /Check my output/ }));
    await screen.findByText(differs.message);

    mockExecuteCode.mockResolvedValue(crash);
    await user.click(screen.getByRole("button", { name: "Run" }));
    expect(await screen.findByText("Python doesn't know the name totl")).toBeTruthy();
    expect(screen.queryByText(differs.message)).toBeNull();
    expect(expectedTab()).toBeNull();
    expect(mockCheckOutput).toHaveBeenCalledTimes(1);
    await user.click(screen.getByRole("button", { name: /Give me a hint/ }));
    expect(mockGetStage1Hint).toHaveBeenLastCalledWith(expect.any(String), "", crash, undefined, {
      session_id: expect.any(String),
      error_id: null,
    });
  });
});
