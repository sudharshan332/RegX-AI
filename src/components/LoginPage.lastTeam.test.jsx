import React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import axios from "axios";
import LoginPage from "./LoginPage";
import { LAST_TEAM_KEY } from "../context/AuthContext";

jest.mock("axios");
jest.mock("../context/AuthContext", () => ({
  LAST_TEAM_KEY: "regx_last_team",
  useAuth: () => ({ login: jest.fn() }),
}));

test("login preselects the team stored in the browser", async () => {
  localStorage.setItem(LAST_TEAM_KEY, "CPDB");
  axios.get.mockResolvedValue({
    data: {
      default_team: "CDP_FT",
      teams: [
        { id: "CDP_FT", name: "CDP Functional Testing" },
        { id: "CPDB", name: "CPDB" },
      ],
    },
  });

  render(<LoginPage />);

  await waitFor(() => {
    expect(screen.getByLabelText("Team")).toHaveValue("CPDB");
  });
});
