// Source logos on the live page: each source's logo is asked of the service once, drawn in the
// source's tile as a same-origin image URL when it comes, and the letters stay whenever it does
// not. The stand-in service answers `GET /signal/api/logos/<id>/image`; the images' bytes are
// three made-up bytes, not a picture.
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { LOGO_BYTES } from "../logo-data";
import { SignalLogosContext, type LogoStore } from "../logos";
import { SourceLogo } from "../parts/SourceLogo";
import { LiveLogos, LOGOS_AT_ONCE } from "./logos";
import { readLogo, TIMEOUT_MS } from "./service";
import { SignalLive } from "./SignalLive";
import {
  content,
  format2With,
  go,
  lookAgain,
  refusal,
  serve,
  showLive,
  type Snapshot,
} from "./test-helpers";

const READ = "GET /signal/api/snapshot?format=2";
const LOGO = "GET /signal/api/logos/";
const PNG_BYTES = new Uint8Array([1, 2, 3]);
const logoImagePath = (id: string, revision = 0) =>
  `/signal/api/logos/${id}/image${revision > 0 ? `?r=${String(revision)}` : ""}`;
const logoImageCall = (id: string, revision = 0) => `GET ${logoImagePath(id, revision)}`;
const imageReply =
  (body: Uint8Array | string = PNG_BYTES, type = "image/png", status = 200) =>
  () =>
    new Response(typeof body === "string" ? body : Uint8Array.from(body), {
      status,
      headers: { "Content-Type": type },
    });
const TOWERS = "Tessaly Telecom agrees the sale of its towers";
const CORVANE = "Corvane Packaging to close two plants as volumes fall";
const FILING = "Tessaly Telecom: 8-K, current report";
const RATINGS = "Northgate Ratings downgrades Halvorsen Marine to B+";

/** The service's source ids in the format-2 sample, by the name each story carries. */
const IDS: Record<string, string> = {
  "Harbour Wire": "1",
  "Regulatory Gazette": "3",
  "Northgate Ratings": "4",
  "The Meridian Post": "5",
  "Tessaly Telecom filings (SEC)": "7",
  "Market backdrop (FRED)": "9",
};
/** The sample as the service will deliver it once it holds logos: every story's source named by id, those in `have` with a logo. */
const withLogos =
  (have: string[]) =>
  (snapshot: Snapshot): void => {
    for (const story of snapshot.feed.stories) {
      const id = IDS[story.source.name];
      if (id === undefined) throw new Error(`no id for ${story.source.name}`);
      story.source = { ...story.source, id, logo: have.includes(id) };
    }
    for (const source of snapshot.settings.sources) source.logo = have.includes(source.id);
  };

const title = (name: string) => screen.findByRole("heading", { level: 1, name });
const card = (headline: string) =>
  content().getByRole("heading", { level: 2, name: headline }).closest("article") as HTMLElement;
const tile = (headline: string) =>
  card(headline).querySelector("[aria-hidden='true']") as HTMLElement;
const images = () => Array.from(document.querySelectorAll("img"));
const logoCalls = (calls: string[]) => calls.filter((call) => call.startsWith(LOGO));
const settle = () => act(() => new Promise((resolve) => setTimeout(resolve, 0)));
async function retryViaFeedAlert(service: ReturnType<typeof serve>) {
  service.replies.set(READ, () => Promise.reject(new TypeError("Failed to fetch")));
  await lookAgain();
  const alert = within(content().getByRole("alert"));
  service.replies.delete(READ);
  fireEvent.click(alert.getByRole("button", { name: "Retry" }));
}

