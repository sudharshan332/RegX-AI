const PACKAGE_TYPES = new Set(["tar", "aws", "rpm", "iso", "ova", "qcow2"]);

/** Split testcase names or tickets on comma, newline, pipe, or whitespace. */
export function splitManualTestNames(value) {
  const chunks = Array.isArray(value) ? value : [value];
  const names = [];
  const seen = new Set();
  chunks.forEach((chunk) => {
    String(chunk || "").split(/[\s,|]+/).forEach((part) => {
      const name = part.trim();
      if (!name || seen.has(name)) return;
      seen.add(name);
      names.push(name);
    });
  });
  return names;
}

/**
 * Service, repo branch, and package type from a milestone target string.
 * PC-ganges-7.7-stable-pc-tar → PC / ganges-7.7-stable-pc / tar
 * AOS-ganges-7.7-stable-tar → AOS / ganges-7.7-stable / tar
 */
export function parseManualResultIdentity(target, targetService) {
  const raw = String(target || "").trim();
  let service = String(targetService || "").trim();
  let rest = raw;
  if (service && raw.startsWith(`${service}-`)) {
    rest = raw.slice(service.length + 1);
  } else if (!service && raw) {
    const splitAt = raw.indexOf("-");
    if (splitAt > 0) {
      service = raw.slice(0, splitAt);
      rest = raw.slice(splitAt + 1);
    }
  }
  if (!rest) return { service, repoBranch: "", packageType: "" };
  const splitAt = rest.lastIndexOf("-");
  if (splitAt > 0) {
    const packageType = rest.slice(splitAt + 1);
    if (PACKAGE_TYPES.has(packageType)) {
      return { service, repoBranch: rest.slice(0, splitAt), packageType };
    }
  }
  return { service, repoBranch: rest, packageType: "" };
}
