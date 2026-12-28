import { render, screen } from "@testing-library/react";
import { forwardRef } from "react";
import { Button } from "./button";
import { ButtonUtility } from "./button-utility";

function Icon({ className, "data-icon": slot }: { className?: string; "data-icon"?: string }) {
  return <svg data-testid="icon" data-icon={slot} className={className} />;
}

const WrappedIcon = forwardRef<SVGSVGElement, { className?: string; "data-icon"?: string }>(
  function WrappedIcon({ className, "data-icon": slot }, ref) {
    return <svg ref={ref} data-testid="icon" data-icon={slot} className={className} />;
  },
);

describe("Button", () => {
  it("is a button of type button by default", () => {
    render(<Button>Save</Button>);
    expect(screen.getByRole("button", { name: "Save" })).toHaveAttribute("type", "button");
  });

  it("passes the type through", () => {
    render(<Button type="submit">Send</Button>);
    expect(screen.getByRole("button", { name: "Send" })).toHaveAttribute("type", "submit");
  });

  it("renders a function component icon in each slot", () => {
    render(
      <Button iconLeading={Icon} iconTrailing={Icon}>
        Both
      </Button>,
    );
    expect(screen.getAllByTestId("icon").map((el) => el.getAttribute("data-icon"))).toEqual([
      "leading",
      "trailing",
    ]);
  });

  it("renders a forwardRef icon", () => {
    render(<Button iconLeading={WrappedIcon}>Ref</Button>);
    expect(screen.getByTestId("icon")).toHaveAttribute("data-icon", "leading");
  });

  it("renders an icon element as given", () => {
    render(<Button iconLeading={<svg data-testid="el" />}>Element</Button>);
    expect(screen.getByTestId("el")).toBeInTheDocument();
  });

  it("marks an icon-only button", () => {
    render(<Button iconLeading={Icon} aria-label="Only icon" />);
    expect(screen.getByRole("button", { name: "Only icon" })).toHaveAttribute("data-icon-only");
  });

  it("shows a spinner and refuses presses while loading", () => {
    const onPress = vi.fn();
    const { container } = render(
      <Button isLoading onPress={onPress}>
        Run
      </Button>,
    );
    const button = screen.getByRole("button", { name: "Run" });
    expect(button).toHaveAttribute("data-loading");
    const spinner = container.querySelector('[data-icon="loading"]');
    expect(spinner).toBeInTheDocument();
    expect(spinner?.tagName).toBe("SPAN");
    expect(spinner).toHaveClass("animate-spin");
    const svg = spinner?.querySelector("svg");
    expect(svg).toBeInTheDocument();
    expect(svg).not.toHaveClass("animate-spin");
    expect(spinner?.querySelector("circle")).toBeInTheDocument();
    expect(spinner?.querySelectorAll("circle.animate-spin")).toHaveLength(0);
    button.click();
    expect(onPress).not.toHaveBeenCalled();
  });

  it.each(["link-color", "link-destructive"] as const)(
    "gives the %s button no text padding and the size's underline offset",
    (color) => {
      render(
        <Button color={color} size="sm">
          Open
        </Button>,
      );
      const button = screen.getByRole("button", { name: "Open" });
      expect(button).toHaveClass("*:data-text:underline-offset-3");
      expect(button.querySelector("[data-text]")).not.toHaveClass("px-0.5");
    },
  );

  it("keeps the text padding and no underline offset on a non-link colour", () => {
    render(<Button color="secondary">Open</Button>);
    const button = screen.getByRole("button", { name: "Open" });
    expect(button.querySelector("[data-text]")).toHaveClass("px-0.5");
    expect(button.className).not.toMatch(/underline-offset/);
  });
  describe("with href", () => {
    it("is a link with the label as its name and the given href, target and rel", () => {
      render(
        <Button href="#/library" target="_blank" rel="noreferrer">
          Open the library
        </Button>,
      );
      const link = screen.getByRole("link", { name: "Open the library" });
      expect(link.tagName).toBe("A");
      expect(link).toHaveAttribute("href", "#/library");
      expect(link).toHaveAttribute("target", "_blank");
      expect(link).toHaveAttribute("rel", "noreferrer");
      expect(screen.queryByRole("button")).toBeNull();
    });

    it("keeps the button's size, colour and icon styles", () => {
      render(
        <Button href="#/x" size="lg" color="secondary" iconLeading={Icon}>
          Back
        </Button>,
      );
      const link = screen.getByRole("link", { name: "Back" });
      // G-18: the secondary edge is a before-layer border, no longer a ring.
      expect(link).toHaveClass("text-md", "before:border-border-control", "inline-flex");
      expect(link.querySelector("[data-icon=leading]")).not.toBeNull();
      expect(link.querySelector("[data-text]")).toHaveClass("px-0.5");
    });

    it("is announced disabled and carries no href when disabled", () => {
      render(
        <Button href="#/x" isDisabled>
          Gone
        </Button>,
      );
      const link = screen.getByRole("link", { name: "Gone" });
      expect(link).toHaveAttribute("aria-disabled", "true");
      expect(link).not.toHaveAttribute("href");
      // The base disabled: classes do the work: tailwindcss-react-aria-components compiles them to
      // [data-rac][data-disabled], which the disabled link span carries.
      expect(link).toHaveAttribute("data-rac");
      expect(link).toHaveAttribute("data-disabled");
      expect(link).not.toHaveClass("disabled:opacity-50");
      expect(link).toHaveClass(
        "disabled:cursor-not-allowed",
        "disabled:bg-surface-subtle",
        "disabled:text-text-disabled",
        "disabled:before:border-border-subtle",
      );
    });

    it.each(["link-color", "link-gray", "link-destructive"] as const)(
      "keeps %s disabled links without a box fill or border",
      (color) => {
        render(
          <Button href="#/x" color={color} isDisabled iconLeading={Icon}>
            Gone
          </Button>,
        );
        const link = screen.getByRole("link", { name: "Gone" });
        expect(link).toHaveClass(
          "disabled:cursor-not-allowed",
          "disabled:text-text-disabled",
          "disabled:*:data-icon:text-text-disabled",
        );
        expect(link).not.toHaveClass(
          "disabled:opacity-50",
          "disabled:bg-surface-subtle",
          "disabled:before:border",
        );
      },
    );

    it("leaves a button without href as a button with no link attributes", () => {
      render(<Button>Plain</Button>);
      const button = screen.getByRole("button", { name: "Plain" });
      expect(button.tagName).toBe("BUTTON");
      expect(button).not.toHaveAttribute("href");
      expect(screen.queryByRole("link")).toBeNull();
    });
  });
});

