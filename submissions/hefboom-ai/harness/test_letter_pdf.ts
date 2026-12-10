// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtemp, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { letterPdfRoute, letterPdfUrl } from "./letter_pdf.ts";
import { printLocalPdf } from "./local_pdf.ts";

const base = "http://10.5.70.87:8765";
const normalize = (text: string) => text.replace(/\s+/g, " ").trim();

test("legacy PDF preview uses only produced, approved A4 HTML", async () => {
	const dir = await mkdtemp(join(tmpdir(), "bode-legacy-pdf-"));
	try {
		const bin = process.env.BODE_CHROMIUM_BIN ?? "/offline-fixture-browser";
		const script = fileURLToPath(new URL("./pipeline.py", import.meta.url));
		const run = (...args: string[]) => JSON.parse(execFileSync("python3", ["-B", script, ...args], { encoding: "utf8" }));
		const known = new Set<string>();
		let reads = 0;
		let renders = 0;
		const route = letterPdfRoute(bin, (key) => known.has(key), async (key) => {
			reads++;
			return run("letter_pdf_input", key, base, dir).html;
		}, async (html, path) => {
			renders++;
			assert.match(html, /id="letter-a4-style"/);
			assert.match(html, /src="data:image\/png;base64,/);
			return process.env.BODE_CHROMIUM_BIN ? printLocalPdf(html, path) : Buffer.from("synthetic PDF adapter proof");
		});
		const mees = "/api/letters/mees/preview.pdf";
		assert.equal(letterPdfUrl("mees"), undefined);
		assert.equal(letterPdfUrl("mees", "relative"), undefined);
		assert.equal(letterPdfUrl("nathan", bin), undefined);
		assert.equal((await route("GET", mees))?.status, 404);
		assert.equal((await route("GET", "/api/letters/nathan/preview.pdf"))?.status, 404);
		assert.equal((await route("POST", mees))?.status, 405);
		assert.equal(reads, 0);
		assert.equal(renders, 0);
		known.add("mees");
		assert.equal((await route("GET", mees))?.status, 404); // Stale status alone is not enough.
		assert.equal(renders, 0);
		for (const slug of ["mees", "bert"]) {
			const item = run("make", slug, dir);
			known.add(slug);
			const response = await route("GET", letterPdfUrl(slug, bin));
			assert(response?.status === 200 && Buffer.isBuffer(response.payload));
			if (!process.env.BODE_CHROMIUM_BIN) continue;
			const bytes = response.payload;
			const text = normalize(execFileSync("pdftotext", ["-", "-"], { input: bytes, encoding: "utf8" }));
			assert(text.replace(/\s+/g, "").includes(`${base}/case/${slug}`));
			assert(text.includes("Bronnen"));
			for (const { sentence } of item.letter.sentences) assert(text.includes(normalize(sentence)), `missing ${slug} claim: ${sentence}`);
			const html = run("letter_pdf_input", slug, base, dir).html as string;
			const cited = new Set([...html.matchAll(/class="source-link" href="#source-([^\"]+)"/g)].map((m) => m[1]));
			assert(cited.size > 0);
			const anchors = new Set([...text.matchAll(/Bron (\d+):/g)].map((m) => m[1]));
			assert.equal(anchors.size, cited.size, `${slug} printed source count`);
			if (process.env.BODE_QR_DECODE) {
				const file = join(dir, `${slug}.pdf`);
				await writeFile(file, bytes);
				const raster = join(dir, `${slug}-page1`);
				execFileSync("pdftoppm", ["-f", "1", "-l", "1", "-singlefile", "-r", "250", "-png", file, raster]);
				assert.equal(execFileSync(process.env.BODE_QR_DECODE, [`${raster}.png`], { encoding: "utf8" }).trim(), `${base}/case/${slug}`);
			}
		}
	} finally {
		await rm(dir, { recursive: true, force: true });
	}
});
