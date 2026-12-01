// Helpers that read the active client's profile (white-label configuration).

export function categoryOptions(client) {
  return (client?.targeting?.categories || []).map((c) => ({ value: c.key, label: c.label }));
}

export function categoryLabel(client, key) {
  return client?.targeting?.categories?.find((c) => c.key === key)?.label || key || "—";
}

export const EMIRATES = ["Dubai", "Abu Dhabi", "Sharjah", "Ajman", "Umm Al Quwain", "Ras Al Khaimah", "Fujairah"];
