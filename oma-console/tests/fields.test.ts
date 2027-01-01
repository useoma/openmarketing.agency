/** The console's own field for a day and a time, and what a form says about a field. */

import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import { DateField } from "../components/design-system/date-field";
import { dayFrom, picked } from "../components/design-system/date-values";
import { problemWith } from "../components/design-system/field-problem";

test("a picked day keeps the time, and a picked time keeps the day", () => {
  const now = new Date(2027, 2, 7, 13, 20);
  assert.equal(picked("2027-03-01T09:15", { day: "2027-03-09" }, now), "2027-03-09T09:15");
  assert.equal(picked("2027-03-01T09:15:30", { day: "2027-03-09" }, now), "2027-03-09T09:15:30");
  assert.equal(picked("2027-03-01T09:15", { time: "18:00" }, now), "2027-03-01T18:00");
  assert.equal(picked("", { day: "2027-03-09" }, now), "2027-03-09T14:00", "the next full hour");
  assert.equal(picked("", { time: "18:00" }, now), "2027-03-07T18:00", "today");
  assert.equal(picked("", { day: "2027-03-09" }, new Date(2027, 2, 7, 23, 5)), "2027-03-09T09:00", "not in the past by an hour's turn to midnight");
});

test("the arrow keys go through the days, and the page keys through the months", () => {
  assert.equal(dayFrom("2027-03-01", "ArrowLeft"), "2027-02-28");
  assert.equal(dayFrom("2027-02-28", "ArrowDown"), "2027-03-07");
  assert.equal(dayFrom("2027-03-31", "PageUp"), "2027-02-28", "a shorter month ends sooner");
  assert.equal(dayFrom("2027-12-15", "PageDown"), "2028-01-15");
  assert.equal(dayFrom("2027-03-01", "Enter"), undefined);
});

test("the field is typed in as ever, with a button for the calendar", () => {
  const draw = (props: object) => renderToStaticMarkup(createElement(DateField, { value: "", onChange() {}, className: "ds-input", id: "at", required: true, ...props }));
  assert.match(draw({}), /<span class="ds-date"><input id="at" required="" type="datetime-local" class="ds-input" value=""\/><button type="button" class="ds-date-open" aria-label="Pick a day and a time"/);
  assert.match(draw({ timeOnly: true, value: "09:30" }), /type="time" class="ds-input" value="09:30"\/><button[^>]* aria-label="Pick a time"/);
  assert.match(draw({ disabled: true }), /<input[^>]* disabled=""[^>]*\/><button[^>]* disabled=""/);
});

test("what is wrong with a field is said in our words, and its own come first", () => {
  const field = (type: string, wrong: string, rest: object = {}) =>
    problemWith({ type, validity: { [wrong]: true } as unknown as ValidityState, validationMessage: "The browser's words", ...rest });
  assert.equal(field("password", "valueMissing"), "Fill this in.");
  assert.equal(field("select-one", "valueMissing"), "Choose one.");
  assert.equal(field("datetime-local", "valueMissing"), "Choose a date and a time.");
  assert.equal(field("url", "typeMismatch"), "Enter a full link, such as https://example.com.");
  assert.equal(field("password", "tooShort", { minLength: 12 }), "Use at least 12 characters.");
  assert.equal(field("number", "rangeUnderflow", { min: "1" }), "Enter 1 or more.");
  assert.equal(field("text", "customError"), "The browser's words");
  assert.equal(field("number", "badInput"), "The browser's words");
});
