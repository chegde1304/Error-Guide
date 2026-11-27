// Student View with progressive hints: run the code, ask for a hint, get one
// leading question about the error (stage 1), then answer it to get a
// follow-up question or a short answer (stage 2).

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, within } from "@testing-library/react";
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
  getStage1Hint,
} from "../../src/frontend/src/api";
import type {
  ExecutionResponse,
  FollowUpHint,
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

describe("stage 1 hint", () => {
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

  it("shows one leading question for the run's error", async () => {
    mockExecuteCode.mockResolvedValue(crash);
    mockGetStage1Hint.mockResolvedValue(hint);
    const user = userEvent.setup();
    renderStudentApp();
    await logInAsStudent(user);
    await runCode(user);

    expect(mockExecuteCode).toHaveBeenCalledWith(
      CODE,
      "CSSE1001",
      "Python",
      expect.any(String),
      "a",
      "",
    );
    await user.click(await screen.findByRole("button", { name: /Give me a hint/ }));

    expect(await screen.findByText(hint.question)).toBeTruthy();
    expect(mockGetStage1Hint).toHaveBeenCalledWith(CODE, "a", crash, undefined, SAVED);
    expect(screen.getByRole("button", { name: "Look at line 2" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Give me a hint/ })).toBeNull();
    // The student can answer it for a follow-up, but nothing is sent until they do.
    expect(screen.getByPlaceholderText(/Answer the question in your own words/)).toBeTruthy();
    expect(mockGetFollowUpHint).not.toHaveBeenCalled();
  });

  it("branches on the student's reply: a follow-up question, then an answer", async () => {
    const followUp: FollowUpHint = {
      kind: "question",
      text: "You're on the right line. Which part comes after the dot on line 2, and is it in the list of string methods?",
      assessment: "partly",
      cause_line: 2,
      turn: 1,
      final: false,
      source: "model",
    };
    const answer: FollowUpHint = {
      kind: "answer",
      text: "Yes, that's it. Strings have no isvowel method, so Python stops on line 2. Change line 2 and run it again.",
      assessment: "found_it",
      cause_line: 2,
      turn: 2,
      final: true,
      source: "model",
    };
    mockExecuteCode.mockResolvedValue(crash);
    mockGetStage1Hint.mockResolvedValue(hint);
    mockGetFollowUpHint.mockResolvedValueOnce(followUp).mockResolvedValueOnce(answer);
    const user = userEvent.setup();
    renderStudentApp();
    await logInAsStudent(user);
    await runCode(user);
    await user.click(await screen.findByRole("button", { name: /Give me a hint/ }));
    await screen.findByText(hint.question);

    const send = screen.getByRole("button", { name: /Send answer/ });
    expect((send as HTMLButtonElement).disabled).toBe(true);
    await user.type(screen.getByPlaceholderText(/Answer the question in your own words/), "line 2 looks odd");
    await user.click(send);

    expect(await screen.findByText(followUp.text)).toBeTruthy();
    expect(screen.getByText("line 2 looks odd")).toBeTruthy();
    expect(mockGetFollowUpHint).toHaveBeenLastCalledWith(CODE, "a", crash, [
      { question: hint.question, reply: "line 2 looks odd" },
    ], undefined, SAVED);

    // Enter sends the next reply, with the whole conversation so far.
    await user.type(screen.getByPlaceholderText(/Answer the question in your own words/), "isvowel isnt a string method{Enter}");
    expect(await screen.findByText(answer.text)).toBeTruthy();
    expect(mockGetFollowUpHint).toHaveBeenLastCalledWith(CODE, "a", crash, [
      { question: hint.question, reply: "line 2 looks odd" },
      { question: followUp.text, reply: "isvowel isnt a string method" },
    ], undefined, SAVED);
    expect(screen.getByText(/HINT 3: WHAT'S GOING ON/)).toBeTruthy();
    // An answer ends the hints for this run.
    expect(screen.queryByPlaceholderText(/Answer the question in your own words/)).toBeNull();
  });

  it("keeps the student's reply when the follow-up request fails", async () => {
    mockExecuteCode.mockResolvedValue(crash);
    mockGetStage1Hint.mockResolvedValue(hint);
    mockGetFollowUpHint.mockRejectedValue(new Error("Network Error"));
    const user = userEvent.setup();
    renderStudentApp();
    await logInAsStudent(user);
    await runCode(user);
    await user.click(await screen.findByRole("button", { name: /Give me a hint/ }));
    await user.type(await screen.findByPlaceholderText(/Answer the question in your own words/), "no idea{Enter}");
    expect(await screen.findByText("Network Error")).toBeTruthy();
    expect((screen.getByPlaceholderText(/Answer the question in your own words/) as HTMLTextAreaElement).value).toBe("no idea");
  });

  it("explains the error in plain English instead of Python's message", async () => {
    mockExecuteCode.mockResolvedValue(crash);
    const user = userEvent.setup();
    renderStudentApp();
    await logInAsStudent(user);
    await runCode(user);
    const box = await screen.findByRole("alert");
    expect(within(box).getByText("This string has nothing called isvowel")).toBeTruthy();
    expect(within(box).getByText(/couldn't find one/)).toBeTruthy();
    expect(within(box).queryByText("AttributeError")).toBeNull();
    expect(within(box).queryByText(/object has no attribute/)).toBeNull();
    // Python's own message is still in the Output panel.
    const output = screen.getByRole("log", { name: "Program output" });
    expect(within(output).getByText(/AttributeError: 'str' object has no attribute 'isvowel'/)).toBeTruthy();
  });

  it("falls back to Python's message for results saved before explanations existed", async () => {
    const { friendly_title: _t, friendly_message: _m, ...oldError } = crash.error!;
    mockExecuteCode.mockResolvedValue({ ...crash, error: oldError });
    const user = userEvent.setup();
    renderStudentApp();
    await logInAsStudent(user);
    await runCode(user);
    const box = await screen.findByRole("alert");
    expect(within(box).getByText("AttributeError")).toBeTruthy();
  });

  it("asks about the code that was run, even after the student edits it", async () => {
    mockExecuteCode.mockResolvedValue(crash);
    mockGetStage1Hint.mockResolvedValue(hint);
    const user = userEvent.setup();
    renderStudentApp();
    await logInAsStudent(user);
    await runCode(user);
    await screen.findByRole("button", { name: /Give me a hint/ });
    await user.type(screen.getByLabelText("Code editor"), "# edited");
    await user.click(screen.getByRole("button", { name: /Give me a hint/ }));
    expect(mockGetStage1Hint).toHaveBeenCalledWith(CODE, "a", crash, undefined, SAVED);
  });

  it("clears the hint when the code is run again", async () => {
    mockExecuteCode.mockResolvedValue(crash);
    mockGetStage1Hint.mockResolvedValue(hint);
    const user = userEvent.setup();
    renderStudentApp();
    await logInAsStudent(user);
    await runCode(user);
    await user.click(await screen.findByRole("button", { name: /Give me a hint/ }));
    await screen.findByText(hint.question);

    mockExecuteCode.mockResolvedValue({ ...crash, stderr: "", error: null, exit_code: 0, status: null });
    await user.click(screen.getByRole("button", { name: "Run" }));
    expect(await screen.findByText("No errors to look at. Nice work.")).toBeTruthy();
    expect(screen.queryByText(hint.question)).toBeNull();
  });

  it("offers a hint when the program times out", async () => {
    mockExecuteCode.mockResolvedValue({
      stdout: "",
      stderr: "",
      exit_code: null,
      status: "TO",
      timed_out: true,
      error: null,
      error_id: null,
    });
    const user = userEvent.setup();
    renderStudentApp();
    await logInAsStudent(user);
    await runCode(user);
    expect(await screen.findByRole("button", { name: /Give me a hint/ })).toBeTruthy();
  });

  it("shows the backend's reason when a hint cannot be made", async () => {
    mockExecuteCode.mockResolvedValue(crash);
    const err = new axios.AxiosError("Request failed with status code 503");
    err.response = { data: { detail: "The code runner is unavailable right now." } } as never;
    mockGetStage1Hint.mockRejectedValue(err);
    const user = userEvent.setup();
    renderStudentApp();
    await logInAsStudent(user);
    await runCode(user);
    await user.click(await screen.findByRole("button", { name: /Give me a hint/ }));
    expect(await screen.findByText("The code runner is unavailable right now.")).toBeTruthy();
  });
});
