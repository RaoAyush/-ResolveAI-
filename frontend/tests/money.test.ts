import { it, expect } from "vitest";
import { money } from "../src/api";
it("formats integer paise", () => expect(money(29901, "INR")).toBe("₹299.01"));
