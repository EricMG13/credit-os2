// Which branded browsers a live proof drives. CI names one per job in CREDIT_OS_PROOF_BROWSER;
// unset means both, which a release proof requires.
const BROWSERS = ["chrome", "msedge"];

export function proofBrowsers(env = process.env) {
  const name = env.CREDIT_OS_PROOF_BROWSER;
  if (name === undefined) return BROWSERS;
  if (!BROWSERS.includes(name))
    throw new Error(
      `CREDIT_OS_PROOF_BROWSER must be chrome or msedge, not ${JSON.stringify(name)}`,
    );
  return [name];
}
