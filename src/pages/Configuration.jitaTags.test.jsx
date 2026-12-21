import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import Configuration from "./Configuration";
import api from "../api";

const mockAuth = { user: { role: "branch_owner", team: "CDP_FT", username: "branch.user" } };
const TASK_ID = "69786c3e2bc0c4e5a95ff046";

jest.mock("../context/AuthContext", () => ({
  useAuth: () => ({ user: mockAuth.user }),
}));

jest.mock("../api", () => ({
  __esModule: true,
  default: {
    get: jest.fn(),
    post: jest.fn(),
    delete: jest.fn(),
  },
}));

beforeEach(() => {
  mockAuth.user = { role: "branch_owner", team: "CDP_FT", username: "branch.user" };
  api.get.mockReset();
  api.post.mockReset();
  api.get.mockImplementation((url) => {
    if (String(url).includes("tag-extra-task-ids")) {
      return Promise.resolve({ data: { task_ids: [] } });
    }
    if (String(url).endsWith("/config")) {
      return Promise.resolve({ data: { added_tags: ["alpha_tag"] } });
    }
    return Promise.resolve({ data: { entries: [] } });
  });
  api.post.mockImplementation((url, body) => {
    if (String(url).endsWith("/config/tags")) {
      return Promise.resolve({ data: { added_tags: ["alpha_tag", body.tag] } });
    }
    return Promise.resolve({
      data: {
        success: true,
        newly_added: body.task_ids || [],
        removed: body.task_ids || [],
        untagged_now: body.task_ids || [],
      },
    });
  });
});

test("branch owner can append to an existing tag and create a new tag", async () => {
  render(<Configuration />);
  fireEvent.click(screen.getByRole("button", { name: "JITA Tag Management" }));

  await waitFor(() => {
    expect(screen.getByRole("option", { name: "alpha_tag" })).toBeInTheDocument();
  });

  fireEvent.change(screen.getByPlaceholderText("Comma-separated task IDs or a JITA results link"), {
    target: { value: TASK_ID },
  });
  fireEvent.click(screen.getByRole("button", { name: "Add" }));

  await waitFor(() => {
    expect(api.post).toHaveBeenCalledWith(
      "/mcp/regression/config/tag-extra-task-ids",
      expect.objectContaining({
        tag: "alpha_tag",
        task_ids: [TASK_ID],
        validate_tag: true,
        add_missing_tag: true,
      }),
      { timeout: 90000 },
    );
  });

  fireEvent.click(screen.getByLabelText("New tag"));
  fireEvent.change(screen.getByPlaceholderText("tester tag name"), {
    target: { value: "beta_tag" },
  });
  fireEvent.change(screen.getByPlaceholderText("Comma-separated task IDs or a JITA results link"), {
    target: { value: TASK_ID },
  });
  fireEvent.click(screen.getByRole("button", { name: "Add" }));

  await waitFor(() => {
    expect(api.post).toHaveBeenCalledWith("/mcp/regression/config/tags", { tag: "beta_tag" });
  });
  expect(screen.getByRole("button", { name: "Remove" })).toBeDisabled();
});

test("remove sends the selected tag and task IDs", async () => {
  render(<Configuration />);
  fireEvent.click(screen.getByRole("button", { name: "JITA Tag Management" }));
  await waitFor(() => {
    expect(screen.getByRole("option", { name: "alpha_tag" })).toBeInTheDocument();
  });
  fireEvent.change(screen.getByPlaceholderText("Comma-separated task IDs or a JITA results link"), {
    target: { value: TASK_ID },
  });
  fireEvent.click(screen.getByRole("button", { name: "Remove" }));

  await waitFor(() => {
    expect(api.post).toHaveBeenCalledWith(
      "/mcp/regression/config/tag-extra-task-ids",
      expect.objectContaining({
        action: "remove",
        tag: "alpha_tag",
        task_ids: [TASK_ID],
        remove_tag_from_jita: true,
      }),
      { timeout: 90000 },
    );
  });
});

test("team member does not see JITA Tag Management", async () => {
  mockAuth.user = { role: "team_member", team: "CDP_FT", username: "member.user" };
  render(<Configuration />);
  expect(screen.queryByRole("button", { name: "JITA Tag Management" })).not.toBeInTheDocument();
  await waitFor(() => {
    expect(api.get).toHaveBeenCalled();
  });
});
