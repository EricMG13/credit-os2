import { render, screen } from "@testing-library/react";
import { App } from "./App";
import type { Route, RouteTable, SliceResult } from "./pages/route-table";
import { useSource } from "./pages/source";

const OK_DATA = { schema: "credit-os-data/1", issuers: [] } as const;
const okResult = { kind: "ok", data: OK_DATA } as const;

function stub(path: string, text: string, extra: Partial<Route> = {}): Route {
  return {
    path,
    title: `T ${text}`,
    render: (params) => <p>{`${text} ${JSON.stringify(params)}`}</p>,
    ...extra,
  };
}

function tableOf(routes: Route[], invalid: string[] = []): RouteTable {
  const reader = (key: string) => (): SliceResult<unknown> =>
    invalid.includes(key) ? { kind: "invalid", reason: `bad ${key}` } : { kind: "absent" };
  return {
    routes,
    readers: {
      library: reader("library"),
      model: reader("model"),
      run: reader("run"),
    },
  };
}

// The placeholder library is App's answer when no group declares a home, so its tests run on a
// table with none.
const NO_HOMES = tableOf([]);

describe("App", () => {
  afterEach(() => {
    window.location.hash = "";
  });

  it("shows the component kit at #/kit, whatever the library data", () => {
    window.location.hash = "#/kit";
    render(<App result={{ kind: "missing" }} />);
    expect(screen.getByRole("heading", { level: 1, name: "Component kit" })).toBeInTheDocument();
    expect(screen.queryByText("Library data is missing")).toBeNull();
  });

  it("offers the component kit by its address only: no rail item, none marked current", () => {
    window.location.hash = "#/kit";
    render(<App result={{ kind: "missing" }} />);
    expect(screen.queryByRole("link", { name: "Kit" })).toBeNull();
    expect(screen.queryAllByRole("link", { current: "page" })).toHaveLength(0);
  });

  it("says Page not found for an unknown hash, inside the shell", () => {
    window.location.hash = "#/nowhere";
    render(<App result={{ kind: "missing" }} />);
    expect(screen.getByText("Page not found")).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Areas" })).toBeInTheDocument();
    expect(screen.queryByText("Library data is missing")).toBeNull();
  });

  it.each(["#/signal", "#/signal/", "#/signal/main/feed/for-you"])(
    "says Page not found for retired static Signal address %s",
    (hash) => {
      window.location.hash = hash;
      render(<App result={okResult} />);
      expect(screen.getByRole("heading", { level: 1, name: "Page not found" })).toBeInTheDocument();
      expect(screen.queryByRole("link", { name: "Signal" })).toBeNull();
    },
  );

  it.each(["/", ""])("shows the library at hash %j", (hash) => {
    window.location.hash = `#${hash}`;
    render(<App result={{ kind: "missing" }} table={NO_HOMES} />);
    expect(screen.getByRole("heading", { level: 1, name: "Library" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Library" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByText("Library data is missing")).toBeInTheDocument();
  });

  it.each([
    "constructor",
    "__proto__",
    "toString",
    "hasOwnProperty",
    "/constructor",
    "/__proto__",
    "/toString",
  ])("says Page not found for #%s instead of crashing", (name) => {
    window.location.hash = `#${name}`;
    render(<App result={{ kind: "ok", data: { schema: "credit-os-data/1", issuers: [] } }} />);
    expect(screen.getByText("Page not found")).toBeInTheDocument();
  });

  it("says so when there are no runs", () => {
    render(
      <App
        result={{ kind: "ok", data: { schema: "credit-os-data/1", issuers: [] } }}
        table={NO_HOMES}
      />,
    );
    expect(screen.getByText("No runs yet")).toBeInTheDocument();
  });

  it("names each issuer", () => {
    render(
      <App
        result={{
          kind: "ok",
          data: { schema: "credit-os-data/1", issuers: [{ id: "tdg", name: "TransDigm" }] },
        }}
        table={NO_HOMES}
      />,
    );
    expect(screen.getByRole("heading", { name: "TransDigm" })).toBeInTheDocument();
  });

  it("says when the data file is missing", () => {
    render(<App result={{ kind: "missing" }} table={NO_HOMES} />);
    expect(screen.getByText("Library data is missing")).toBeInTheDocument();
  });

  it("says when the data is from a newer version", () => {
    render(<App result={{ kind: "newer", schema: "credit-os-data/2" }} table={NO_HOMES} />);
    expect(screen.getByRole("main").textContent).toBe(
      "LibraryThis library was written by a newer version",
    );
  });
});

describe("App bare group addresses", () => {
  const run = stub("/run/:space/feed/:tab", "RUN", { home: "/run/main/feed/for-you" });
  const table = tableOf([run, stub("/model/x", "MODEL")]);

  it.each(["#/run", "#/run/"])("draws the home route at %s and marks the rail", (hash) => {
    window.location.hash = hash;
    render(<App result={okResult} table={table} />);
    expect(screen.getByText('RUN {"space":"main","tab":"for-you"}')).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Run" })).toHaveAttribute("aria-current", "page");
    expect(window.location.hash).toBe(hash);
  });

  it("reads the slice of a bare address as the home route's group, so invalid shows", () => {
    window.location.hash = "#/run";
    render(<App result={okResult} table={tableOf([run], ["run"])} />);
    expect(screen.getByText("bad run")).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1, name: "T RUN" })).toBeInTheDocument();
  });

  it.each(["#", "#/", "#/library", "#/library/"])("draws the library home at %j", (hash) => {
    window.location.hash = hash;
    const lib = stub("/library/:issuer/overview", "LIB", { home: "/library/tdg/overview" });
    render(<App result={okResult} table={tableOf([lib])} />);
    expect(screen.getByText('LIB {"issuer":"tdg"}')).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Library" })).toHaveAttribute("aria-current", "page");
    expect(screen.queryByText("No runs yet")).toBeNull();
  });

  it("keeps the placeholder library when the library declares no home", () => {
    window.location.hash = "#/";
    render(<App result={okResult} table={tableOf([])} />);
    expect(screen.getByText("No runs yet")).toBeInTheDocument();
  });

  it("does not treat #/library as a page when the library has no home", () => {
    window.location.hash = "#/library";
    render(<App result={okResult} table={tableOf([])} />);
    expect(screen.getByText("Page not found")).toBeInTheDocument();
  });

  it.each(["#xlibrary", "#-library", "#?library", "#xlibrary/", "#library", "#xmodel"])(
    "%s is not a bare group address: Page not found",
    (hash) => {
      window.location.hash = hash;
      const lib = stub("/library/home", "LIB", { home: "/library/home" });
      render(<App result={okResult} table={tableOf([lib])} />);
      expect(screen.queryByText("LIB {}")).toBeNull();
      expect(screen.getByText("Page not found")).toBeInTheDocument();
    },
  );

  describe.each([
    ["missing", { kind: "missing" } as const, "Library data is missing"],
    [
      "newer",
      { kind: "newer", schema: "credit-os-data/2" } as const,
      "This library was written by a newer version",
    ],
  ])("data %s", (_, result, message) => {
    it.each([
      ["#/run", "Run"],
      ["#/", "Library"],
      ["#/library", "Library"],
    ])("bare %s says so under the home route's title, group %s current", (hash, rail) => {
      window.location.hash = hash;
      const routes = [
        stub("/run/main", "RUN", { home: "/run/main", title: "Run home" }),
        stub("/library/home", "LIB", { home: "/library/home", title: "Library home" }),
      ];
      render(<App result={result} table={tableOf(routes)} />);
      const title = rail === "Run" ? "Run home" : "Library home";
      expect(screen.getByRole("heading", { level: 1, name: title })).toBeInTheDocument();
      expect(screen.getByText(message)).toBeInTheDocument();
      expect(screen.queryByText("RUN {}")).toBeNull();
      expect(screen.getAllByRole("link", { current: "page" })).toHaveLength(1);
      expect(screen.getByRole("link", { name: rail })).toHaveAttribute("aria-current", "page");
    });
  });

  it("uses the first route that has a home", () => {
    window.location.hash = "#/run";
    const routes = [
      stub("/run/a", "NOHOME"),
      stub("/run/b", "FIRST", { home: "/run/b" }),
      stub("/run/c", "SECOND", { home: "/run/c" }),
    ];
    render(<App result={okResult} table={tableOf(routes)} />);
    expect(screen.getByText("FIRST {}")).toBeInTheDocument();
  });
});

