export const DEFAULT_NAI_MODEL = 'nemotron3-fp4-uni';

export const NAI_CHAT_MODELS = [
  { id: 'nemotron3-fp4-uni', label: 'nemotron3-fp4-uni' },
  { id: 'Nutanix Enterprise AI/beam-1-501b', label: 'Nutanix Enterprise AI/beam-1-501b' },
  { id: 'Nutanix Enterprise AI/muse-spark-816b', label: 'Nutanix Enterprise AI/muse-spark-816b' },
  { id: 'Nutanix Enterprise AI/ntnx-beam', label: 'Nutanix Enterprise AI/ntnx-beam' },
  { id: 'Nutanix Enterprise AI/ntnx-laguna-s-2-1', label: 'Nutanix Enterprise AI/ntnx-laguna-s-2-1' },
  { id: 'Nutanix Enterprise AI/ntnx-muse-glimmer', label: 'Nutanix Enterprise AI/ntnx-muse-glimmer' },
  { id: 'Nutanix Enterprise AI/ntnx-muse-spark', label: 'Nutanix Enterprise AI/ntnx-muse-spark' },
  { id: 'Nutanix Enterprise AI/ntnx-nemotron3-super', label: 'Nutanix Enterprise AI/ntnx-nemotron3-super' },
];

export function normalizeNaiModel(value) {
  const raw = String(value || '').trim();
  const hit = NAI_CHAT_MODELS.find(
    (item) => item.id === raw || item.id.toLowerCase() === raw.toLowerCase()
  );
  return hit ? hit.id : DEFAULT_NAI_MODEL;
}

export function publishNaiModel(modelId) {
  const next = normalizeNaiModel(modelId);
  try {
    localStorage.setItem('regx_nai_model', next);
    window.dispatchEvent(new CustomEvent('regxNaiModelChanged', { detail: next }));
  } catch (_) {
    /* ignore */
  }
  return next;
}
