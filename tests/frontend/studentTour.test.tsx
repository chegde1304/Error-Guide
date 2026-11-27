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
});