// G-18 (owner: remove the Navy shadow on the button): no variant draws a box-shadow (no shadow-xs-skeuomorphic,
// no ring); the secondary edge is a 1 px border-control border on the before layer, so the box is unchanged.
// Plain button class lists locked for the href branch: adding or changing link
// support in button.tsx must not alter what a Button without href renders.
const SURFACE_DISABLED =
  "disabled:bg-surface-subtle disabled:text-text-disabled disabled:hover:bg-surface-subtle disabled:data-loading:bg-surface-subtle disabled:hover:text-text-disabled disabled:*:data-icon:text-text-disabled disabled:hover:*:data-icon:text-text-disabled disabled:before:inset-0 disabled:before:rounded-lg disabled:before:border disabled:before:border-border-subtle disabled:before:mask-none disabled:before:pointer-events-none";

const LINK_DISABLED =
  "disabled:text-text-disabled disabled:hover:text-text-disabled disabled:*:data-icon:text-text-disabled disabled:hover:*:data-icon:text-text-disabled disabled:hover:*:data-text:decoration-transparent";

const PLAIN_BUTTON_CLASSES: [string, string][] = [
  [
    "primary",
    `group relative inline-flex h-max cursor-pointer items-center justify-center whitespace-nowrap outline-brand transition duration-100 ease-linear focus-visible:outline-2 focus-visible:outline-offset-2 disabled:cursor-not-allowed *:data-icon:pointer-events-none *:data-icon:size-5 *:data-icon:shrink-0 *:data-icon:transition-inherit-all gap-1 rounded-lg px-3.5 py-2.5 text-sm font-semibold before:rounded-[7px] data-icon-only:p-2.5 bg-brand-solid text-white hover:bg-brand-solid_hover data-loading:bg-brand-solid_hover before:absolute before:inset-px before:border before:border-white/12 before:mask-b-from-0% *:data-icon:text-white/60 hover:*:data-icon:text-white/70 ${SURFACE_DISABLED}`,
  ],
  [
    "secondary",
    `group relative inline-flex h-max cursor-pointer items-center justify-center whitespace-nowrap outline-brand transition duration-100 ease-linear before:absolute focus-visible:outline-2 focus-visible:outline-offset-2 disabled:cursor-not-allowed *:data-icon:pointer-events-none *:data-icon:size-5 *:data-icon:shrink-0 *:data-icon:transition-inherit-all gap-1 rounded-lg px-3.5 py-2.5 text-sm font-semibold data-icon-only:p-2.5 bg-primary text-secondary hover:bg-primary_hover hover:text-secondary_hover data-loading:bg-primary_hover before:inset-0 before:rounded-lg before:border before:border-border-control before:pointer-events-none *:data-icon:text-fg-quaternary hover:*:data-icon:text-fg-quaternary_hover ${SURFACE_DISABLED}`,
  ],
  [
    "tertiary",
    `group relative inline-flex h-max cursor-pointer items-center justify-center whitespace-nowrap outline-brand transition duration-100 ease-linear before:absolute focus-visible:outline-2 focus-visible:outline-offset-2 disabled:cursor-not-allowed *:data-icon:pointer-events-none *:data-icon:size-5 *:data-icon:shrink-0 *:data-icon:transition-inherit-all gap-1 rounded-lg px-3.5 py-2.5 text-sm font-semibold before:rounded-[7px] data-icon-only:p-2.5 text-tertiary hover:bg-primary_hover hover:text-tertiary_hover data-loading:bg-primary_hover *:data-icon:text-fg-quaternary hover:*:data-icon:text-fg-quaternary_hover ${SURFACE_DISABLED}`,
  ],
  [
    "action-subtle",
    `group relative inline-flex h-max cursor-pointer items-center justify-center whitespace-nowrap outline-brand transition duration-100 ease-linear before:absolute focus-visible:outline-2 focus-visible:outline-offset-2 disabled:cursor-not-allowed *:data-icon:pointer-events-none *:data-icon:size-5 *:data-icon:shrink-0 *:data-icon:transition-inherit-all gap-1 rounded-lg px-3.5 py-2.5 text-sm font-semibold data-icon-only:p-2.5 bg-action-subtle text-pastel-blue-ink hover:bg-action-subtle-hover data-loading:bg-action-subtle-hover before:inset-0 before:rounded-lg before:border before:border-success-edge before:pointer-events-none *:data-icon:text-pastel-blue-ink ${SURFACE_DISABLED}`,
  ],
  [
    "link-color",
    `group relative inline-flex h-max cursor-pointer items-center whitespace-nowrap outline-brand transition duration-100 ease-linear before:absolute focus-visible:outline-2 focus-visible:outline-offset-2 disabled:cursor-not-allowed *:data-icon:pointer-events-none *:data-icon:size-5 *:data-icon:shrink-0 *:data-icon:transition-inherit-all px-3.5 py-2.5 text-sm font-semibold before:rounded-[7px] data-icon-only:p-2.5 justify-normal rounded p-0! text-brand-secondary hover:text-brand-secondary_hover *:data-text:underline *:data-text:decoration-transparent hover:*:data-text:decoration-fg-brand-secondary_alt *:data-icon:text-fg-brand-secondary_alt hover:*:data-icon:text-fg-brand-secondary_hover ${LINK_DISABLED} gap-1 *:data-text:underline-offset-4`,
  ],
  [
    "link-gray",
    `group relative inline-flex h-max cursor-pointer items-center whitespace-nowrap outline-brand transition duration-100 ease-linear before:absolute focus-visible:outline-2 focus-visible:outline-offset-2 disabled:cursor-not-allowed *:data-icon:pointer-events-none *:data-icon:size-5 *:data-icon:shrink-0 *:data-icon:transition-inherit-all px-3.5 py-2.5 text-sm font-semibold before:rounded-[7px] data-icon-only:p-2.5 justify-normal rounded p-0! text-secondary hover:text-secondary_hover *:data-text:underline *:data-text:decoration-transparent hover:*:data-text:decoration-current *:data-icon:text-fg-quaternary hover:*:data-icon:text-fg-quaternary_hover ${LINK_DISABLED} gap-1 *:data-text:underline-offset-4`,
  ],
  [
    "link-destructive",
    `group relative inline-flex h-max cursor-pointer items-center whitespace-nowrap transition duration-100 ease-linear before:absolute focus-visible:outline-2 focus-visible:outline-offset-2 disabled:cursor-not-allowed *:data-icon:pointer-events-none *:data-icon:size-5 *:data-icon:shrink-0 *:data-icon:transition-inherit-all px-3.5 py-2.5 text-sm font-semibold before:rounded-[7px] data-icon-only:p-2.5 justify-normal rounded p-0! text-error-primary outline-error hover:text-error-primary_hover *:data-text:underline *:data-text:decoration-transparent hover:*:data-text:decoration-current *:data-icon:text-fg-error-secondary hover:*:data-icon:text-fg-error-primary ${LINK_DISABLED} gap-1 *:data-text:underline-offset-4`,
  ],
  [
    "primary-destructive",
    `group relative inline-flex h-max cursor-pointer items-center justify-center whitespace-nowrap transition duration-100 ease-linear focus-visible:outline-2 focus-visible:outline-offset-2 disabled:cursor-not-allowed *:data-icon:pointer-events-none *:data-icon:size-5 *:data-icon:shrink-0 *:data-icon:transition-inherit-all gap-1 rounded-lg px-3.5 py-2.5 text-sm font-semibold before:rounded-[7px] data-icon-only:p-2.5 bg-error-solid text-white outline-error hover:bg-error-solid_hover data-loading:bg-error-solid_hover before:absolute before:inset-px before:border before:border-white/12 before:mask-b-from-0% *:data-icon:text-white/60 hover:*:data-icon:text-white/70 ${SURFACE_DISABLED}`,
  ],
  [
    "secondary/sm/disabled",
    `group relative inline-flex h-max cursor-pointer items-center justify-center whitespace-nowrap outline-brand transition duration-100 ease-linear before:absolute focus-visible:outline-2 focus-visible:outline-offset-2 disabled:cursor-not-allowed *:data-icon:pointer-events-none *:data-icon:size-5 *:data-icon:shrink-0 *:data-icon:transition-inherit-all gap-1 rounded-lg px-3 py-2 text-sm font-semibold data-icon-only:p-2 bg-primary text-secondary hover:bg-primary_hover hover:text-secondary_hover data-loading:bg-primary_hover before:inset-0 before:rounded-lg before:border before:border-border-control before:pointer-events-none *:data-icon:text-fg-quaternary hover:*:data-icon:text-fg-quaternary_hover ${SURFACE_DISABLED}`,
  ],
  [
    "primary/lg/loading",
    `group relative inline-flex h-max cursor-pointer items-center justify-center whitespace-nowrap outline-brand transition duration-100 ease-linear focus-visible:outline-2 focus-visible:outline-offset-2 disabled:cursor-not-allowed *:data-icon:pointer-events-none *:data-icon:size-5 *:data-icon:shrink-0 *:data-icon:transition-inherit-all gap-1.5 rounded-lg px-4 py-2.5 text-md font-semibold before:rounded-[7px] data-icon-only:p-3 bg-brand-solid text-white hover:bg-brand-solid_hover data-loading:bg-brand-solid_hover before:absolute before:inset-px before:border before:border-white/12 before:mask-b-from-0% *:data-icon:text-white/60 hover:*:data-icon:text-white/70 ${SURFACE_DISABLED} pointer-events-none [&>*:not([data-icon=loading])]:opacity-0`,
  ],
];

