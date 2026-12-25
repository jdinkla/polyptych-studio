import "@testing-library/jest-dom";

// jsdom does not implement HTMLDialogElement.showModal() / close().
// Provide a minimal polyfill so components using <dialog> work in tests.
if (!HTMLDialogElement.prototype.showModal) {
  HTMLDialogElement.prototype.showModal = function () {
    this.setAttribute("open", "");
    this.dispatchEvent(new Event("open"));
  };
}
if (!HTMLDialogElement.prototype.close) {
  HTMLDialogElement.prototype.close = function () {
    this.removeAttribute("open");
    this.dispatchEvent(new Event("close"));
  };
}
