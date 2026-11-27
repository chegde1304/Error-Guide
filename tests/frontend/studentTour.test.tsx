// The intro tour's demo in the Student View. With an empty editor it puts in
// code that crashes for the student to run, then code that reads input and
// prints the wrong thing, typing the input and the expected output for them.
// Nothing in the demo reaches the backend.

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor } from "@testing-library/react";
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
import { getTourSample } from "../../src/frontend/src/tour/studentTour";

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

// The tour saves its status to the account, which there isn't here.
vi.mock("../../src/frontend/src/tour/tourStatus", async (importOriginal) => ({
  ...(await importOriginal<
    typeof import("../../src/frontend/src/tour/tourStatus")
  >()),
  saveTourStatus: vi.fn(),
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

const sample = getTourSample("Python");

// The title of the tour step showing now.
const stepTitle = () =>
  document.querySelector(".driver-popover-title")?.textContent ?? null;

const waitForStep = (title: string) =>
  waitFor(() => expect(stepTitle()).toBe(title));

const clickNext = async (user: ReturnType<typeof userEvent.setup>) => {
  const next = document.querySelector<HTMLButtonElement>(
    ".driver-popover-next-btn",
  );
  expect(next).not.toBeNull();
  await user.click(next!);
};

describe("intro tour demo", () => {
  beforeEach(() => {
    mockEmptySessionHistory();
    window.matchMedia = vi.fn().mockReturnValue({ matches: false });
    Element.prototype.scrollTo = vi.fn();
    Element.prototype.scrollIntoView = vi.fn();
  });
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
    sessionStorage.clear();
  });

  it("fills in the input and expected output, then tidies up", async () => {
    const user = userEvent.setup();
    renderStudentApp();
    await logInAsStudent(user);

    await user.click(screen.getByRole("button", { name: "Show the intro tour" }));
    await waitForStep("Welcome!");
    await clickNext(user);
    await waitForStep("Your code");
    await clickNext(user);
    await waitForStep("Or upload a file");
    await clickNext(user);

    // Part one: code that crashes.
    await waitForStep("Run your code");
    expect(screen.getByLabelText("Code editor")).toHaveProperty(
      "value",
      sample.code,
    );
    await user.click(screen.getByRole("button", { name: "Run" }));
    await waitForStep("See what happened");
    await clickNext(user);
    await waitForStep("What happened and where");
    await clickNext(user);
    await waitForStep("Ask for a hint");
    await clickNext(user);

    // Part two: code that reads input, with the input typed in.
    await waitForStep("Input for your program");
    expect(screen.getByLabelText("Code editor")).toHaveProperty(
      "value",
      sample.logic.code,
    );
    expect(screen.getByLabelText("Program input")).toHaveProperty(
      "value",
      "3\n4",
    );
    expect(screen.queryByText(/That position doesn't exist/)).toBeNull();
    await clickNext(user);

    await waitForStep("Run it");
    await user.click(screen.getByRole("button", { name: "Run" }));

    // The Expected behaviour tab opens with the expected output typed in.
    await waitForStep("Expected behaviour");
    expect(
      screen.getByRole("tab", { name: /Expected behaviour/ }),
    ).toHaveProperty("ariaSelected", "true");
    expect(screen.getByLabelText("Expected output")).toHaveProperty(
      "value",
      "7",
    );
    await clickNext(user);

    await waitForStep("Check the output");
    await user.click(screen.getByRole("button", { name: /Check my output/ }));
    await waitForStep("Where it goes wrong");
    expect(screen.getByText(sample.logic.check.title)).toBeTruthy();

    // A hint in the demo is the sample one about the logic error.
    await user.click(screen.getByRole("button", { name: /Give me a hint/ }));
    expect(await screen.findByText(sample.logic.hint.question)).toBeTruthy();

    await clickNext(user);
    await waitForStep("Need this again?");
    await clickNext(user); // Done

    // Everything the demo put in is gone, and nothing reached the backend.
    await waitFor(() => expect(stepTitle()).toBeNull());
    expect(screen.getByLabelText("Code editor")).toHaveProperty("value", "");
    expect(screen.getByLabelText("Program input")).toHaveProperty("value", "");
    expect(screen.queryByRole("tab", { name: /Expected behaviour/ })).toBeNull();
    expect(vi.mocked(executeCode)).not.toHaveBeenCalled();
    expect(vi.mocked(checkOutput)).not.toHaveBeenCalled();
    expect(vi.mocked(getStage1Hint)).not.toHaveBeenCalled();
  });

  it("runs the demo even with code in the editor, then puts the student's work back", async () => {
    const code = "print('hi')\n";
    vi.mocked(executeCode).mockResolvedValue({
      stdout: "hi\n",
      stderr: "",
      exit_code: 0,
      status: null,
      timed_out: false,
      error: null,
      error_id: null,
    });
    const user = userEvent.setup();
    renderStudentApp();
    await logInAsStudent(user);
    await user.type(screen.getByLabelText("Code editor"), code);
    await user.type(screen.getByLabelText("Program input"), "my input");
    await user.click(screen.getByRole("button", { name: "Run" }));
    expect(await screen.findByText("hi")).toBeTruthy();

    // The tour sets the student's work aside and runs the hands-on demo.
    await user.click(screen.getByRole("button", { name: "Show the intro tour" }));
    await waitForStep("Welcome!");
    expect(screen.getByLabelText("Code editor")).toHaveProperty("value", "");
    await clickNext(user);
    await clickNext(user);
    await waitForStep("Or upload a file");
    await clickNext(user);
    await waitForStep("Run your code");
    await user.click(screen.getByRole("button", { name: "Run" }));
    await waitForStep("See what happened");

    // Closing the tour puts the student's code, input and run back.
    const close = document.querySelector<HTMLButtonElement>(
      ".driver-popover-close-btn",
    );
    await user.click(close!);
    await waitFor(() => expect(stepTitle()).toBeNull());
    expect(screen.getByLabelText("Code editor")).toHaveProperty("value", code);
    expect(screen.getByLabelText("Program input")).toHaveProperty(
      "value",
      "my input",
    );
    expect(screen.getByText("hi")).toBeTruthy();
    expect(screen.queryByText(/That position doesn't exist/)).toBeNull();
    expect(vi.mocked(executeCode)).toHaveBeenCalledTimes(1);
  });

  it("puts the student's hint and follow-ups back after the tour", async () => {
    const code = "word = 'a'\nprint(word.isvowel())\n";
    vi.mocked(executeCode).mockResolvedValue({
      stdout: "",
      stderr: "AttributeError: 'str' object has no attribute 'isvowel'",
      exit_code: 1,
      status: "RE",
      timed_out: false,
      error: {
        error_type: "AttributeError",
        message: "'str' object has no attribute 'isvowel'",
        line_number: 2,
        code_snippet: "print(word.isvowel())",
        friendly_title: "This string has nothing called isvowel",
        friendly_message: "On line 2, you use .isvowel on a string (text).",
      },
      error_id: null,
    });
    const question =
      "On line 2 you call isvowel() on a string. Is isvowel one of the methods strings have?";
    vi.mocked(getStage1Hint).mockResolvedValue({
      question,
      error_type: "AttributeError",
      error_line: 2,
      cause_line: 2,
      source: "model",
    });
    const followUp = "Which part comes after the dot on line 2?";
    vi.mocked(getFollowUpHint).mockResolvedValue({
      kind: "question",
      text: followUp,
      assessment: "partly",
      cause_line: 2,
      turn: 1,
      final: false,
      source: "model",
    });
    const user = userEvent.setup();
    renderStudentApp();
    await logInAsStudent(user);
    await user.type(screen.getByLabelText("Code editor"), code);
    await user.click(screen.getByRole("button", { name: "Run" }));
    await user.click(await screen.findByRole("button", { name: /Give me a hint/ }));
    await screen.findByText(question);
    await user.type(
      screen.getByPlaceholderText(/Answer the question in your own words/),
      "line 2 looks odd{Enter}",
    );
    await screen.findByText(followUp);

    await user.click(screen.getByRole("button", { name: "Show the intro tour" }));
    await waitForStep("Welcome!");
    expect(screen.queryByText(question)).toBeNull();
    await user.click(
      document.querySelector<HTMLButtonElement>(".driver-popover-close-btn")!,
    );
    await waitFor(() => expect(stepTitle()).toBeNull());

    expect(screen.getByLabelText("Code editor")).toHaveProperty("value", code);
    expect(await screen.findByText(question)).toBeTruthy();
    expect(screen.getByText("line 2 looks odd")).toBeTruthy();
    expect(screen.getByText(followUp)).toBeTruthy();
    expect(vi.mocked(getStage1Hint)).toHaveBeenCalledTimes(1);
  });
});
