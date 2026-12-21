import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import Configuration from "./Configuration";
import api from "../api";

const mockAuth = { user: { role: "branch_owner", team: "CDP_FT", username: "branch.user" } };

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

const ownersPayload = {
  entries: [
    { owner: "Ann Owner", testcases: ["acropolis.tests.foo~~~disk", "acropolis.tests.bar"] },
  ],
  testcase_count: 2,
  sourcegraph_rev: "",
  lst_root: "test_sets/milestones/7.7/CDP",
  branches: ["ganges-7.7-stable", "master"],
  imported_from_csv: true,
  csv_present: false,
};

function comparePayload(branch) {
  return {
    sourcegraph_rev: branch,
    lst_root: "test_sets/milestones/7.7/CDP",
    files_scanned: 2,
    file_errors: [],
    matched: [
      {
        testcase: "acropolis.tests.foo",
        stored_name: "acropolis.tests.foo~~~disk",
        owner: "Ann Owner",
      },
      {
        testcase: "acropolis.tests.bar",
        stored_name: "acropolis.tests.bar",
        owner: "Ann Owner",
      },
    ],
    in_lst_no_owner: ["only.lst"],
    in_owner_list_not_in_lst: [],
    counts: { matched: 2, in_lst_no_owner: 1, in_owner_list_not_in_lst: 0 },
  };
}

beforeEach(() => {
  mockAuth.user = { role: "admin", team: "CDP_FT", username: "admin.user" };
  api.get.mockReset();
  api.post.mockReset();
  api.delete.mockReset();
  api.get.mockResolvedValue({ data: ownersPayload });
  api.post.mockImplementation((url, body) => {
    if (String(url).includes("search-branches")) {
      const query = String(body?.query || "").toLowerCase();
      const branches = ["ganges-7.7-stable", "ganges-7.6-stable", "master"]
        .filter((name) => name.includes(query));
      return Promise.resolve({ data: { branches } });
    }
    if (String(url).includes("/compare")) {
      return Promise.resolve({ data: comparePayload(body.branch) });
    }
    return Promise.resolve({ data: { parsed_count: 1, added: 1, moved: 0 } });
  });
  api.delete.mockResolvedValue({ data: { removed: 1 } });
  jest.spyOn(window, "confirm").mockReturnValue(true);
});

afterEach(() => {
  window.confirm.mockRestore();
});

test("compare stays disabled until a branch is selected and sends that branch", async () => {
  render(<Configuration />);

  const compare = await screen.findByRole("button", { name: "Compare with LST" });
  expect(compare).toBeDisabled();

  fireEvent.change(screen.getByLabelText("Branch"), { target: { value: "ganges" } });
  await waitFor(() => {
    expect(api.post).toHaveBeenCalledWith(
      "/mcp/regression/dynamic-jp/search-branches",
      { query: "ganges" },
    );
  });
  fireEvent.click(await screen.findByRole("option", { name: "ganges-7.7-stable" }));
  expect(screen.getByLabelText("Branch")).toHaveValue("ganges-7.7-stable");
  expect(screen.getByRole("button", { name: "Compare with LST" })).toBeEnabled();
  fireEvent.click(screen.getByRole("button", { name: "Compare with LST" }));

  await waitFor(() => {
    expect(api.post).toHaveBeenCalledWith(
      "/mcp/regression/configuration/owners/compare",
      { branch: "ganges-7.7-stable" },
    );
  });
  expect(await screen.findByText(/Compared with ganges-7.7-stable/)).toBeInTheDocument();
  expect(screen.getByRole("checkbox", { name: "acropolis.tests.foo" })).toBeInTheDocument();
});

test("remove selected deletes the checked matched rows", async () => {
  render(<Configuration />);
  fireEvent.change(await screen.findByLabelText("Branch"), { target: { value: "master" } });
  fireEvent.click(screen.getByRole("button", { name: "Compare with LST" }));

  const row = await screen.findByRole("checkbox", { name: "acropolis.tests.foo" });
  expect(screen.getByRole("button", { name: "Remove selected" })).toBeDisabled();
  fireEvent.click(row);
  fireEvent.click(screen.getByRole("button", { name: /Remove selected/ }));

  await waitFor(() => {
    expect(api.delete).toHaveBeenCalledWith(
      "/mcp/regression/configuration/owners",
      {
        data: {
          items: [{ owner: "Ann Owner", testcase: "acropolis.tests.foo~~~disk" }],
        },
      },
    );
  });
});

