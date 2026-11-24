// Shared setup for Student View tests: renders the whole app with a fake
// login, and walks through signing in and starting a session the way a
// student does. Test files must still vi.mock the api module themselves.

import { useState, type ReactNode } from "react";
import { render, screen } from "@testing-library/react";
import type userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import type { Session } from "@supabase/supabase-js";
import { vi } from "vitest";
import App from "../../src/frontend/src/App";
import {
  AuthContext,
  type AuthContextValue,
} from "../../src/frontend/src/auth/context";
import { StudentSessionProvider } from "../../src/frontend/src/session/StudentSessionContext";
import {
  appendChatMessages,
  createStudentSession,
  getStudentSession,
  listStudentSessions,
  saveSessionState,
} from "../../src/frontend/src/api";

// Signing in succeeds for any email and password as a student who has
// already skipped the intro tour, and signing out works. The role is needed
// by ProtectedRoute and the welcome page. The tour status lives in the
// account's metadata, and without it the tour starts and Run shows its
// sample result instead of calling the API.
function FakeAuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
  const value: AuthContextValue = {
    session,
    role: session ? "student" : null,
    loading: false,
    signIn: async (email) => {
      setSession({
        user: { email, user_metadata: { student_tour_status: "skipped" } },
      } as unknown as Session);
      return { error: null, role: "student" };
    },
    signUp: async () => ({ error: null }),
    signOut: async () => setSession(null),
  };
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export const renderStudentApp = () =>
  render(
    <MemoryRouter initialEntries={["/"]}>
      <FakeAuthProvider>
        <StudentSessionProvider>
          <App />
        </StudentSessionProvider>
      </FakeAuthProvider>
    </MemoryRouter>,
  );

// A student with no saved sessions, whose new sessions save without errors.
export const mockEmptySessionHistory = () => {
  vi.mocked(listStudentSessions).mockResolvedValue([]);
  vi.mocked(getStudentSession).mockResolvedValue(null);
  vi.mocked(createStudentSession).mockResolvedValue();
  vi.mocked(appendChatMessages).mockResolvedValue();
  vi.mocked(saveSessionState).mockResolvedValue();
};

// Signs in from the welcome page and starts a CSSE1001 session from the
// session history, ending on the Student View.
export const logInAsStudent = async (
  user: ReturnType<typeof userEvent.setup>,
) => {
  await user.type(screen.getByLabelText("Email"), "student@example.com");
  await user.type(screen.getByLabelText("Password"), "password123");
  await user.click(screen.getByRole("button", { name: "Sign in as Student" }));
  await user.selectOptions(await screen.findByLabelText("Course"), "CSSE1001");
  await user.click(screen.getByRole("button", { name: "Start session" }));
  await screen.findByRole("button", { name: "Run" });
};
