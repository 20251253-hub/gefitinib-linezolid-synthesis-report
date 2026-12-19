import { Buffer } from "node:buffer";

export const maxReadLines = 1_000;
export const wholeReportLinePaging = "whole-report-lines-v1";
const defaultReadLines = 200;

function avoidSurrogateSplit(text, length) {
  return /[\uD800-\uDBFF]/u.test(text[length - 1] ?? "") && /[\uDC00-\uDFFF]/u.test(text[length] ?? "")
    ? length - 1 : length;
}

function fittingPrefix(text, measure, bytes) {
  if (text.length <= bytes && measure(text) <= bytes) return text.length;
  let low = 0;
  let high = Math.min(text.length, bytes + 1);
  while (low + 1 < high) {
    const middle = Math.floor((low + high) / 2);
    if (measure(text.slice(0, middle)) <= bytes) low = middle;
    else high = middle;
  }
  return avoidSurrogateSplit(text, low);
}

export function boundText(text, bytes) {
  if (Buffer.byteLength(text) <= bytes) return text;
  const suffix = "\n[truncated]";
  return text.slice(0, fittingPrefix(text, Buffer.byteLength, bytes - Buffer.byteLength(suffix))) + suffix;
}

export function textPage(text, { offset = 0, limit = defaultReadLines, column = 0 }, bytes, paging) {
  if (paging !== undefined && paging !== wholeReportLinePaging) throw new Error("Unknown text paging mode");
  const lines = text.split(/\r?\n/u);
  const end = Math.min(offset + limit, lines.length);
  const pieces = lines.slice(offset, end);
  if (column > (pieces[0]?.length ?? 0)) throw new Error("Read column outside line");
  if (column && pieces.length) {
    if (avoidSurrogateSplit(pieces[0], column) !== column) throw new Error("Read column splits a character");
    pieces[0] = pieces[0].slice(column);
  }
  const full = pieces.join("\n");
  const measure = (value) => Buffer.byteLength(JSON.stringify(value));
  const budget = bytes - 512;
  const take = fittingPrefix(full, measure, budget);
  let page = full.slice(0, take);
  let next = null;
  if (take < full.length) {
    const shown = page.split("\n");
    const last = shown.length - 1;
    const boundary = shown[last];
    next = { offset: offset + last, column: boundary.length + (last === 0 ? column : 0) };
    if (paging === wholeReportLinePaging && column === 0) {
      if (boundary.length && boundary.length === pieces[last].length) {
        next = { offset: next.offset + 1, column: 0 };
      } else if (last > 0 && (!boundary.length || measure(pieces[last]) <= budget)) {
        // The next page starts at the first line not delivered in full.
        page = page.slice(0, page.lastIndexOf("\n"));
        next.column = 0;
      }
    }
  } else if (end < lines.length) {
    next = { offset: end, column: 0 };
  }
  return JSON.stringify({ text: page, offset, column, next });
}