describe("App bare group addresses under the real route table", () => {
  it.each(["#/model", "#/run"])("%s draws its group's home route, never a placeholder", (hash) => {
    for (const result of [
      okResult,
      { kind: "missing" } as const,
      { kind: "newer", schema: "credit-os-data/2" } as const,
    ]) {
      window.location.hash = hash;
      const { unmount } = render(<App result={result} />);
      expect(screen.queryByText("Not built yet")).toBeNull();
      expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
      unmount();
    }
  });
});

describe("App full-bleed pages", () => {
  const bleed = stub("/run/main", "BLEED", { layout: "bleed" });

  it("draws no h1 from App and no padding on main", () => {
    window.location.hash = "#/run/main";
    render(<App result={okResult} table={tableOf([bleed])} />);
    expect(screen.getByText("BLEED {}")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { level: 1 })).toBeNull();
    expect(screen.getAllByRole("main")).toHaveLength(1);
    expect(screen.getByRole("main").className).not.toMatch(/(^|\s)p-\d/);
  });

  it("keeps the padded layout and title for an invalid slice", () => {
    window.location.hash = "#/run/main";
    render(<App result={okResult} table={tableOf([bleed], ["run"])} />);
    expect(screen.getByRole("heading", { level: 1, name: "T BLEED" })).toBeInTheDocument();
    expect(screen.getByText("bad run")).toBeInTheDocument();
    expect(screen.getByRole("main").className).toMatch(/\bp-8\b/);
  });

  it("keeps a bleed route inside SourceContext", () => {
    function ReadsSource() {
      return <p>{`issuers: ${String(useSource().issuers.length)}`}</p>;
    }
    window.location.hash = "#/run/main";
    const route = { ...bleed, render: () => <ReadsSource /> };
    const data = {
      schema: "credit-os-data/1",
      issuers: [{ id: "tdg", name: "TransDigm" }],
    } as const;
    render(<App result={{ kind: "ok", data }} table={tableOf([route])} />);
    expect(screen.getByText("issuers: 1")).toBeInTheDocument();
  });

  it("leaves a normal route with its title and padding", () => {
    window.location.hash = "#/run/other";
    render(<App result={okResult} table={tableOf([stub("/run/other", "NORMAL")])} />);
    expect(screen.getByRole("heading", { level: 1, name: "T NORMAL" })).toBeInTheDocument();
    expect(screen.getByRole("main").className).toMatch(/\bp-8\b/);
  });
});
