// SPDX-License-Identifier: Apache-2.0
import type { IncomingMessage } from "node:http";
import { generationError, type ResetAccess, type resetCaseSlots } from "./rule_slot_store.ts";

export function caseResetRoute(authority: string, reset: ReturnType<typeof resetCaseSlots>, access: () => ResetAccess) {
	return async (request: IncomingMessage) => {
		if (request.url !== "/api/cases/reset") return undefined;
		if (request.method !== "POST") return generationError(405, "method");
		if (request.headers.host !== authority || request.headers.origin !== `http://${authority}`) return generationError(403, "origin");
		if (request.headers["content-type"]?.split(";")[0].trim() !== "application/json") return generationError(400, "invalid_input");
		let body = "";
		for await (const chunk of request) {
			body += String(chunk);
			if (body.length > 256) return generationError(413, "invalid_input");
		}
		let raw: unknown;
		try { raw = JSON.parse(body); }
		catch { return generationError(400, "invalid_input"); }
		if (!raw || typeof raw !== "object" || Object.keys(raw).join() !== "case") return generationError(400, "invalid_input");
		const slug = (raw as { case: unknown }).case;
		if (typeof slug !== "string" || !/^[a-z]{1,32}$/.test(slug)) return generationError(400, "invalid_input");
		return reset(slug, access());
	};
}