function plainButton(key: string) {
  const [color, size, state] = key.split("/");
  return (
    <Button
      color={color as "primary"}
      size={(size ?? "md") as "md"}
      isDisabled={state === "disabled"}
      isLoading={state === "loading"}
    >
      Label
    </Button>
  );
}

const SHADOW_OR_RING = /(^|:)(shadow|ring)(-|$)/;
const BORDER_ON_BOX = /(^|:)border(-|$)/;
const BEFORE_BORDER = /(^|:)before:border(-|$)/;

function shadowOrRingTokens(className: string): string[] {
  return className.split(/\s+/).filter((token) => SHADOW_OR_RING.test(token));
}

function isBoxBorder(token: string): boolean {
  return BORDER_ON_BOX.test(token) && !BEFORE_BORDER.test(token);
}

describe("Button without href keeps its plain button classes", () => {
  it.each(PLAIN_BUTTON_CLASSES)("%s", (key, expected) => {
    render(plainButton(key));
    expect(screen.getByRole("button").className).toBe(expected);
  });
});

describe("Button shadow (G-18)", () => {
  it.each(["primary", "secondary", "tertiary", "action-subtle", "primary-destructive"] as const)(
    "%s draws no box-shadow or ring class",
    (color) => {
      render(<Button color={color}>Go</Button>);
      const classes = screen.getByRole("button", { name: "Go" }).className;
      expect(shadowOrRingTokens(classes)).toEqual([]);
    },
  );

  it("draws the secondary edge on the before layer, with no layout change", () => {
    render(<Button color="secondary">Edge</Button>);
    expect(screen.getByRole("button", { name: "Edge" })).toHaveClass(
      "before:border",
      "before:border-border-control",
    );
  });

  it("draws action-subtle with success-edge, pastel-blue-ink, and no static brand scale", () => {
    render(
      <Button color="action-subtle" iconLeading={Icon}>
        Inspect
      </Button>,
    );
    const button = screen.getByRole("button", { name: "Inspect" });
    expect(button).toHaveClass(
      "bg-action-subtle",
      "hover:bg-action-subtle-hover",
      "text-pastel-blue-ink",
      "*:data-icon:text-pastel-blue-ink",
      "before:inset-0",
      "before:rounded-lg",
      "before:border",
      "before:border-success-edge",
      "before:pointer-events-none",
    );
    expect(button.className).not.toMatch(/border-brand-\d+|opacity-50/);
  });
});

