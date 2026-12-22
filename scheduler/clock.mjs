export default {
  async scheduled(event, env) {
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
