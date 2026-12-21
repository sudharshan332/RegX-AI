import {
  ADVANCED_OPTIONS_STORAGE_KEY,
  ADVANCED_OPTIONS_VERSION,
  readAdvancedOptions,
  resolveAdvancedOptions,
} from "./utils/advancedOptions";

test("Bugs summary is on and Triage Count is off when nothing is saved", () => {
  const { options, migrated } = resolveAdvancedOptions(null);
  expect(migrated).toBe(false);
  expect(options.bugsSummary).toBe(true);
  expect(options.triageCount).toBe(false);
  expect(options._version).toBe(ADVANCED_OPTIONS_VERSION);
});

test("an old saved Triage Count default is turned off once", () => {
  const { options, migrated } = resolveAdvancedOptions(JSON.stringify({
    triageCount: true,
    triageAccuracy: true,
  }));
  expect(migrated).toBe(true);
  expect(options.bugsSummary).toBe(true);
  expect(options.triageCount).toBe(false);
  expect(options.triageAccuracy).toBe(true);
  expect(options._version).toBe(ADVANCED_OPTIONS_VERSION);
});

test("a saved Triage Count choice stays on after the preference version is current", () => {
  const { options, migrated } = resolveAdvancedOptions(JSON.stringify({
    _version: ADVANCED_OPTIONS_VERSION,
    bugsSummary: false,
    triageCount: true,
  }));
  expect(migrated).toBe(false);
  expect(options.bugsSummary).toBe(false);
  expect(options.triageCount).toBe(true);
});

test("reading storage writes the migrated choice once and keeps a later opt-in", () => {
  const storage = {
    value: JSON.stringify({ triageCount: true }),
    getItem() { return this.value; },
    setItem(_key, next) { this.value = next; },
  };
  const first = readAdvancedOptions(storage);
  expect(first.triageCount).toBe(false);
  expect(first.bugsSummary).toBe(true);
  expect(storage.value).toContain(`"_version":${ADVANCED_OPTIONS_VERSION}`);

  const saved = JSON.parse(storage.value);
  saved.triageCount = true;
  storage.value = JSON.stringify(saved);
  const second = readAdvancedOptions(storage);
  expect(second.triageCount).toBe(true);
  expect(storage.getItem(ADVANCED_OPTIONS_STORAGE_KEY)).toBe(storage.value);
});
