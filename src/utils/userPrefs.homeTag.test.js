import { pickTeamHomeTag } from "./userPrefs";

test("CPDB home uses its own saved tag and ignores a remembered CDP tag", () => {
  expect(pickTeamHomeTag({
    personalTag: "cdp_master_full_reg",
    legacyTag: "7.6.1_RC",
    addedTags: ["77_RSS_11Nov"],
    defaultTag: null,
    configTag: "",
  })).toBe("77_RSS_11Nov");
});

test("a team with no saved tags does not fall back to the CDP tag", () => {
  expect(pickTeamHomeTag({
    personalTag: "cdp_master_full_reg",
    legacyTag: "7.7_run2_upgrade",
    addedTags: [],
    defaultTag: null,
    configTag: "",
  })).toBeNull();
});

test("CDP home still opens cdp_master_full_reg when that tag is in its catalog", () => {
  expect(pickTeamHomeTag({
    personalTag: "77_RSS_11Nov",
    legacyTag: "",
    addedTags: ["cdp_master_full_reg", "7.6.1_RC"],
    defaultTag: null,
    configTag: "",
  })).toBe("cdp_master_full_reg");
});

test("a remembered tag is kept when this team saved it", () => {
  expect(pickTeamHomeTag({
    personalTag: "7.6.1_RC",
    addedTags: ["cdp_master_full_reg", "7.6.1_RC"],
    defaultTag: null,
  })).toBe("7.6.1_RC");
});
