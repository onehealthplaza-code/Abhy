"use client";
import { useEffect, useState } from "react";

export type CartLine = { priceOptionId: number; productId: number; slug: string; title: string; option: string; priceCents: number; currency: string; color: string };
const KEY = "nexora_cart_v1";

function read(): CartLine[] {
  try { return JSON.parse(localStorage.getItem(KEY) || "[]"); } catch { return []; }
}
function write(lines: CartLine[]) {
  localStorage.setItem(KEY, JSON.stringify(lines));
  window.dispatchEvent(new Event("nexora-cart"));
}
export const cart = {
  add(line: CartLine) { write([...read().filter((l) => l.productId !== line.productId), line]); },
  remove(productId: number) { write(read().filter((l) => l.productId !== productId)); },
  clear() { write([]); },
};
export function useCart(): CartLine[] {
  const [lines, setLines] = useState<CartLine[]>([]);
  useEffect(() => {
    const sync = () => setLines(read());
    sync();
    window.addEventListener("nexora-cart", sync);
    window.addEventListener("storage", sync);
    return () => { window.removeEventListener("nexora-cart", sync); window.removeEventListener("storage", sync); };
  }, []);
  return lines;
}
