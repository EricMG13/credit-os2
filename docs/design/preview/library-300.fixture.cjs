// Fixture for check-render.cjs --fixture: (url, json) => json.
// A /connected/library reply holding 300 issuers, built from the hand-written rule in the S5
// answer key (K6), not from fixture300.ts. Every other URL is returned unchanged.
const COUNT = 300;
const pad = (n) => String(n).padStart(3, "0");

// A real BICS L2 under each L1 (src/deploy_workflow/bics_sectors.py on design/base).
const L2 = {
  Technology: "Software & Tech Services",
  "Health Care": "Pharmaceuticals & Biotechnology",
  Industrials: "Industrial Products",
  Unclassified: "Unclassified",
};

function sectorOf(n) {
  if (n <= 120) return "Technology";
  if (n <= 210) return "Health Care";
  if (n <= 270) return "Industrials";
  return "Unclassified";
}

// None when n mod 10 = 0; else `${floor(k/10)+1}.${k%10}` with k = n mod 50.
function netLeverage(n) {
  if (n % 10 === 0) return null;
  const k = n % 50;
  return { value: `${Math.floor(k / 10) + 1}.${k % 10}`, unit: "x", period: "FY24" };
}

function library() {
  const real = [];
  const runs = {};
  const issuers = {};
  for (let n = 1; n <= COUNT; n += 1) {
    const folder = `run-${pad(n)}`;
    const issuerKey = `issuer-${pad(n)}`;
    const metrics = {};
    const lev = netLeverage(n);
    if (lev) metrics.net_leverage = lev;
    real.push({
      id: folder,
      name: `Issuer ${pad(n)}`,
      issuer: `Issuer ${pad(n)}`,
      title: "Full credit assessment",
      date: "2025-03-31",
      sector: sectorOf(n),
      period: "FY24",
      metrics,
    });
    runs[folder] = {
      folder,
      issuerKey,
      pathway: "Full credit assessment",
      publicationVerified: true,
    };
    const l1 = sectorOf(n);
    issuers[issuerKey] = { sectorL1: l1, sectorL2: L2[l1] };
  }
  return { catalogue: { real }, workspace: { runs }, rv: { desk: "configured", issuers } };
}

function fixture(url, json) {
  return new URL(url, "http://x").pathname.endsWith("/connected/library") ? library() : json;
}

module.exports = fixture;
module.exports.library = library;