describe("a source with no logo", () => {
  it("asks only for the one logo the sample says the service holds", async () => {
    // The sample's store holds a logo for source 1 (Harbour Wire) and for no other.
    const service = serve(format2With());
    service.replies.set(logoImageCall("1"), imageReply());
    showLive("#/signal/main/feed/latest");
    await title("Latest");
    await waitFor(() => {
      expect(tile(TOWERS).querySelector("img")).toHaveAttribute("src", logoImagePath("1"));
    });
    expect(tile(FILING)).toHaveTextContent("TT");
    expect(service.signalCalls()).toEqual([READ, logoImageCall("1")]);
  });

  it("draws letters only and asks for nothing where a snapshot says nothing of logos", async () => {
    const service = serve(
      format2With((snapshot) => {
        for (const story of snapshot.feed.stories) {
          Reflect.deleteProperty(story.source, "id");
          Reflect.deleteProperty(story.source, "logo");
          if (story.alsoIn !== null) Reflect.deleteProperty(story.alsoIn, "sources");
        }
        for (const source of snapshot.settings.sources) Reflect.deleteProperty(source, "logo");
      }),
    );
    showLive("#/signal/main/feed/latest");
    await title("Latest");
    await settle();
    expect(tile(TOWERS)).toHaveTextContent("HW");
    expect(images()).toEqual([]);
    expect(service.signalCalls()).toEqual([READ]);
  });

  it("draws its letters and asks for nothing where the service says it holds none", async () => {
    const service = serve(format2With(withLogos([])));
    showLive("#/signal/main/feed/latest");
    await title("Latest");
    await settle();
    expect(tile(TOWERS)).toHaveTextContent("HW");
    expect(images()).toEqual([]);
    expect(logoCalls(service.calls)).toEqual([]);
  });

  it("asks for nothing for a source said to have a logo and given no id", async () => {
    const service = serve(
      format2With((snapshot) => {
        for (const story of snapshot.feed.stories)
          Object.assign(story.source, { id: null, logo: true });
      }),
    );
    showLive("#/signal/main/feed/latest");
    await title("Latest");
    await settle();
    expect(logoCalls(service.calls)).toEqual([]);
    expect(images()).toEqual([]);
  });
});

