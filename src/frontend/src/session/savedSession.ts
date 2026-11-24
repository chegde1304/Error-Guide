/**
 * Rebuilds the Student View from the copy saved on the student's account, so
 * a session can be continued after a refresh or from the session history.
 * Only the code and the last run are restored; hints are asked for again.
 */
import { createStudentSession, getStudentSession } from "../api";
import type { ExecutionResponse, StudentSessionDetail } from "../types";

// The Student View state rebuilt from a saved session.
export type RestoredSession = {
  code: string;
  result: ExecutionResponse | null;
};

export function restoreSession(detail: StudentSessionDetail): RestoredSession {
  return { code: detail.code ?? "", result: detail.last_execution };
}

// The saved copy of this session, or null for a new one. A session the
// backend doesn't know yet is registered, so its chat can be saved from now on.
export async function loadOrRegisterSession(
  sessionId: string,
  course: string,
  language: string,
): Promise<StudentSessionDetail | null> {
  const detail = await getStudentSession(sessionId);
  if (detail) return detail;
  await createStudentSession(sessionId, course, language);
  return null;
}
