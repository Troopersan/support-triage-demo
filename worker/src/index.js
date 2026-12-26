import { DurableObject } from "cloudflare:workers";
import { handle } from "./handler.js";
import { newDay, take, today, visitorCode } from "./quota.js";

/** One object for the whole demo, so the daily limits are exact and not per location. */
export class Quota extends DurableObject {
  current() {
    const state = this.ctx.storage.kv.get("state");
    return state?.day === today(Date.now()) ? state : null;
  }

  async take(ip) {
    if (!this.current()) {
      const state = newDay(Date.now());
      this.ctx.storage.kv.put("state", state);
      await this.ctx.storage.setAlarm(Date.parse(state.day) + 24 * 60 * 60 * 1000);
    }
    const code = await visitorCode(ip, this.current()?.salt ?? "");
    // No await from here on, so two requests cannot both take the last place.
    const state = this.current();
    if (!state) return { allowed: false, limit: "total" }; // midnight passed in between
    const ticket = take(state, code, {
      visitor: Number(this.env.DAILY_PER_VISITOR),
      total: Number(this.env.DAILY_TOTAL),
    });
    if (ticket.allowed) this.ctx.storage.kv.put("state", state);
    return ticket;
  }

  /** At midnight UTC the day's visitor codes are deleted. */
  alarm() {
    if (!this.current()) this.ctx.storage.kv.delete("state");
  }
}

export default {
  fetch: (request, env) => handle(request, env),
};
