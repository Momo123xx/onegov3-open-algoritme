// SPDX-License-Identifier: Apache-2.0
import type { IncomingMessage } from "node:http";
import { generationError, parseGeneration, type GenerationAccess, type generateRuleSlot } from "./rule_slot_store.ts";

export function pieceGenerationRoute(authority: string, generate: ReturnType<typeof generateRuleSlot>, access: () => GenerationAccess) {
	return async (request: IncomingMessage) => {
		if (request.url !== "/api/pieces/generate") return undefined;
		if (request.method !== "POST") return generationError(405, "method");
		if (request.headers.host !== authority || request.headers.origin !== `http://${authority}`) return generationError(403, "origin");
		if (request.headers["content-type"]?.split(";")[0].trim() !== "application/json") return generationError(400, "invalid_input");
		const chunks: Buffer[] = [];
		let length = 0;
		for await (const chunk of request) {
			const bytes = Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk);
			length += bytes.length;
			if (length > 1024) return generationError(413, "invalid_input");
			chunks.push(bytes);
		}
		let raw: unknown;
		try { raw = JSON.parse(Buffer.concat(chunks).toString("utf8")); }
		catch { return generationError(400, "invalid_input"); }
		const input = parseGeneration(raw);
		if (!input) return generationError(400, "invalid_input");
		return generate(input, access());
	};
}
