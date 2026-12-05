// A page's text set as the PDF sets it (decision record 33): headings and
// bold runs strong, italic runs emphasised, formulas typeset whole, and a
// style that would cut a formula left out.

import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { StyledText } from "@/components/styled-text";

describe("StyledText", () => {
  it("sets headings and bold runs strong, and italic runs emphasised", () => {
    const text = "Processes\n\nA process is a program in execution.";
    const { container } = render(
      <StyledText
        text={text}
        runs={[
          { start: 0, end: 9, kind: "heading" },
          { start: 13, end: 20, kind: "italic" },
          { start: 26, end: 46, kind: "bold" },
        ]}
      />,
    );

    expect([...container.querySelectorAll("strong")].map((e) => e.textContent)).toEqual([
      "Processes",
      "program in execution",
    ]);
    expect([...container.querySelectorAll("em")].map((e) => e.textContent)).toEqual(["process"]);
    // The words are all there, in order, as plain text reads them.
    expect(container.textContent).toBe(text);
  });

  it("marks a run that is both bold and italic both ways", () => {
    const { container } = render(
      <StyledText
        text="a very bold claim"
        runs={[
          { start: 2, end: 11, kind: "bold" },
          { start: 7, end: 11, kind: "italic" },
        ]}
      />,
    );

    expect(container.querySelector("strong em")?.textContent).toBe("bold");
  });

  it("typesets a formula inside a bold run, and leaves out a style that would cut one", () => {
    const text = String.raw`the set \(S\) and \(x + y\) here`;
    const whole = render(<StyledText text={text} runs={[{ start: 0, end: 13, kind: "bold" }]} />);
    expect(whole.container.querySelector("strong .katex")).not.toBeNull();

    // Ends between x and y: typesetting it in two would break it.
    const cut = render(<StyledText text={text} runs={[{ start: 18, end: 23, kind: "italic" }]} />);
    expect(cut.container.querySelector("em")).toBeNull();
    expect(cut.container.querySelectorAll(".katex")).toHaveLength(2);
  });

  it("is the text as it is with no styles", () => {
    const { container } = render(<StyledText text="Plain words." runs={[]} />);

    expect(container.innerHTML).toBe("Plain words.");
  });
});
