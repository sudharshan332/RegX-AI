import React from "react";
import { render, waitFor, fireEvent, screen } from "@testing-library/react";
import TestcaseManagement from "./TestcaseManagement";
import api from "../api";

jest.mock("../components/AiMarkdown", () => ({
  __esModule: true,
  default: () => null,
}));
jest.mock("xlsx", () => ({
  writeFile: () => {},
  utils: { book_new: () => ({}), aoa_to_sheet: () => ({}), book_append_sheet: () => {} },
}));
jest.mock("../context/TaskContext", () => ({
  useTaskContext: () => ({ addTask: () => "task", updateTask: () => {} }),
}));

const mockAuth = { user: { username: "view.user", role: "view_member" } };
jest.mock("../context/AuthContext", () => ({
  useAuth: () => ({ user: mockAuth.user }),
}));

jest.mock("../api", () => ({
  __esModule: true,
  default: { get: jest.fn(), post: jest.fn(), delete: jest.fn() },
}));

function loadPage() {
  api.get.mockImplementation((url) => {
    if (String(url).includes("testcase-mgmt/branches")) {
      return Promise.resolve({
        data: { branches: ["7.7"], teams: ["CDP"], default_team: "CDP" },
      });
    }
    if (String(url).includes("testcase-mgmt/testcases")) {
      return Promise.resolve({
        data: {
          testcases: [{
            oid: "oid1",
            name: "cdp.example.test",
            target: "PC-ganges-7.7-stable-pc-tar",
            target_service: "PC",
          }],
          total_count: 1,
          available_tags: [],
        },
      });
    }
    return Promise.resolve({ data: {} });
  });
  api.post.mockResolvedValue({ data: { results: [] } });
  render(<TestcaseManagement />);
}

test("view members see the manual update action disabled", async () => {
  mockAuth.user = { username: "view.user", role: "view_member" };
  loadPage();
  await screen.findByText("cdp.example.test");
  fireEvent.click(screen.getByRole("button", { name: /Actions/ }));
  const item = screen.getByRole("button", { name: "TCMS-Add Manual Test Results" });
  expect(item).toBeDisabled();
  expect(item).toHaveAttribute("title", "Super admin or Admin only");
});

test("an admin opens the dialog with the selected test and their user id", async () => {
  mockAuth.user = { username: "admin.user", role: "admin" };
  loadPage();
  await screen.findByText("cdp.example.test");
  const boxes = screen.getAllByRole("checkbox");
  fireEvent.click(boxes[boxes.length - 1]);
  fireEvent.click(screen.getByRole("button", { name: /Actions/ }));
  fireEvent.click(screen.getByRole("button", { name: "TCMS-Add Manual Test Results" }));
  expect(screen.getByRole("heading", { name: "TCMS-Add Manual Test Results" })).toBeInTheDocument();
  expect(screen.getByDisplayValue("cdp.example.test")).toBeInTheDocument();
  expect(screen.getByDisplayValue("admin.user")).toBeInTheDocument();
  expect(screen.getByText(/PC · tar · ganges-7.7-stable-pc/)).toBeInTheDocument();
});

test("a failed TCMS update is highlighted on the testcase row", async () => {
  mockAuth.user = { username: "admin.user", role: "admin" };
  loadPage();
  await screen.findByText("cdp.example.test");
  const boxes = screen.getAllByRole("checkbox");
  fireEvent.click(boxes[boxes.length - 1]);
  fireEvent.click(screen.getByRole("button", { name: /Actions/ }));
  fireEvent.click(screen.getByRole("button", { name: "TCMS-Add Manual Test Results" }));
  const inputs = document.querySelectorAll(".tc-manual-modal input[type='text']");
  fireEvent.change(inputs[1], { target: { value: "abc123" } });
  api.post.mockResolvedValue({
    data: {
      results: [{
        name: "cdp.example.test",
        success: false,
        message: "rejected",
      }],
    },
  });
  fireEvent.click(screen.getByRole("button", { name: "Update TCMS" }));
  const failed = await screen.findByText(/rejected/);
  expect(failed.closest("li")).toHaveClass("tc-manual-fail");
  await waitFor(() => {
    expect(document.querySelector("tr.manual-result-failed")).toHaveTextContent("cdp.example.test");
  });
});
