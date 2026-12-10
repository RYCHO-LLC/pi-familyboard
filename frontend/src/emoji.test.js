import { test } from "node:test";
import assert from "node:assert/strict";
import { disassemble } from "es-hangul";
import { CATEGORIES, toKeys } from "./emoji.js";

test("editing a title: one key per emoji, Hangul as jamo", () => {
  assert.deepEqual(toKeys("Hi 닭👨‍👩‍👧🇰🇷❤️", disassemble), ["H", "i", " ", "ㄷ", "ㅏ", "ㄹ", "ㄱ", "👨‍👩‍👧", "🇰🇷", "❤️"]);
});

test("every emoji in the list is a single character on screen", () => {
  const seg = new Intl.Segmenter();
  for (const c of CATEGORIES) for (const e of c.emoji) assert.equal([...seg.segment(e)].length, 1, `${c.id}: ${e}`);
});
