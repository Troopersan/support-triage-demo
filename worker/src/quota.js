// Daily limits, as a plain function so they can be tested without Cloudflare.

export const today = (now) => new Date(now).toISOString().slice(0, 10);

/** State for a new day. The random salt makes yesterday's visitor codes useless. */
export function newDay(now) {
  const salt = Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0"));
  return { day: today(now), salt: salt.join(""), total: 0, visitors: {} };
}

/** An IPv6 user usually controls a whole /64, so that is what counts as one visitor. */
export function visitorAddress(ip) {
  if (!ip.includes(":")) return ip;
  const [head, tail] = ip.toLowerCase().split("::");
  const left = head ? head.split(":") : [];
  const right = tail ? tail.split(":") : [];
  const zeros = tail === undefined ? 0 : Math.max(0, 8 - left.length - right.length);
  return [...left, ...Array(zeros).fill("0"), ...right]
    .slice(0, 4).map((group) => group.replace(/^0+(?=.)/, "")).join(":");
}

/** The visitor's address is never stored, only a code made from it and the day's salt. */
export async function visitorCode(ip, salt) {
  const data = new TextEncoder().encode(`${salt}|${visitorAddress(ip)}`);
  const hash = new Uint8Array(await crypto.subtle.digest("SHA-256", data));
  return Array.from(hash.slice(0, 16), (b) => b.toString(16).padStart(2, "0")).join("");
}

/** Counts one message, unless a limit was reached. Changes state only when allowed. */
export function take(state, code, limits) {
  const used = state.visitors[code] ?? 0;
  if (used >= limits.visitor) return { allowed: false, limit: "visitor" };
  if (state.total >= limits.total) return { allowed: false, limit: "total" };
  state.visitors[code] = used + 1;
  state.total += 1;
  return { allowed: true, visitor: code };
}
