export type Checked = HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement;

/** What is wrong with a field, in our words. Its own (`setCustomValidity`) come first, and the browser's are for the rest. */
export function problemWith({ type, validity, validationMessage, title, minLength, min, max }: Pick<Checked, "type" | "validity" | "validationMessage">
  & { title?: string; minLength?: number; min?: string; max?: string }): string {
  if (validity.customError) return validationMessage;
  if (validity.valueMissing) {
    if (type === "select-one" || type === "radio") return "Choose one.";
    if (type === "checkbox") return "Tick this to go on.";
    if (type === "datetime-local") return "Choose a date and a time.";
    if (type === "time") return "Choose a time.";
    return "Fill this in.";
  }
  if (validity.typeMismatch && type === "url") return "Enter a full link, such as https://example.com.";
  if (validity.typeMismatch && type === "email") return "Enter an email address, such as you@company.com.";
  if (validity.tooShort) return `Use at least ${minLength} characters.`;
  if (validity.rangeUnderflow && type === "number") return `Enter ${min} or more.`;
  if (validity.rangeOverflow && type === "number") return `Enter ${max} or less.`;
  if (validity.patternMismatch && title) return title;
  return validationMessage;
}
