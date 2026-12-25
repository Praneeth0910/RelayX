export interface CustomerGrantFragmentLocation {
  hash: string;
  pathname: string;
  search: string;
}

export interface CustomerGrantFragmentOptions {
  location: CustomerGrantFragmentLocation;
  replaceUrl: (url: string) => void;
}

/**
 * Read a single-use grant from a URL fragment and scrub it from browser history
 * before returning it to the caller. URL fragments are not sent in HTTP requests.
 */
export function consumeCustomerGrantFragment({
  location,
  replaceUrl,
}: CustomerGrantFragmentOptions): string | null {
  const raw = location.hash.startsWith("#") ? location.hash.slice(1) : location.hash;
  if (!raw) return null;

  const params = new URLSearchParams(raw);
  const token = (params.get("token") ?? params.get("grant") ?? "").trim();
  if (!token) return null;

  replaceUrl(location.pathname + location.search);
  return token;
}
