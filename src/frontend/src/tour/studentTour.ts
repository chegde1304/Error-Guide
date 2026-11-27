/**
 * Intro tour for the Student View. Points out the main parts of the page
 * one at a time, using the data-tour markers in App.tsx. With an empty
 * editor it runs as a demo in two parts. First it puts in code that crashes
 * and the student runs it. Then it puts in code that reads input and runs
 * but prints the wrong thing: the tour types the input and the expected
 * output for the student, who runs it and checks the output.
 */
import { driver, type Driver, type DriveStep } from "driver.js";
import "driver.js/dist/driver.css";
import type { ExecutionResponse, OutputCheck, Stage1Hint } from "../types";
import { saveTourStatus } from "./tourStatus";

type TourOptions = {
  languageLabel: string; // e.g. "Python"
  extension: string; // e.g. "py"
  demo: boolean; // true when the editor was empty, so sample code can be used
  onLoadSample: () => void; // puts the sample code in the editor
  onLoadLogicSample: () => void; // puts the second sample and its input in
  onFillExpected: () => void; // opens Expected behaviour and types in it
  onEnd: () => void; // tidies up after the tour, however it ends
};

// Broken sample code the tour puts in the editor, with the result Run shows
// for it and the hint "Give me a hint" shows. Both are made up on the
// frontend so tour runs never reach the backend.
// The logic sample is the second part: code that reads input and runs
// without crashing, the input the tour types for it, the output the student
// expected, and what checking the output and asking for a hint show.
type LogicSample = {
  code: string;
  stdin: string;
  expected: string;
  result: ExecutionResponse;
  check: OutputCheck;
  hint: Stage1Hint;
};
type TourSample = {
  code: string;
  result: ExecutionResponse;
  hint: Stage1Hint;
  logic: LogicSample;
};

const sampleHint = (question: string, line: number): Stage1Hint => ({
  question,
  error_type: null,
  error_line: line,
  cause_line: line,
  source: "fallback",
});

// The two numbers are joined as text instead of added, so 3 and 4 print 34
// instead of 7. The same mistake in each language.
const logicRun = (): ExecutionResponse => ({
  stdout: "34\n",
  stderr: "",
  exit_code: 0,
  status: null,
  timed_out: false,
  error: null,
  error_id: null,
});

const logicCheck: OutputCheck = {
  matches: false,
  title: "Line 1 of the output is different",
  message: 'You expected "7", but your program printed "34".',
  first_diff: 1,
  expected_line: "7",
  actual_line: "34",
};

const logicHint = (question: string, line: number): Stage1Hint => ({
  ...sampleHint(question, line),
  category: "calculation",
  category_label: "a calculation mistake",
});

const tourSamples: Record<string, TourSample> = {
  Python: {
    code: "numbers = [1, 2, 3]\nprint(numbers[3])\n",
    result: {
      stdout: "",
      stderr: "IndexError: list index out of range",
      exit_code: 1,
      status: null,
      timed_out: false,
      error: {
        error_type: "IndexError",
        message: "list index out of range",
        line_number: 2,
        code_snippet: "print(numbers[3])",
        friendly_title: "That position doesn't exist in the list",
        friendly_message:
          "On line 2, you ask for an item by its position with [ ], but the list doesn't have an item at that position.",
      },
      error_id: null,
    },
    hint: sampleHint(
      "On line 2 you ask for numbers[3]. How many items are in numbers, and what position number does Python give the first one?",
      2,
    ),
    logic: {
      code: "first = input()\nsecond = input()\nprint(first + second)\n",
      stdin: "3\n4",
      expected: "7",
      result: logicRun(),
      check: logicCheck,
      hint: logicHint(
        "On line 3 you use + on first and second. What type of value does input() give you back, and what does + do with two of those?",
        3,
      ),
    },
  },
  Java: {
    code:
      "public class Main {\n" +
      "    public static void main(String[] args) {\n" +
      "        int[] numbers = {1, 2, 3};\n" +
      "        System.out.println(numbers[3]);\n" +
      "    }\n" +
      "}\n",
    result: {
      stdout: "",
      stderr:
        "ArrayIndexOutOfBoundsException: Index 3 out of bounds for length 3",
      exit_code: 1,
      status: null,
      timed_out: false,
      error: {
        error_type: "ArrayIndexOutOfBoundsException",
        message: "Index 3 out of bounds for length 3",
        line_number: 4,
        code_snippet: "System.out.println(numbers[3]);",
        friendly_title: "That position doesn't exist in the array",
        friendly_message:
          "On line 4, you ask for an item by its position with [ ], but the array doesn't have an item at that position.",
      },
      error_id: null,
    },
    hint: sampleHint(
      "On line 4 you ask for numbers[3]. How many items are in numbers, and what index does Java give the first one?",
      4,
    ),
    logic: {
      code:
        "import java.util.Scanner;\n" +
        "\n" +
        "public class Main {\n" +
        "    public static void main(String[] args) {\n" +
        "        Scanner in = new Scanner(System.in);\n" +
        "        String first = in.nextLine();\n" +
        "        String second = in.nextLine();\n" +
        "        System.out.println(first + second);\n" +
        "    }\n" +
        "}\n",
      stdin: "3\n4",
      expected: "7",
      result: logicRun(),
      check: logicCheck,
      hint: logicHint(
        "On line 8 you use + on first and second. What type are they, and what does + do with two values of that type?",
        8,
      ),
    },
  },
  JavaScript: {
    code: "const numbers = [1, 2, 3];\nconsole.log(numbers[3].toFixed(1));\n",
    result: {
      stdout: "",
      stderr:
        "TypeError: Cannot read properties of undefined (reading 'toFixed')",
      exit_code: 1,
      status: null,
      timed_out: false,
      error: {
        error_type: "TypeError",
        message: "Cannot read properties of undefined (reading 'toFixed')",
        line_number: 2,
        code_snippet: "console.log(numbers[3].toFixed(1));",
        friendly_title: "The value is undefined, so it has no .toFixed",
        friendly_message:
          "On line 2, you use .toFixed on a value, but that value is undefined, which means \"no value\".",
      },
      error_id: null,
    },
    hint: sampleHint(
      "On line 2 you ask for numbers[3]. How many items are in numbers, and what index does JavaScript give the first one?",
      2,
    ),
    logic: {
      code:
        'const lines = require("fs").readFileSync(0, "utf8").split("\\n");\n' +
        "const first = lines[0];\n" +
        "const second = lines[1];\n" +
        "console.log(first + second);\n",
      stdin: "3\n4",
      expected: "7",
      result: logicRun(),
      check: logicCheck,
      hint: logicHint(
        "On line 4 you use + on first and second. What type of value did you read them in as, and what does + do with two of those?",
        4,
      ),
    },
  },
};

