function normalize(value) {
  return value.normalize("NFKC").toLowerCase();
}

export function searchTerms(query) {
  return normalize(query).match(/\S+/g) || [];
}

export function matchesSearch(terms, fields) {
  const text = normalize(fields.join(" "));
  return terms.every((term) => text.includes(term));
}
