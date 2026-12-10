import { act, render } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PageView } from "../components/PageView";
import { CommunicationScreen } from "../screens/CommunicationScreen";
import * as fx from "./fixtures";
import { renderWithStore } from "./harness";

const highlightedTiles = (c: HTMLElement) => Array.from(c.querySelectorAll('.tile[data-highlighted="true"]'));
const highlightedGroups = (c: HTMLElement) => Array.from(c.querySelectorAll('section.group[data-highlighted="true"]'));

describe("PageView highlight", () => {
  it("group level: highlights the whole group, no single tile", () => {
    const page = fx.homePage(3);
    const { container } = render(<PageView page={page} cursor={fx.cursor(3, "group", 1)} showIcons />);
    const groups = highlightedGroups(container);
    expect(groups).toHaveLength(1);
    expect(groups[0]).toHaveAttribute("data-group-index", "1");
    expect(groups[0]).toHaveClass("is-scan");
    expect(groups[0].querySelector("h3")).toHaveTextContent("Talk");
    expect(highlightedTiles(container)).toHaveLength(0);
  });

  it("item level: highlights exactly the item at the absolute index", () => {
    const page = fx.homePage(3);
    const { container } = render(<PageView page={page} cursor={fx.cursor(3, "item", 5)} showIcons />);
    const tiles = highlightedTiles(container);
    expect(tiles).toHaveLength(1);
    expect(tiles[0]).toHaveAttribute("data-index", "5");
    expect(tiles[0]).toHaveTextContent(page.items[5].label);
    expect(tiles[0]).toHaveAttribute("aria-current", "true");
    expect(highlightedGroups(container)).toHaveLength(0);
  });

  it("no highlight for a cursor with a stale token", () => {
    const { container } = render(<PageView page={fx.homePage(3)} cursor={fx.cursor(2, "item", 0)} showIcons />);
    expect(highlightedTiles(container)).toHaveLength(0);
    expect(highlightedGroups(container)).toHaveLength(0);
  });

  it("renders item kinds with distinct classes and prediction score bars", () => {
    const { container } = render(<PageView page={fx.builderPage(2)} cursor={null} showIcons />);
    expect(container.querySelectorAll(".tile--prediction")).toHaveLength(3);
    expect(container.querySelectorAll(".tile--phrase_prediction")).toHaveLength(1);
    expect(container.querySelectorAll(".tile--action")).toHaveLength(6);
    expect(container.querySelectorAll(".tile--word_group").length).toBe(14);
    expect(container.querySelectorAll(".tile__score")).toHaveLength(4);
  });

  it("handles the contract maximum (255 items, 16 groups) and scrolls the active group into view", () => {
    const scroll = vi.fn();
    Element.prototype.scrollIntoView = scroll;
    const page = fx.maxPage(9);
    const { container, rerender } = render(<PageView page={page} cursor={fx.cursor(9, "group", 0)} showIcons />);
    expect(container.querySelectorAll(".tile")).toHaveLength(255);
    expect(container.querySelectorAll("section.group")).toHaveLength(16);
    rerender(<PageView page={page} cursor={fx.cursor(9, "item", 254)} showIcons />);
    expect(highlightedTiles(container)[0]).toHaveAttribute("data-index", "254");
    const lastCall = scroll.mock.contexts.at(-1) as HTMLElement;
    expect(lastCall.getAttribute("data-group-index")).toBe("15");
    delete (Element.prototype as Partial<Element>).scrollIntoView;
  });

  it("tiles are not interactive without onSelect", () => {
    const { container } = render(<PageView page={fx.homePage(1)} cursor={null} showIcons />);
    expect(container.querySelectorAll("button")).toHaveLength(0);
  });
});

describe("no timer advances the highlight", () => {
  afterEach(() => vi.useRealTimers());

  it("the highlight only changes when a cursor event arrives", () => {
    vi.useFakeTimers();
    const page = fx.homePage(1);
    const { container, push } = renderWithStore(<CommunicationScreen tileClick={false} onTileClick={() => {}} />, [
      fx.status(),
      fx.settingsEvent(),
      page,
      fx.cursor(1, "item", 0),
    ]);
    const idx = () => highlightedTiles(container).map((t) => t.getAttribute("data-index"));
    expect(idx()).toEqual(["0"]);
    act(() => {
      vi.advanceTimersByTime(60_000);
    });
    expect(idx()).toEqual(["0"]);
    push(fx.cursor(1, "item", 1));
    expect(idx()).toEqual(["1"]);
    act(() => {
      vi.advanceTimersByTime(60_000);
    });
    expect(idx()).toEqual(["1"]);
    expect(vi.getTimerCount()).toBe(0);
  });
});
