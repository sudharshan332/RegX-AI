import { parseManualResultIdentity, splitManualTestNames } from "./manualTestResults";

test("splits names on comma, newline, pipe, and space", () => {
  expect(splitManualTestNames("a.b, c.d\ne.f|g.h h.i")).toEqual([
    "a.b",
    "c.d",
    "e.f",
    "g.h",
    "h.i",
  ]);
});

test("drops duplicate names", () => {
  expect(splitManualTestNames("a.b\na.b, a.b")).toEqual(["a.b"]);
});

test("reads PC and AOS service, branch, and package from the target", () => {
  expect(parseManualResultIdentity("PC-ganges-7.7-stable-pc-tar", "PC")).toEqual({
    service: "PC",
    repoBranch: "ganges-7.7-stable-pc",
    packageType: "tar",
  });
  expect(parseManualResultIdentity("AOS-ganges-7.7-stable-tar", "AOS")).toEqual({
    service: "AOS",
    repoBranch: "ganges-7.7-stable",
    packageType: "tar",
  });
});