test("LST no owner shows dropdown of existing owners and assigns selected", async () => {
  mockAuth.user = { role: "branch_owner", team: "CDP_FT", username: "branch.user" };
  api.get.mockResolvedValue({
    data: {
      entries: [
        { owner: "Ann Owner", testcases: ["acropolis.tests.foo"] },
        { owner: "Bob Owner", testcases: ["acropolis.tests.bar"] },
      ],
      testcase_count: 2,
      sourcegraph_rev: "",
      lst_root: "test_sets/milestones/7.7/CDP",
      branches: [],
      imported_from_csv: true,
      csv_present: false,
    },
  });
  api.post.mockImplementation((url, body) => {
    if (String(url).includes("/compare")) {
      return Promise.resolve({
        data: {
          sourcegraph_rev: body.branch,
          lst_root: "test_sets/milestones/7.7/CDP",
          files_scanned: 1,
          file_errors: [],
          matched: [],
          in_lst_no_owner: ["rdma-foo", "nike-bar", "other.test"],
          in_owner_list_not_in_lst: [],
          counts: { matched: 0, in_lst_no_owner: 3, in_owner_list_not_in_lst: 0 },
        },
      });
    }
    return Promise.resolve({ data: { parsed_count: 1, added: 1, moved: 0 } });
  });
  render(<Configuration />);
  fireEvent.change(await screen.findByLabelText("Branch"), { target: { value: "master" } });
  fireEvent.click(screen.getByRole("button", { name: "Compare with LST" }));
  await screen.findByText(/Compared with master/);
  fireEvent.click(screen.getByRole("button", { name: /In LST, no owner/ }));
  const select = await screen.findByLabelText("Owner for selected testcases");
  expect(select.tagName).toBe("SELECT");
  expect(screen.getByRole("option", { name: "Ann Owner" })).toBeInTheDocument();
  expect(screen.getByRole("option", { name: "Bob Owner" })).toBeInTheDocument();
  const check = await screen.findByRole("checkbox", { name: "rdma-foo" });
  fireEvent.click(check);
  expect(screen.getByRole("button", { name: "Assign owner" })).toBeDisabled();
  fireEvent.change(select, { target: { value: "Bob Owner" } });
  expect(screen.getByRole("button", { name: "Assign owner" })).toBeEnabled();
  fireEvent.click(screen.getByRole("button", { name: "Assign owner" }));
  await waitFor(() => {
    expect(api.post).toHaveBeenCalledWith(
      "/mcp/regression/configuration/owners",
      { owner: "Bob Owner", testcases_text: "rdma-foo" },
    );
  });
});

test("pipe-separated filter shows union for LST no owner", async () => {
  mockAuth.user = { role: "branch_owner", team: "CDP_FT", username: "branch.user" };
  api.get.mockResolvedValue({
    data: {
      entries: [{ owner: "Ann Owner", testcases: ["x"] }],
      testcase_count: 1,
      sourcegraph_rev: "",
      lst_root: "test_sets/milestones/7.7/CDP",
      branches: [],
      imported_from_csv: true,
      csv_present: false,
    },
  });
  api.post.mockImplementation((url, body) => {
    if (String(url).includes("/compare")) {
      return Promise.resolve({
        data: {
          sourcegraph_rev: body.branch,
          lst_root: "test_sets/milestones/7.7/CDP",
          files_scanned: 1,
          file_errors: [],
          matched: [],
          in_lst_no_owner: [
            "rdma/compute-storage-test",
            "nike/chakrdb-test",
            "NVMe-TCP/hawk_armor-test",
            "unrelated-test",
          ],
          in_owner_list_not_in_lst: [],
          counts: { matched: 0, in_lst_no_owner: 4, in_owner_list_not_in_lst: 0 },
        },
      });
    }
    return Promise.resolve({ data: {} });
  });
  render(<Configuration />);
  fireEvent.change(await screen.findByLabelText("Branch"), { target: { value: "master" } });
  fireEvent.click(screen.getByRole("button", { name: "Compare with LST" }));
  await screen.findByText(/Compared with master/);
  fireEvent.click(screen.getByRole("button", { name: /In LST, no owner/ }));
  expect(await screen.findByRole("checkbox", { name: "rdma/compute-storage-test" })).toBeInTheDocument();
  const filter = screen.getByLabelText("Filter testcases");
  expect(filter.placeholder).toMatch(/\|/);
  fireEvent.change(filter, { target: { value: "rdma|nike|NVMe-TCP" } });
  expect(screen.getByRole("checkbox", { name: "rdma/compute-storage-test" })).toBeInTheDocument();
  expect(screen.getByRole("checkbox", { name: "nike/chakrdb-test" })).toBeInTheDocument();
  expect(screen.getByRole("checkbox", { name: "NVMe-TCP/hawk_armor-test" })).toBeInTheDocument();
  expect(screen.queryByRole("checkbox", { name: "unrelated-test" })).not.toBeInTheDocument();
  fireEvent.change(filter, { target: { value: "rdma|  |nike||" } });
  expect(screen.getByRole("checkbox", { name: "rdma/compute-storage-test" })).toBeInTheDocument();
  expect(screen.getByRole("checkbox", { name: "nike/chakrdb-test" })).toBeInTheDocument();
  fireEvent.change(filter, { target: { value: "RDMA" } });
  expect(screen.getByRole("checkbox", { name: "rdma/compute-storage-test" })).toBeInTheDocument();
  fireEvent.change(filter, { target: { value: "zzz|unrelated" } });
  expect(screen.queryByRole("checkbox", { name: "rdma/compute-storage-test" })).not.toBeInTheDocument();
  expect(screen.getByRole("checkbox", { name: "unrelated-test" })).toBeInTheDocument();
});
