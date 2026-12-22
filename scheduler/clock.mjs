export default {
  async scheduled(event, env) {
    // Cron is UTC. Only one of the two morning slots is 08:00 in Kyiv.
    if (event.cron === "0 5,6 * * *") {
      const hour = new Intl.DateTimeFormat("en-GB", {
        timeZone: "Europe/Kyiv", hour: "2-digit", hourCycle: "h23"
      }).format(new Date(event.scheduledTime));
      if (hour !== "08") return;
    }
    const origin = new URL(env.ORIGIN);
    if (origin.protocol !== "https:" || !origin.hostname.endsWith(".up.railway.app") ||
        origin.username || origin.password || origin.port || !env.CLOCK_SECRET) {
      throw new Error("Missing or invalid scheduler configuration");
    }
    const response = await fetch(new URL("/tick", origin), {
      method: "POST",
      headers: { Authorization: "Bearer " + env.CLOCK_SECRET },
      redirect: "error",
      signal: AbortSignal.timeout(25000)
    });
    if (!response.ok) throw new Error("Scheduler rejected " + response.status);
  }
};
