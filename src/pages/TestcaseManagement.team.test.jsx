import React from "react";
import { render, waitFor } from "@testing-library/react";
import TestcaseManagement from "./TestcaseManagement";
import api from "../api";

jest.mock("../components/AiMarkdown", () => ({
  __esModule: true,
  default: () => null,
}));
jest.mock("xlsx", () => ({ writeFile: () => {}, utils: { book_new: () => ({}), aoa_to_sheet: () => ({}), book_append_sheet: () => {} } }));

jest.mock("../context/AuthContext", () => ({
  useAuth: () => ({ user: { username: "view.user", role: "view_member" } }),
}));

jest.mock("../context/TaskContext", () => ({
  useTaskContext: () => ({
    addTask: () => "task",
    updateTask: () => {},
  }),
}));

jest.mock("../api", () => ({
  __esModule: true,
  default: {
    get: jest.fn(),
    post: jest.fn(),
    delete: jest.fn(),
  },
}));

function testcaseCalls() {
  return api.get.mock.calls.filter((call) => String(call[0]).includes("testcase-mgmt/testcases"));
}

test("does not load testcases until the signed-in team is known", async () => {
  let resolveBranches;
  const branches = new Promise((resolve) => {
    resolveBranches = resolve;
  });
  api.get.mockImplementation((url) => {
    if (String(url).includes("testcase-mgmt/branches")) return branches;
    if (String(url).includes("testcase-mgmt/testcases")) {
      return Promise.resolve({ data: { testcases: [], total_count: 0, available_tags: [] } });
    }
    return Promise.resolve({ data: {} });
  });

  render(<TestcaseManagement />);
  expect(testcaseCalls()).toHaveLength(0);

  resolveBranches({
    data: { branches: ["master", "7.7"], teams: ["CPDB", "AHV", "CDP"], default_team: "CPDB" },
  });

  await waitFor(() => {
    expect(testcaseCalls().length).toBeGreaterThan(0);
  });
  const params = testcaseCalls()[0][1].params;
  expect(params.team).toBe("CPDB");
});