describe("Disabled button tokens (AK-DG7)", () => {
  it.each(["primary", "secondary", "tertiary", "action-subtle", "primary-destructive"] as const)(
    "gives disabled %s surface-subtle, border-subtle edge, text-disabled, no opacity-50",
    (color) => {
      render(
        <Button color={color} isDisabled iconLeading={Icon}>
          Disabled
        </Button>,
      );
      const button = screen.getByRole("button", { name: "Disabled" });
      expect(button).toBeDisabled();
      expect(button.className).not.toContain("opacity-50");
      expect(button).toHaveClass(
        "disabled:cursor-not-allowed",
        "disabled:bg-surface-subtle",
        "disabled:text-text-disabled",
        "disabled:hover:bg-surface-subtle",
        "disabled:data-loading:bg-surface-subtle",
        "disabled:hover:text-text-disabled",
        "disabled:*:data-icon:text-text-disabled",
        "disabled:before:inset-0",
        "disabled:before:rounded-lg",
        "disabled:before:border",
        "disabled:before:border-border-subtle",
        "disabled:before:mask-none",
        "disabled:before:pointer-events-none",
      );
      expect(shadowOrRingTokens(button.className)).toEqual([]);
    },
  );

  it.each([
    ["primary", "data-loading:bg-brand-solid_hover"],
    ["primary-destructive", "data-loading:bg-error-solid_hover"],
    ["action-subtle", "data-loading:bg-action-subtle-hover"],
  ] as const)(
    "keeps %s on surface-subtle when both isLoading and isDisabled are set",
    (color, loadingBg) => {
      const { rerender } = render(
        <Button color={color} isLoading isDisabled>
          Saving
        </Button>,
      );
      const both = screen.getByRole("button", { name: "Saving" });
      expect(both).toBeDisabled();
      expect(both).toHaveAttribute("data-disabled", "true");
      expect(both).toHaveAttribute("data-loading", "true");
      expect(both).toHaveClass(
        "disabled:bg-surface-subtle",
        "disabled:data-loading:bg-surface-subtle",
        loadingBg,
      );

      rerender(
        <Button color={color} isLoading>
          Saving
        </Button>,
      );
      const loadingOnly = screen.getByRole("button", { name: "Saving" });
      expect(loadingOnly).not.toHaveAttribute("disabled");
      expect(loadingOnly).not.toHaveAttribute("data-disabled");
      expect(loadingOnly).toHaveAttribute("data-loading", "true");
      expect(loadingOnly).toHaveClass(loadingBg);
    },
  );

  it("gives disabled ButtonUtility surface-subtle, border-subtle, and zero opacity-50", () => {
    render(<ButtonUtility tooltip="Delete file" icon={Icon} isDisabled />);
    const button = screen.getByRole("button", { name: "Delete file" });
    expect(button).toBeDisabled();
    expect(button.className).not.toContain("opacity-50");
    expect(button).toHaveClass(
      "relative",
      "rounded-md",
      "disabled:cursor-not-allowed",
      "disabled:bg-surface-subtle",
      "disabled:text-text-disabled",
      "disabled:hover:bg-surface-subtle",
      "disabled:hover:text-text-disabled",
      "disabled:before:absolute",
      "disabled:before:inset-0",
      "disabled:before:rounded-md",
      "disabled:before:border",
      "disabled:before:border-border-subtle",
      "disabled:before:pointer-events-none",
    );
    const tokens = button.className.split(/\s+/);
    const offenders = tokens.filter((t) => SHADOW_OR_RING.test(t) || isBoxBorder(t));
    expect(offenders).toEqual([]);
  });
});
