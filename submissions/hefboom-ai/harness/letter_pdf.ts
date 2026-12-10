// SPDX-License-Identifier: Apache-2.0
import { isAbsolute } from "node:path";

export const letterPdfUrl = (slug: string, bin?: string) =>
	bin && isAbsolute(bin) && (slug === "mees" || slug === "bert") ? `/api/letters/${slug}/preview.pdf` : undefined;

export function letterPdfRoute(bin: string | undefined, produced: (slug: string) => boolean,
	readHtml: (slug: string) => Promise<string | null>, print: (html: string, bin: string) => Promise<Buffer>) {
	return async (method: string | undefined, url: string | undefined) => {
		const slug = /^\/api\/letters\/([a-z]+)\/preview\.pdf$/.exec(url ?? "")?.[1];
		if (!slug) return undefined;
		const unavailable = { type: "application/json", payload: '{"error":"preview_not_available"}' };
		if (method !== "GET") return { status: 405, ...unavailable };
		if (!bin || !letterPdfUrl(slug, bin) || !produced(slug)) return { status: 404, ...unavailable };
		try {
			const html = await readHtml(slug);
			if (!html) return { status: 404, ...unavailable };
			return { status: 200, type: "application/pdf", payload: await print(html, bin) };
		} catch {
			return { status: 503, ...unavailable };
		}
	};
}
