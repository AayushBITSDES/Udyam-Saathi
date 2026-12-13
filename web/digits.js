/* Convert decimal digits before the input sheets or practice form strip or validate them.
   Leave names, addresses, email and chat untouched. */
"use strict";

function asciiDigits(value) {
  return value.replace(/\p{Nd}/gu, digit => {
    if (digit <= "9") return digit;
    // Unicode decimal digits come in contiguous 0–9 sets, sometimes side by side.
    const code = digit.codePointAt(0);
    let first = code;
    while (/\p{Nd}/u.test(String.fromCodePoint(first - 1))) first--;
    return String((code - first) % 10);
  });
}

document.addEventListener("input", event => {
  const input = event.target;
  if (!(input instanceof HTMLInputElement) || input.type === "email") return;
  if (!input.matches('[inputmode="numeric"], [inputmode="decimal"], #secure-input, #secure-input-confirm, .box-digit, #f-pan, #f-ifsc, #p-plant-pin')) return;
  const value = asciiDigits(input.value);
  if (input.value !== value) input.value = value;
}, true);
