// SPDX-License-Identifier: Apache-2.0
import { spawn } from "node:child_process";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { isAbsolute, join } from "node:path";
import { pathToFileURL } from "node:url";

// Chrome reports the finished pdf on stderr, and recent versions then keep running instead of exiting.
// Stop the browser once the file is reported, so a request does not wait for the timeout.
function run(bin: string, args: string[], options: { timeout: number; env: NodeJS.ProcessEnv }) {
	return new Promise<void>((resolve, reject) => {
		const child = spawn(bin, args, { env: options.env, stdio: ["ignore", "ignore", "pipe"] });
		const timer = setTimeout(() => child.kill("SIGKILL"), options.timeout);
		let log = "", written = false;
		child.stderr.on("data", (chunk) => {
			if (written) return;
			log = (log + chunk).slice(-4096);
			if (log.includes("written to file")) { written = true; child.kill(); }
		});
		child.on("error", (error) => { clearTimeout(timer); reject(error); });
		child.on("close", (code) => { clearTimeout(timer); written || code === 0 ? resolve() : reject(new Error("PDF print did not finish")); });
	});
}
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
