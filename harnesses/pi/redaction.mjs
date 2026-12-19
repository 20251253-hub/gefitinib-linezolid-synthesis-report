export function redactText(value, key) {
  if (!key) return value;
  const escaped = JSON.stringify(key).slice(1, -1);
  return value.replaceAll(escaped, "[redacted]").replaceAll(key, "[redacted]");
}

export function redactValue(value, key) {
  if (!key) return value;
  if (typeof value === "string") return value.replaceAll(key, "[redacted]");
  if (Array.isArray(value)) return value.map((entry) => redactValue(entry, key));
  if (value && typeof value === "object") {
    return Object.fromEntries(Object.entries(value).map(([name, entry]) =>
      [name.replaceAll(key, "[redacted]"), redactValue(entry, key)]));
  }
  return value;
}
