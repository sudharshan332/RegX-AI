export const ADVANCED_OPTIONS_VERSION = 2;
export const ADVANCED_OPTIONS_STORAGE_KEY = "regressionDashboardAdvancedOptions";

export function defaultAdvancedOptions() {
  return {
    bugsSummary: true,
    triageCount: false,
    triageAccuracy: false,
    qiSummaryReport: false,
    flakyTestInsights: false,
    aiRootCauseSummary: false,
    regressionRiskScore: false,
    bulkIssuesQiImpact: false,
    qiImpactedBulkIssue: false,
    tcmsOverview: false,
    _version: ADVANCED_OPTIONS_VERSION,
  };
}

/** Apply saved Advanced Options. Version 2 turns Triage Count off once; later saves stick. */
export function resolveAdvancedOptions(storedRaw) {
  const defaults = defaultAdvancedOptions();
  if (!storedRaw) return { options: defaults, migrated: false };
  try {
    const parsed = JSON.parse(storedRaw);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      return { options: defaults, migrated: false };
    }
    if (parsed._version !== ADVANCED_OPTIONS_VERSION) {
      return {
        options: {
          ...defaults,
          ...parsed,
          bugsSummary: true,
          triageCount: false,
          _version: ADVANCED_OPTIONS_VERSION,
        },
        migrated: true,
      };
    }
    return { options: { ...defaults, ...parsed }, migrated: false };
  } catch {
    return { options: defaults, migrated: false };
  }
}

export function readAdvancedOptions(storage) {
  const stored = storage.getItem(ADVANCED_OPTIONS_STORAGE_KEY);
  const { options, migrated } = resolveAdvancedOptions(stored);
  if (migrated) {
    storage.setItem(ADVANCED_OPTIONS_STORAGE_KEY, JSON.stringify(options));
  }
  return options;
}
