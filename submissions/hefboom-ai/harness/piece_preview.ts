// SPDX-License-Identifier: Apache-2.0
import { readApprovedPiece } from "./pieces.ts";

type Approved = NonNullable<Awaited<ReturnType<typeof readApprovedPiece>>>;
const attr = (value: string) => value.replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[ch]!);

function html(piece: Approved) {
	const ids = [...new Set(piece.sentences.flatMap((sentence) => sentence.source_ids))];
	return `<!doctype html><html lang="nl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Voorbeeldtekst voor Nathan</title><style>
@page{size:A4;margin:14mm}*{box-sizing:border-box}body{font:16px/1.5 system-ui,sans-serif;margin:0;background:white;color:#171717}main{max-width:182mm;margin:auto;padding:1rem}p,li{overflow-wrap:anywhere}li{break-inside:avoid}@media print{main{max-width:none;padding:0}}
</style></head><body><main><header><p>Fictief voorbeeld — geen echt besluit van een gemeente</p><h1>Voorbeeldtekst voor Nathan</h1><p>Dit is een voorbeeld van het tekstvak, geen brief.</p></header>${piece.sentences.map((sentence) =>
	`<p>${attr(sentence.text)} <sup>${sentence.source_ids.map((id) => `<a href="#${attr(id)}">${ids.indexOf(id) + 1}</a>`).join(" ")}</sup></p>`).join("\n")}
<section><h2>Bronnen</h2><ol>${ids.map((id) => `<li id="${attr(id)}"><a href="${attr(piece.source.catalog[id])}">${attr(id)}</a></li>`).join("")}</ol></section></main></body></html>`;
}

export function piecePreviewRoute(readApproved: () => Promise<Approved | null>, pdf: (html: string) => Promise<Buffer>) {
	return async (method: string | undefined, url: string | undefined) => {
		if (url !== "/api/pieces/nathan/preview.html" && url !== "/api/pieces/nathan/preview.pdf") return undefined;
		const empty = { type: "application/json", payload: '{"error":"preview_not_available"}' };
		if (method !== "GET") return { status: 405, ...empty };
		const approved = await readApproved();
		if (!approved) return { status: 404, ...empty };
		const rendered = html(approved);
		if (url.endsWith(".html")) return { status: 200, type: "text/html; charset=utf-8", payload: rendered };
		let output: Buffer;
		try { output = await pdf(rendered); }
		catch { return { status: 503, ...empty }; }
		// Print is asynchronous. A new draft or retest must not release the older PDF.
		const current = await readApproved();
		if (!current || current.revision_id !== approved.revision_id || current.version_sha256 !== approved.version_sha256
			|| current.review_request_id !== approved.review_request_id) return { status: 404, ...empty };
		return { status: 200, type: "application/pdf", payload: output };
	};
}
