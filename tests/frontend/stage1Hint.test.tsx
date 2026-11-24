// Student View with stage 1 hints: run the code, ask for a hint, and get one
// leading question about the error. There is no chat.

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axios from "axios";
import {
  logInAsStudent,
  mockEmptySessionHistory,
  renderStudentApp,
} from "./studentLogin";
import { executeCode, getStage1Hint } from "../../src/frontend/src/api";
import type { ExecutionResponse, Stage1Hint } from "../../src/frontend/src/types";

vi.mock("../../src/frontend/src/api", () => ({
  executeCode: vi.fn(),
  getStage1Hint: vi.fn(),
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
  });
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
    sessionStorage.clear();
  });

  it("shows one leading question for the run's error, with no chat box", async () => {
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
    );
    await user.click(await screen.findByRole("button", { name: /Give me a hint/ }));

    expect(await screen.findByText(hint.question)).toBeTruthy();
    expect(mockGetStage1Hint).toHaveBeenCalledWith(CODE, "a", crash);
    expect(screen.getByRole("button", { name: "Look at line 2" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Give me a hint/ })).toBeNull();
    expect(screen.queryByPlaceholderText(/Reply/)).toBeNull();
    expect(screen.queryByRole("button", { name: /Send/ })).toBeNull();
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
    expect(mockGetStage1Hint).toHaveBeenCalledWith(CODE, "a", crash);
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
