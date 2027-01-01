/**
 * Says what a form still needs, in place of the browser's own bubble. The browser still checks the fields, by `required`,
 * `type` and the like, and stops the form: this marks the fields in question and goes to the first. A field that stands in
 * a column of its own (`ds-field` and its like) gets its words below it, any other one a note under it.
 */

"use client";

import { useEffect, useRef } from "react";

import { problemWith, type Checked } from "./field-problem";

const COLUMN = ".ds-field, .agt-field, .mcp-field, .chn-field, .auth-field";
const ID = "field-message";

const isField = (target: EventTarget | null): target is Checked =>
  target instanceof HTMLInputElement || target instanceof HTMLSelectElement || target instanceof HTMLTextAreaElement;

/** The form's own select is never seen: its field is the button beside it. */
const shownAs = (field: Checked): HTMLElement =>
  (field.matches(".ds-select-form") && field.parentElement?.querySelector<HTMLElement>(".ds-select-field")) || field;

type Mark = { field: Checked; clear: () => void };

/** Sets an attribute until the function it gives is called, which puts back what was there. */
function lend(element: Element, name: string, value: string) {
  const before = element.getAttribute(name);
  element.setAttribute(name, value);
  return () => {
    if (element.getAttribute(name) !== value) return; // React has set it anew
    if (before === null) element.removeAttribute(name);
    else element.setAttribute(name, before);
  };
}

/** In the page once, in the root layout. */
export function FieldMessage() {
  /** Read out with the field that has the keyboard, and shown only where the field has no column for the words. */
  const note = useRef<HTMLParagraphElement>(null);

  useEffect(() => {
    const box = note.current!;
    let marks: Mark[] = [], failed: Checked[] = [];

    function hide() {
      if (box.matches(":popover-open")) box.hidePopover();
      box.textContent = "";
    }
    function clearAll() {
      marks.forEach(({ clear }) => clear());
      marks = [];
      hide();
    }

    function mark(field: Checked, first: boolean) {
      const words = problemWith(field), column = field.closest(COLUMN), shown = shownAs(field);
      const described = shown.getAttribute("aria-describedby");
      const undo = [lend(shown, "aria-invalid", "true"), lend(shown, "data-wanted", "")];
      if (column && !column.hasAttribute("data-problem")) undo.push(lend(column, "data-problem", words));
      if (first) {
        undo.push(lend(shown, "aria-describedby", described ? `${described} ${ID}` : ID));
        box.textContent = words;
        if (!column) {
          shown.style.setProperty("anchor-name", "--wanted-field");
          undo.push(() => shown.style.removeProperty("anchor-name"));
          box.showPopover();
        }
      }
      marks.push({ field, clear: () => undo.forEach((step) => step()) });
    }

    function invalid(event: Event) {
      if (!isField(event.target)) return;
      event.preventDefault();
      // One event for each field, one after the other. All of them are shown at once, after a form has had its say in them.
      if (!failed.length) setTimeout(() => {
        const fields = failed.filter((field) => field.isConnected && field.checkVisibility() && !field.validity.valid);
        failed = [];
        if (!fields.length) return;
        clearAll();
        fields.forEach((field, index) => mark(field, index === 0));
        shownAs(fields[0]).focus();
      });
      failed.push(event.target);
    }

    /** Takes back what is no longer true. After the page has drawn what the press or the key changed. */
    function review() {
      if (marks.length) setTimeout(() => {
        const [first] = marks;
        marks = marks.filter(({ field, clear }) => {
          if (field.isConnected && !field.validity.valid) return true;
          clear();
          return false;
        });
        if (marks[0] !== first) hide();
      });
    }

    const events = ["input", "change", "click", "ds-select"];
    window.addEventListener("invalid", invalid, true);
    events.forEach((name) => window.addEventListener(name, review, true));
    return () => {
      window.removeEventListener("invalid", invalid, true);
      events.forEach((name) => window.removeEventListener(name, review, true));
      clearAll();
    };
  }, []);

  return <p ref={note} id={ID} popover="manual" className="ds-field-message" />;
}