describe("a source with a logo", () => {
  it("draws the letters until the logo comes, then the image in the same tile", async () => {
    const service = serve(format2With(withLogos(["1"])));
    let answer: (reply: Response) => void = () => undefined;
    service.replies.set(
      logoImageCall("1"),
      () =>
        new Promise<Response>((resolve) => {
          answer = resolve;
        }),
    );
    showLive("#/signal/main/feed/latest");
    await title("Latest");
    await waitFor(() => {
      expect(logoCalls(service.calls)).toEqual([logoImageCall("1")]);
    });
    // Waiting: the page is drawn whole, with the letters.
    expect(tile(TOWERS)).toHaveTextContent("HW");
    const before = tile(TOWERS).className;
    await act(async () => {
      answer(imageReply()());
      await new Promise((resolve) => setTimeout(resolve, 0));
    });
    const image = tile(TOWERS).querySelector("img");
    expect(image).toHaveAttribute("src", logoImagePath("1"));
    expect(image).toHaveAttribute("alt", "");
    expect(tile(TOWERS)).not.toHaveTextContent("HW");
    expect(tile(TOWERS).className).toBe(before);
    // Every story of that source has it, and no other source's tile changed.
    expect(tile(CORVANE).querySelector("img")).toHaveAttribute("src", logoImagePath("1"));
    expect(tile(FILING)).toHaveTextContent("TT");
    expect(images().map((one) => one.getAttribute("src"))).toEqual(
      images().map(() => logoImagePath("1")),
    );
    expect(images().every((one) => !(one.getAttribute("src") ?? "").startsWith("data:"))).toBe(
      true,
    );
  });

  it("is asked for once, however often the snapshot is read again and wherever the page goes", async () => {
    const service = serve(format2With(withLogos(["1", "7"])));
    service.replies.set(logoImageCall("1"), imageReply());
    service.replies.set(logoImageCall("7"), refusal(404, "no logo for this source"));
    showLive("#/signal/main/feed/latest");
    await title("Latest");
    await waitFor(() => {
      expect(tile(TOWERS).querySelector("img")).not.toBeNull();
    });
    await lookAgain();
    await lookAgain();
    await go("#/signal/main/issuer/1");
    await title("Tessaly Telecom");
    await go("#/signal/main/settings/sources");
    await title("Settings");
    await go("#/signal/main/feed/latest");
    await title("Latest");
    await lookAgain();
    expect(service.reads()).toBeGreaterThan(3);
    // One request each: the logo that came, and the one the service does not hold.
    expect(logoCalls(service.calls).sort()).toEqual([logoImageCall("1"), logoImageCall("7")]);
    expect(tile(TOWERS).querySelector("img")).toHaveAttribute("src", logoImagePath("1"));
    expect(tile(FILING)).toHaveTextContent("TT");
  });

  it.each<[string, (init: RequestInit | undefined) => Response | Promise<Response>]>([
    ["the service holds none (404)", refusal(404, "no logo for this source")],
    ["the service fails (500)", refusal(500, "the service failed; see its log")],
    ["the request fails", () => Promise.reject(new TypeError("Failed to fetch"))],
    ["the type is an SVG", imageReply(PNG_BYTES, "image/svg+xml")],
    ["the type is a page", imageReply("<html>", "text/html")],
    ["there is no type", () => new Response(Uint8Array.from(PNG_BYTES), { status: 200 })],
    ["the body is empty", imageReply(new Uint8Array(0), "image/png")],
    ["the image is over 32 KiB", imageReply(new Uint8Array(LOGO_BYTES + 1), "image/png")],
    [
      "Content-Length is non-numeric",
      () =>
        new Response(Uint8Array.from(PNG_BYTES), {
          status: 200,
          headers: { "Content-Type": "image/png", "Content-Length": "abc" },
        }),
    ],
    [
      "Content-Length is zero",
      () =>
        new Response(Uint8Array.from(PNG_BYTES), {
          status: 200,
          headers: { "Content-Type": "image/png", "Content-Length": "0" },
        }),
    ],
    [
      "Content-Length is over 32 KiB",
      () =>
        new Response(Uint8Array.from(PNG_BYTES), {
          status: 200,
          headers: { "Content-Type": "image/png", "Content-Length": String(LOGO_BYTES + 1) },
        }),
    ],
  ])("keeps the letters when %s, and does not ask again on snapshot re-read", async (_, reply) => {
    const service = serve(format2With(withLogos(["1"])));
    service.replies.set(logoImageCall("1"), reply);
    showLive("#/signal/main/feed/latest");
    await title("Latest");
    await waitFor(() => {
      expect(logoCalls(service.calls)).toEqual([logoImageCall("1")]);
    });
    await settle();
    await lookAgain();
    await settle();
    expect(tile(TOWERS)).toHaveTextContent("HW");
    expect(images()).toEqual([]);
    expect(logoCalls(service.calls)).toEqual([logoImageCall("1")]);
    // The feed itself is untouched: no alert, the stories as they were.
    expect(content().queryByRole("alert")).toBeNull();
  });

  it("goes back to the letters when the image itself cannot be drawn", async () => {
    const service = serve(format2With(withLogos(["1"])));
    service.replies.set(logoImageCall("1"), imageReply());
    showLive("#/signal/main/feed/latest");
    await title("Latest");
    await waitFor(() => {
      expect(tile(TOWERS).querySelector("img")).not.toBeNull();
    });
    fireEvent.error(tile(TOWERS).querySelector("img") as HTMLImageElement);
    expect(tile(TOWERS).querySelector("img")).toBeNull();
    expect(tile(TOWERS)).toHaveTextContent("HW");
    // What the browser cannot draw once it cannot draw again: every tile of that source has its
    // letters, none tries the image, and the service is not asked a second time on re-read.
    expect(tile(CORVANE).querySelector("img")).toBeNull();
    expect(tile(CORVANE)).toHaveTextContent("HW");
    await lookAgain();
    expect(images()).toEqual([]);
    expect(logoCalls(service.calls)).toEqual([logoImageCall("1")]);
  });

  it("is drawn in the Sources table and in a thread's story too, from the one request", async () => {
    const service = serve(format2With(withLogos(["1", "4"])));
    service.replies.set(logoImageCall("1"), imageReply(PNG_BYTES, "image/png"));
    service.replies.set(logoImageCall("4"), imageReply(PNG_BYTES, "image/x-icon"));
    showLive("#/signal/main/settings/sources");
    await title("Settings");
    const tileOf = (name: string) =>
      content().getByText(name, { selector: "b" }).previousElementSibling as HTMLElement;
    await waitFor(() => {
      expect(tileOf("Harbour Wire").querySelector("img")).toHaveAttribute(
        "src",
        logoImagePath("1"),
      );
    });
    expect(tileOf("Northgate Ratings").querySelector("img")).toHaveAttribute(
      "src",
      logoImagePath("4"),
    );
    expect(tileOf("Regulatory Gazette").querySelector("img")).toBeNull();
    expect(tileOf("Regulatory Gazette").querySelector("svg")).not.toBeNull();
    await go("#/signal/main/group/1/thread/1");
    const panel = await screen.findByRole("dialog", { name: "Thread" });
    await waitFor(() => {
      expect(panel.querySelector("article img")).toHaveAttribute("src", logoImagePath("1"));
    });
    expect(logoCalls(service.calls).sort()).toEqual([logoImageCall("1"), logoImageCall("4")]);
  });

  it("never gives an image an address that is not a same-origin logo path, whatever the service sends", async () => {
    const service = serve(format2With(withLogos(["1", "3", "4", "5", "7", "9"])));
    service.replies.set(logoImageCall("1"), imageReply(PNG_BYTES, "image/png; charset=utf-8"));
    service.replies.set(logoImageCall("3"), () =>
      Response.json({ type: "image/png", data: "YWJj", url: "https://evil.example/logo.png" }),
    );
    service.replies.set(logoImageCall("4"), imageReply(PNG_BYTES, "image/svg+xml"));
    service.replies.set(logoImageCall("5"), () => Response.json("https://evil.example/logo.png"));
    service.replies.set(logoImageCall("7"), imageReply("<svg onload=x>", "text/html"));
    service.replies.set(logoImageCall("9"), imageReply(PNG_BYTES, "application/octet-stream"));
    showLive("#/signal/main/feed/latest");
    await title("Latest");
    await waitFor(() => {
      expect(logoCalls(service.calls)).toHaveLength(6);
    });
    await settle();
    const sources = images().map((image) => image.getAttribute("src") ?? "");
    expect(sources.length).toBeGreaterThan(0);
    expect(sources.filter((src) => !src.startsWith("/signal/api/logos/"))).toEqual([]);
    expect(new Set(sources)).toEqual(new Set([logoImagePath("1")]));
    expect(document.body.innerHTML).not.toContain("evil.example");
  });

  it("recovers transient 401/500 failures via Retry without refetching already-loaded logos", async () => {
    const service = serve(format2With(withLogos(["1", "4"])));
    service.replies.set(logoImageCall("1"), imageReply());
    service.replies.set(logoImageCall("4"), refusal(401, "sign in again"));
    showLive("#/signal/main/feed/latest");
    await title("Latest");
    await waitFor(() => {
      expect(tile(TOWERS).querySelector("img")).toHaveAttribute("src", logoImagePath("1"));
    });
    await settle();
    expect(tile(RATINGS)).toHaveTextContent("NR");
    expect(tile(RATINGS).querySelector("img")).toBeNull();

    // Flip source 4 to succeed on revision 1, trigger a snapshot failure so Retry calls actions.refresh().
    service.replies.set(logoImageCall("4", 1), imageReply());
    await retryViaFeedAlert(service);

    await waitFor(() => {
      expect(tile(RATINGS).querySelector("img")).toHaveAttribute("src", logoImagePath("4", 1));
    });
    expect(tile(TOWERS).querySelector("img")).toHaveAttribute("src", logoImagePath("1"));
    expect(logoCalls(service.calls)).toEqual([
      logoImageCall("1"),
      logoImageCall("4"),
      logoImageCall("4", 1),
    ]);
  });

  it("recovers transient and loaded logos when profileRevision changes", async () => {
    const service = serve(format2With(withLogos(["1", "4"])));
    service.replies.set(logoImageCall("1"), imageReply());
    service.replies.set(logoImageCall("4"), refusal(500, "temporary error"));
    window.location.hash = "#/signal/main/feed/latest";
    const view = render(<SignalLive profileRevision={0} />);
    await title("Latest");
    await waitFor(() => {
      expect(tile(TOWERS).querySelector("img")).toHaveAttribute("src", logoImagePath("1"));
    });
    await settle();
    expect(tile(RATINGS)).toHaveTextContent("NR");

    service.replies.set(logoImageCall("1", 1), imageReply());
    service.replies.set(logoImageCall("4", 1), imageReply());
    view.rerender(<SignalLive profileRevision={1} />);

    await waitFor(() => {
      expect(tile(TOWERS).querySelector("img")).toHaveAttribute("src", logoImagePath("1", 1));
      expect(tile(RATINGS).querySelector("img")).toHaveAttribute("src", logoImagePath("4", 1));
    });
  });

  it("recovers an <img onError> broken tile after Retry and profileRevision reset", async () => {
    const service = serve(format2With(withLogos(["1"])));
    service.replies.set(logoImageCall("1"), imageReply());
    service.replies.set(logoImageCall("1", 1), imageReply());
    service.replies.set(logoImageCall("1", 2), imageReply());
    window.location.hash = "#/signal/main/feed/latest";
    const view = render(<SignalLive profileRevision={0} />);
    await title("Latest");
    await waitFor(() => {
      expect(tile(TOWERS).querySelector("img")).toHaveAttribute("src", logoImagePath("1"));
    });
    fireEvent.error(tile(TOWERS).querySelector("img") as HTMLImageElement);
    expect(tile(TOWERS).querySelector("img")).toBeNull();
    expect(tile(TOWERS)).toHaveTextContent("HW");

    // Retry recovers the broken tile on revision 1.
    await retryViaFeedAlert(service);
    await waitFor(() => {
      expect(tile(TOWERS).querySelector("img")).toHaveAttribute("src", logoImagePath("1", 1));
    });

    // Break again and recover via profileRevision reset on revision 2.
    fireEvent.error(tile(TOWERS).querySelector("img") as HTMLImageElement);
    expect(tile(TOWERS).querySelector("img")).toBeNull();
    view.rerender(<SignalLive profileRevision={1} />);
    await waitFor(() => {
      expect(tile(TOWERS).querySelector("img")).toHaveAttribute("src", logoImagePath("1", 2));
    });
  });

  it("clears SourceLogo broken latch when url transitions through null back to the same URL", () => {
    let url: string | null = "/signal/api/logos/1/image";
    const listeners = new Set<() => void>();
    const store: LogoStore = {
      read: () => url,
      want: () => undefined,
      subscribe: (_id, listener) => {
        listeners.add(listener);
        return () => {
          listeners.delete(listener);
        };
      },
      broken: () => {
        url = null;
        for (const listener of listeners) listener();
      },
    };
    render(
      <SignalLogosContext value={store}>
        <SourceLogo source={{ id: "1", logo: true }} inset="p-1">
          <span>HW</span>
        </SourceLogo>
      </SignalLogosContext>,
    );
    fireEvent.error(screen.getByRole("presentation", { hidden: true }));
    expect(screen.queryByRole("presentation", { hidden: true })).toBeNull();
    expect(screen.getByText("HW")).toBeInTheDocument();

    act(() => {
      url = "/signal/api/logos/1/image";
      for (const listener of listeners) listener();
    });
    expect(screen.getByRole("presentation", { hidden: true })).toHaveAttribute(
      "src",
      "/signal/api/logos/1/image",
    );
  });

  it("clears SourceLogo broken latch when url transitions directly to a new revision URL without null", () => {
    let url: string | null = "/signal/api/logos/1/image";
    const listeners = new Set<() => void>();
    const store: LogoStore = {
      read: () => url,
      want: () => undefined,
      subscribe: (_id, listener) => {
        listeners.add(listener);
        return () => {
          listeners.delete(listener);
        };
      },
      broken: () => undefined,
    };
    render(
      <SignalLogosContext value={store}>
        <SourceLogo source={{ id: "1", logo: true }} inset="p-1">
          <span>HW</span>
        </SourceLogo>
      </SignalLogosContext>,
    );
    fireEvent.error(screen.getByRole("presentation", { hidden: true }));
    expect(screen.queryByRole("presentation", { hidden: true })).toBeNull();

    act(() => {
      url = "/signal/api/logos/1/image?r=1";
      for (const listener of listeners) listener();
    });
    expect(screen.getByRole("presentation", { hidden: true })).toHaveAttribute(
      "src",
      "/signal/api/logos/1/image?r=1",
    );

    // Returning to the earlier URL without passing through null must not stay latched as broken.
    act(() => {
      url = "/signal/api/logos/1/image";
      for (const listener of listeners) listener();
    });
    expect(screen.getByRole("presentation", { hidden: true })).toHaveAttribute(
      "src",
      "/signal/api/logos/1/image",
    );
  });
});

