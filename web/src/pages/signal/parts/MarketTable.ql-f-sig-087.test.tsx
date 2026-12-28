// F-SIG-087 / T-SIG-087-H03 (D-SIG-063): a market post's attribution notices are drawn once under
// its table (docs/rulings/2026-12-02-free-market-sources.md D-03). The table is the design
// fixture's "issuers" scene (hand-written sample figures) with three series ids and the `notices`
// list put in, in the shape `signal/market.py` `delivered()` writes. The notice texts are copied
// from that ruling's "Attribution constants".
import { screen, within } from "@testing-library/react";
import fixture from "../../../../test-fixtures/signal-scenes.json";
import { change, page, show, type Json, type Members } from "../test-helpers";

const SCENE = 11;
const MARKET = "Market backdrop: 25 November 2026";
const NOTICES = [
  "SONIA and/or SONIA Compounded Index data licensed under the Open Government Licence v3.0 and copyright the Governor and Company of the Bank of England. The trade marks “Bank of England” and “SONIA” are registered trade marks of the Bank of England.",
  "Source: European Central Bank (ECB Data Portal, data-api.ecb.europa.eu). The changes shown are computed by Signal from the ECB's published values and are not ECB figures.",
  "Copyright, 2023, ICE Data Indices. Reproduction of this data in any form is prohibited except with the prior written permission of ICE Data Indices.",
];
const IDS = ["BOE:IUDSOIA", "ECB:YC/B.U2.EUR.4F.G_N_A.SV_C_YM.SR_10Y", "BAMLH0A0HYM2"];

function withNotices(): unknown {
  const scene = fixture.slice.scenes[SCENE]?.snapshot as unknown as {
    feed: { stories: { market: { rows: Members[] } }[] };
  };
  const market = structuredClone(scene.feed.stories[0]?.market);
  if (market === undefined) throw new Error("the issuers scene starts with the market post");
  IDS.forEach((id, index) => {
    const row = market.rows[index];
    if (row === undefined) throw new Error("the fixture's table holds at least three series");
    row.id = id;
  });
  const delivered = { ...market, notices: NOTICES } as unknown as Json;
  return change(SCENE, ["snapshot", "feed", "stories", 0, "market"], delivered);
}

describe("market notices", () => {
  it("once each", () => {
    show("/signal/issuers/feed/latest", withNotices());
    const heading = page().getByRole("heading", { level: 2, name: MARKET });
    const post = within(heading.closest("article") as HTMLElement);
    const table = post.getByRole("table");
    const drawn = NOTICES.map((notice) =>
      screen
        .queryAllByText(notice)
        .filter(
          (found) =>
            (table.compareDocumentPosition(found) & Node.DOCUMENT_POSITION_FOLLOWING) !== 0 &&
            !table.contains(found),
        ),
    );
    expect(drawn.map((found) => found.length)).toEqual([1, 1, 1]);
    for (const notice of NOTICES) expect(screen.queryAllByText(notice)).toHaveLength(1);
  });
});
