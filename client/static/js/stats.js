// Live server dashboard. Owner: member 3 (page) - the numbers come from member 4.
// Polls GET /api/stats once a second. The JSON keys are listed in
// docs/PROTOCOL.md section 7.

const output = document.querySelector("#raw");

async function refresh() {
  try {
    const response = await fetch("/api/stats", { cache: "no-store" });
    const stats = await response.json();
    // TODO(M3): replace the raw JSON with readable cards (connections,
    //   messages/s, bytes/s per protocol, online users, avg relay ms),
    //   and maybe a small chart of messages/s over the last minute.
    output.textContent = JSON.stringify(stats, null, 2);
  } catch (error) {
    output.textContent = `Server not reachable: ${error}`;
  }
}

refresh();
setInterval(refresh, 1000);
