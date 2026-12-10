// SPDX-License-Identifier: Apache-2.0
import { execFile } from "node:child_process";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { isAbsolute, join } from "node:path";
import { pathToFileURL } from "node:url";
import { promisify } from "node:util";

const run = promisify(execFile);
export async function printLocalPdf(document: string, bin: string | undefined) {
	if (!bin || !isAbsolute(bin)) throw new Error("An absolute BODE_CHROMIUM_BIN is required for PDF previews");
	const dir = await mkdtemp(join(tmpdir(), "bode-approved-preview-"));
	try {
		const input = join(dir, "preview.html");
		const output = join(dir, "preview.pdf");
		await writeFile(input, document, { mode: 0o600 });
		await run(bin, ["--headless", `--user-data-dir=${join(dir, "profile")}`, "--disable-background-networking", "--disable-component-update",
			"--disable-sync", "--no-first-run", "--use-mock-keychain", "--no-pdf-header-footer", `--print-to-pdf=${output}`, pathToFileURL(input).href],
			{ timeout: 15_000, env: { PATH: process.env.PATH, HOME: dir, TMPDIR: dir } });
		const bytes = await readFile(output);
		if (!bytes.subarray(0, 5).equals(Buffer.from("%PDF-"))) throw new Error("Missing PDF header");
		return bytes;
	} finally {
		await rm(dir, { recursive: true, force: true });
	}
}