// The sample for the student's language, falling back to Python.
export const getTourSample = (languageLabel: string): TourSample =>
  tourSamples[languageLabel] ?? tourSamples.Python;

// Marker for the Run step, so App can tell when the tour is waiting on Run.
export const tourRunStep = '[data-tour="run"]';
// Marker for the "Check my output" step, so App can tell when the tour is
// waiting on the check.
export const tourCheckStep = '[data-tour="check-output"]';

// Whether an element is on screen right now. The upload button goes once
// there is code in the editor, and the divider is hidden on smaller screens.
const isOnScreen = (selector: string): boolean => {
  const element = document.querySelector(selector);
  return element !== null && element.getClientRects().length > 0;
};

// Includes a step only if its element is on screen when the tour starts.
const ifOnScreen = (step: DriveStep): DriveStep[] =>
  typeof step.element === "string" && isOnScreen(step.element) ? [step] : [];

const buildSteps = (options: TourOptions, tour: Driver): DriveStep[] => {
  const {
    languageLabel,
    extension,
    demo,
    onLoadSample,
    onLoadLogicSample,
    onFillExpected,
  } = options;

  const welcome: DriveStep = {
    popover: {
      title: "Welcome!",
      description: demo
        ? "Here's a quick look around. You'll try running some broken code to see how it works. You can close this any time."
        : "Here's a quick look around before you start. You can close this any time.",
    },
  };

  const editor: DriveStep = {
    element: '[data-tour="editor"]',
    popover: {
      title: "Your code",
      description: `Type or paste the ${languageLabel} code that isn't working here.`,
      side: "right",
    },
  };

  const divider = ifOnScreen({
    element: '[data-tour="divider"]',
    popover: {
      title: "Make more room",
      description:
        "Drag this line to give your code or the hints more space. Double-click it to reset.",
    },
  });

  const help: DriveStep = {
    element: '[data-tour="help"]',
    popover: {
      title: "Need this again?",
      description: "Click here any time to replay this tour.",
      side: "bottom",
      align: "end",
    },
  };

  // Student already has code: describe each part without running anything.
  if (!demo) {
    return [
      welcome,
      editor,
      {
        element: '[data-tour="stdin"]',
        popover: {
          title: "Input for your program",
          description:
            "If your program asks for input, type it here before you run it, one line for each time it asks.",
          side: "top",
        },
      },
      {
        element: tourRunStep,
        popover: {
          title: "Run your code",
          description:
            "Click Run to run your code safely. Run it again whenever you make a change.",
          side: "bottom",
        },
      },
      {
        element: '[data-tour="output"]',
        popover: {
          title: "See what happened",
          description:
            "Anything your program prints shows up here. If it crashes, the error appears in red. If it runs without crashing, an Expected behaviour tab appears here too.",
          side: "top",
        },
      },
      ...ifOnScreen({
        element: '[data-tour="expected-tab"]',
        popover: {
          title: "Expected behaviour",
          description:
            "Type what you expected your program to print and check it. If the output is different, you can ask for a hint about where it goes wrong.",
          side: "bottom",
        },
      }),
      {
        element: '[data-tour="assistant"]',
        popover: {
          title: "Get help with errors",
          description:
            "When your code has an error, this tells you what happened and which line to look at. You can then ask for a hint: a question that points you towards the problem so you can fix it yourself.",
          side: "left",
        },
      },
      ...divider,
      help,
    ];
  }

  // Demo: put in sample code after the upload step, then have the student run it.
  return [
    welcome,
    editor,
    {
      element: '[data-tour="upload"]',
      popover: {
        title: "Or upload a file",
        description: `Already have your code in a .${extension} file? Upload it here instead. Click Next and we'll put in some broken code for you to try.`,
        onNextClick: () => {
          onLoadSample();
          tour.moveNext();
        },
      },
    },
    {
      element: tourRunStep,
      disableActiveInteraction: false, // the student clicks Run here
      popover: {
        title: "Run your code",
        description:
          "We've put some broken code in for you. Click Run to see what happens.",
        side: "bottom",
        showButtons: ["close"], // App moves the tour on once the result shows
      },
    },
    {
      element: '[data-tour="output"]',
      popover: {
        title: "See what happened",
        description:
          "Your program crashed, so the error shows here in red. Anything your program prints shows up here too.",
        side: "top",
      },
    },
    {
      element: '[data-tour="error"]',
      popover: {
        title: "What happened and where",
        description:
          'This explains the error in plain words, without the jargon. "Go to line" jumps straight to the line Python stopped at.',
        side: "left",
      },
    },
    {
      element: '[data-tour="help-choice"]',
      popover: {
        title: "Ask for a hint",
        description:
          "A hint is a question about your code. It points you at what to check, without giving the answer away, so you find the fix yourself. Click Next to try a program that doesn't crash but prints the wrong thing.",
        side: "left",
        onNextClick: () => {
          onLoadLogicSample();
          tour.moveNext();
        },
      },
    },
    {
      element: '[data-tour="stdin"]',
      popover: {
        title: "Input for your program",
        description:
          "This new program asks for two numbers and adds them. When a program asks for input, type it here, one line for each time it asks. We've typed 3 and 4 for you.",
        side: "top",
        showButtons: ["next", "close"], // the first part's result is gone
      },
    },
    {
      element: tourRunStep,
      disableActiveInteraction: false, // the student clicks Run here
      popover: {
        title: "Run it",
        description:
          "Click Run. The program gets 3 and 4 as its input.",
        side: "bottom",
        showButtons: ["close"], // App moves the tour on once the result shows
      },
    },
    {
      element: '[data-tour="output"]',
      onHighlightStarted: () => onFillExpected(),
      popover: {
        title: "Expected behaviour",
        description:
          "No crash this time, but is 34 right? Some mistakes don't stop a program. In the Expected behaviour tab you type what you expected it to print. We've typed 7, since 3 + 4 is 7.",
        side: "top",
      },
    },
    {
      element: tourCheckStep,
      disableActiveInteraction: false, // the student clicks the button here
      popover: {
        title: "Check the output",
        description: "Click Check my output to compare it with what you expected.",
        side: "top",
        showButtons: ["close"], // App moves the tour on once the check shows
      },
    },
    {
      element: '[data-tour="logic-error"]',
      popover: {
        title: "Where it goes wrong",
        description:
          "This shows where the output is different from what you expected. You can ask for a hint here too, about why it prints 34.",
        side: "left",
      },
    },
    ...divider,
    help,
  ];
};

// Starts the tour from the first step. Returns it so App can move it on
// once the student has clicked Run.
export const startStudentTour = (options: TourOptions): Driver => {
  const tour = driver({
    // Highlighted elements can't be clicked during the tour. The demo's
    // Run step turns this back off so the student can click Run.
    disableActiveInteraction: true,
    showProgress: true,
    progressText: "{{current}} of {{total}}",
    nextBtnText: "Next",
    prevBtnText: "Back",
    doneBtnText: "Done",
    popoverClass: "student-tour",
    // Runs however the tour closes: Done, the X, Escape or clicking outside.
    // Done on the last step counts as completed, anything else as skipped.
    // Saved to the student's account so it only starts by itself once.
    onDestroyStarted: () => {
      void saveTourStatus(
        "student",
        tour.hasNextStep() ? "skipped" : "completed",
      );
      options.onEnd();
      tour.destroy();
    },
  });
  tour.setSteps(buildSteps(options, tour));
  tour.drive();
  return tour;
};