describe("the logo store", () => {
  /** A stand-in service whose logo requests wait until answered, recording each request's signal. */
  function waiting(rejectOnAbort = true) {
    const out: {
      id: string;
      path: string;
      signal: AbortSignal;
      answer: (reply: Response) => void;
    }[] = [];
    const fetch = vi.fn((path: string, init?: RequestInit) => {
      const signal = init?.signal ?? new AbortController().signal;
      const match = /^\/signal\/api\/logos\/([^/]+)\/image/.exec(path);
      const id = match?.[1] ?? path;
      return new Promise<Response>((resolve, reject) => {
        out.push({ id, path, signal, answer: resolve });
        if (rejectOnAbort) {
          signal.addEventListener("abort", () => {
            reject(new DOMException("The operation was aborted.", "AbortError"));
          });
        }
      });
    });
    vi.stubGlobal("fetch", fetch);
    return out;
  }
  const turn = () => new Promise((resolve) => setTimeout(resolve, 0));

  it("has at most four requests out at a time, and sends the next as each is answered", async () => {
    const out = waiting();
    const logos = new LiveLogos();
    logos.open();
    for (const id of ["1", "2", "3", "4", "5", "6"]) logos.want(id);
    expect(LOGOS_AT_ONCE).toBe(4);
    expect(out.map((one) => one.id)).toEqual(["1", "2", "3", "4"]);
    out[1]?.answer(imageReply()());
    await turn();
    expect(out.map((one) => one.id)).toEqual(["1", "2", "3", "4", "5"]);
    expect(logos.read("2")).toBe(logoImagePath("2"));
    expect(logos.read("1")).toBeNull();
    out[0]?.answer(Response.json({}, { status: 404 }));
    await turn();
    expect(out.map((one) => one.id)).toEqual(["1", "2", "3", "4", "5", "6"]);
  });

  it("asks once for an id, whoever wants it and whatever came", async () => {
    const out = waiting();
    const logos = new LiveLogos();
    logos.open();
    logos.want("1");
    logos.want("1");
    out[0]?.answer(Response.json({}, { status: 404 }));
    await turn();
    logos.want("1");
    await turn();
    expect(out).toHaveLength(1);
    expect(logos.read("1")).toBeNull();
  });

  it("tells only the tiles of the source whose logo came, and none when there is none", async () => {
    const out = waiting();
    const logos = new LiveLogos();
    logos.open();
    const heard: string[] = [];
    const stop = logos.subscribe("1", () => heard.push("1"));
    logos.subscribe("2", () => heard.push("2"));
    logos.subscribe("3", () => heard.push("3"));
    for (const id of ["1", "2", "3"]) logos.want(id);
    out[1]?.answer(imageReply()());
    out[2]?.answer(imageReply("<html>", "text/html")());
    await turn();
    expect(heard).toEqual(["2"]);
    stop();
    out[0]?.answer(imageReply()());
    await turn();
    expect(heard).toEqual(["2"]);
    expect(logos.read("1")).toBe(logoImagePath("1"));
  });

  it("forgets a logo the browser could not draw, and tells its tiles", async () => {
    const out = waiting();
    const logos = new LiveLogos();
    logos.open();
    let heard = 0;
    logos.subscribe("1", () => {
      heard += 1;
    });
    logos.want("1");
    logos.broken("1");
    expect(heard).toBe(0);
    out[0]?.answer(imageReply()());
    await turn();
    expect([logos.read("1"), heard]).toEqual([logoImagePath("1"), 1]);
    logos.broken("1");
    logos.broken("1");
    expect([logos.read("1"), heard]).toEqual([null, 2]);
    logos.want("1");
    await turn();
    expect(out).toHaveLength(1);
  });

  it("gives up what is out when the page goes, sends nothing more, and asks again when it is back", async () => {
    const out = waiting();
    const logos = new LiveLogos();
    logos.open();
    for (const id of ["1", "2", "3", "4", "5"]) logos.want(id);
    expect(out).toHaveLength(4);
    logos.close();
    await turn();
    expect(out.map((one) => one.signal.aborted)).toEqual([true, true, true, true]);
    logos.want("6");
    await turn();
    expect(out).toHaveLength(4);
    // Given up is not "none": back on the page, what was out or waiting is asked, four at a time
    // (the one that waited first, then those given up), and the rest as those are answered.
    logos.open();
    await turn();
    expect(out.slice(4).map((one) => one.id)).toEqual(["5", "1", "2", "3"]);
    expect(out.slice(4).every((one) => !one.signal.aborted)).toBe(true);
    for (const one of out.slice(4)) one.answer(imageReply()());
    await turn();
    expect(out.slice(8).map((one) => one.id)).toEqual(["4", "6"]);
  });

  it("drains queued and aborted requests without stalling on rapid close() -> open()", async () => {
    const out = waiting();
    const logos = new LiveLogos();
    logos.open();
    for (const id of ["1", "2", "3", "4", "5", "6"]) logos.want(id);
    expect(out).toHaveLength(4);
    // Re-open immediately before the aborted in-flight promises settle.
    logos.close();
    logos.open();
    await turn();
    expect(out.slice(4).map((one) => one.id)).toEqual(["5", "6", "1", "2"]);
    for (const one of out.slice(4)) one.answer(imageReply()());
    await turn();
    expect(out.slice(8).map((one) => one.id)).toEqual(["3", "4"]);
    for (const one of out.slice(8)) one.answer(imageReply()());
    await turn();
    for (const id of ["1", "2", "3", "4", "5", "6"]) {
      expect(logos.read(id)).toBe(logoImagePath(id));
    }
  });

  it("ignores stale pre-reset in-flight responses settling after reset()", async () => {
    const out = waiting(false);
    const logos = new LiveLogos();
    logos.open();
    logos.subscribe("1", () => undefined);
    logos.want("1");
    expect(out.map((one) => one.path)).toEqual([logoImagePath("1")]);

    logos.reset();
    await turn();
    expect(out.map((one) => one.path)).toEqual([logoImagePath("1"), logoImagePath("1", 1)]);

    // Stale pre-reset response settles with 404 after reset: must not poison generation 1.
    out[0]?.answer(Response.json({}, { status: 404 }));
    await turn();
    expect(logos.read("1")).toBeNull();

    // New generation response succeeds.
    out[1]?.answer(imageReply()());
    await turn();
    expect(logos.read("1")).toBe(logoImagePath("1", 1));
  });

  it("classifies timeouts and 408/429 responses as transient without throwing", async () => {
    vi.useFakeTimers();
    const fetch = vi.fn((_path: string, init?: RequestInit) => {
      return new Promise<Response>((_resolve, reject) => {
        init?.signal?.addEventListener("abort", () => {
          reject(new DOMException("The operation was aborted.", "AbortError"));
        });
      });
    });
    vi.stubGlobal("fetch", fetch);
    const pending = readLogo("1", new AbortController().signal);
    await vi.advanceTimersByTimeAsync(TIMEOUT_MS);
    expect(await pending).toEqual({ kind: "transient" });
    vi.useRealTimers();

    for (const status of [408, 429]) {
      vi.stubGlobal(
        "fetch",
        vi.fn(() => Promise.resolve(new Response(null, { status }))),
      );
      expect(await readLogo("1", new AbortController().signal)).toEqual({ kind: "transient" });
    }
  });

  it("handles full-capacity reset() at LOGOS_AT_ONCE whether opened or closed", async () => {
    const ids = ["1", "2", "3", "4", "5"];
    // Case 1: opened === true at full capacity (4 in flight, 1 waiting)
    {
      const out = waiting(false);
      const logos = new LiveLogos();
      logos.open();
      for (const id of ids) {
        logos.subscribe(id, () => undefined);
        logos.want(id);
      }
      expect(out).toHaveLength(LOGOS_AT_ONCE);

      logos.reset();
      await turn();
      // All 4 slots remain occupied by unsettled stale requests; no ?r=1 request starts yet.
      expect(out).toHaveLength(LOGOS_AT_ONCE);

      out[0]?.answer(Response.json({}, { status: 404 }));
      out[1]?.answer(Response.json({ error: "temporary error" }, { status: 500 }));
      out[2]?.answer(imageReply()());
      out[3]?.answer(Response.json({}, { status: 404 }));
      await turn();

      // None of the stale responses poisoned known; 4 of the 5 re-queued listeners start at ?r=1.
      for (const id of ids) expect(logos.read(id)).toBeNull();
      expect(out).toHaveLength(LOGOS_AT_ONCE * 2);
      expect(out.slice(4).map((one) => one.path)).toEqual(
        ids.slice(0, 4).map((id) => logoImagePath(id, 1)),
      );

      out[4]?.answer(imageReply()());
      await turn();
      expect(out).toHaveLength(LOGOS_AT_ONCE * 2 + 1);
      expect(out[8]?.path).toBe(logoImagePath("5", 1));

      for (const one of out.slice(5)) one.answer(imageReply()());
      await turn();
      for (const id of ids) expect(logos.read(id)).toBe(logoImagePath(id, 1));
    }

    // Case 2: opened === false (closed while 4 requests are in flight) before reset()
    {
      const out = waiting(false);
      const logos = new LiveLogos();
      logos.open();
      for (const id of ids) {
        logos.subscribe(id, () => undefined);
        logos.want(id);
      }
      expect(out).toHaveLength(LOGOS_AT_ONCE);

      logos.close();
      logos.reset();
      for (const one of out) one.answer(imageReply()());
      await turn();
      // Nothing starts while closed, and stale responses do not populate known.
      expect(out).toHaveLength(LOGOS_AT_ONCE);
      for (const id of ids) expect(logos.read(id)).toBeNull();

      logos.open();
      await turn();
      expect(out).toHaveLength(LOGOS_AT_ONCE * 2);
      for (const one of out.slice(4)) one.answer(imageReply()());
      await turn();
      expect(out).toHaveLength(LOGOS_AT_ONCE * 2 + 1);
      out[8]?.answer(imageReply()());
      await turn();
      for (const id of ids) expect(logos.read(id)).toBe(logoImagePath(id, 1));
    }
  });

  it("clears the timeout and outer abort listener when readLogo settles or aborts", async () => {
    vi.useFakeTimers();
    const clearSpy = vi.spyOn(globalThis, "clearTimeout");
    try {
      // Fast settle clears timer and removes the exact abort listener.
      {
        const outer = new AbortController();
        const addSpy = vi.spyOn(outer.signal, "addEventListener");
        const removeSpy = vi.spyOn(outer.signal, "removeEventListener");
        vi.stubGlobal(
          "fetch",
          vi.fn(() => Promise.resolve(imageReply()())),
        );
        expect(await readLogo("1", outer.signal)).toEqual({
          kind: "ok",
          url: logoImagePath("1"),
        });
        expect(clearSpy).toHaveBeenCalledTimes(1);
        expect(vi.getTimerCount()).toBe(0);
        expect(addSpy).toHaveBeenCalledTimes(1);
        expect(removeSpy).toHaveBeenCalledTimes(1);
        expect(addSpy.mock.calls[0]?.[0]).toBe("abort");
        expect(removeSpy.mock.calls[0]?.[0]).toBe("abort");
        expect(removeSpy.mock.calls[0]?.[1]).toBe(addSpy.mock.calls[0]?.[1]);
        await vi.advanceTimersByTimeAsync(TIMEOUT_MS);
        expect(vi.getTimerCount()).toBe(0);
      }

      // Outer abort also clears timer and removes the exact abort listener.
      {
        clearSpy.mockClear();
        const outer = new AbortController();
        const addSpy = vi.spyOn(outer.signal, "addEventListener");
        const removeSpy = vi.spyOn(outer.signal, "removeEventListener");
        vi.stubGlobal(
          "fetch",
          vi.fn(
            (_path: string, init?: RequestInit) =>
              new Promise<Response>((_resolve, reject) => {
                init?.signal?.addEventListener("abort", () => {
                  reject(new DOMException("The operation was aborted.", "AbortError"));
                });
              }),
          ),
        );
        const pending = readLogo("1", outer.signal);
        expect(vi.getTimerCount()).toBe(1);
        outer.abort();
        expect(await pending).toEqual({ kind: "aborted" });
        expect(clearSpy).toHaveBeenCalledTimes(1);
        expect(vi.getTimerCount()).toBe(0);
        expect(addSpy).toHaveBeenCalledTimes(1);
        expect(removeSpy).toHaveBeenCalledTimes(1);
        expect(removeSpy.mock.calls[0]?.[1]).toBe(addSpy.mock.calls[0]?.[1]);
      }
    } finally {
      clearSpy.mockRestore();
      vi.useRealTimers();
    }
  });
});

describe("leaving the page", () => {
  it("gives up the logo requests still out", async () => {
    const service = serve(format2With(withLogos(["1"])));
    let signal: AbortSignal | undefined;
    service.replies.set(logoImageCall("1"), (init) => {
      signal = init?.signal ?? undefined;
      return new Promise<Response>(() => undefined);
    });
    const view = showLive("#/signal/main/feed/latest");
    await title("Latest");
    await waitFor(() => {
      expect(signal).toBeDefined();
    });
    expect(signal?.aborted).toBe(false);
    view.unmount();
    expect(signal?.aborted).toBe(true);
  });
});
